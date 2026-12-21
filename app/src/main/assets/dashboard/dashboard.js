'use strict';

// Data comes from the backend's public editorial publication. The renderer
// retains one in-memory snapshot; source text is always inserted as textContent.
window.BioDashboard = (() => {
  const base = new URL('.', document.currentScript.src);
  const colors = ['#38d3eb', '#ffbc59', '#a18bff', '#40d8ae', '#fa82ae', '#72a9ff',
    '#d9de70', '#ec947b', '#63bfa9', '#d6a6ef', '#90b9d5', '#c6a779', '#edb7cc', '#8ed3d3', '#c3c8e4', '#a2ca83', '#dbbc97'];
  let payload, geo, loading, geoLoading, cacheKey, root, selected, observer, resizeTimer, modal, revealObserver;
  let generation = 0;
  let prepared, saved;
  const snapshotCache = 'bioradar-public-dashboard-v1';
  const history = [];
  let opener;
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const add = (parent, ...children) => { parent.append(...children.filter(Boolean)); return parent; };
  const btn = (text, action, cls = 'db-button') => {
    const b = el('button', cls, text);
    b.type = 'button';
    b.addEventListener('click', event => {
      if (event.detail && document.activeElement === b) b.blur();
      action(event);
    });
    return b;
  };
  const fmt = value => value == null ? '—' : typeof value === 'number'
    ? new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 1}).format(value) : String(value);
  const board = () => payload.boards.find(b => b.id === selected);
  const color = i => {
    const palette = payload?.presentation?.palette || colors;
    return palette[i % palette.length];
  };

  async function json(file) {
    const response = await fetch(new URL(file, base));
    if (!response.ok) throw Error('看板资源读取失败');
    return response.json();
  }
  function release() {
    ++generation;
    loading = payload = prepared = saved = cacheKey = null;
    observer?.disconnect(); revealObserver?.disconnect(); clearTimeout(resizeTimer);
    closeAll();
    if (root) { delete root.dataset.ready; root.replaceChildren(); }
  }
  function validate(data) {
    if (data?.schema_version !== 1 || !Array.isArray(data.boards) || !data.boards.length
      || data.boards.some(b => !Array.isArray(b.panels) || !Array.isArray(b.records))) {
      throw Error('看板数据版本不匹配，请更新应用或联系管理员');
    }
    return data;
  }

  function currentSource() {
    const source = mobileApi.dashboardSource();
    if (source.key !== cacheKey) { release(); cacheKey = source.key; }
    return source;
  }
  function prepare(source) {
    if (!geoLoading) {
      geoLoading = json('china.json').then(map => {
        if (!window.d3) throw Error('图表组件加载失败，请重新启动应用');
        // GeoAtlas uses RFC 7946 ring order, opposite to D3 for small polygons.
        map.features.forEach(feature => {
          if (d3.geoArea(feature) > 2 * Math.PI) {
            const polygons = feature.geometry.type === 'Polygon' ? [feature.geometry.coordinates] : feature.geometry.coordinates;
            polygons.forEach(polygon => polygon.forEach(ring => ring.reverse()));
          }
        });
        return map;
      }).catch(error => { geoLoading = null; throw error; });
    }
    if (!loading) {
      const request = Promise.all([Promise.resolve().then(source.load).then(validate), geoLoading])
        .then(values => {
          if (loading === request) {
            prepared = values;
            saved = null;
            // Persist successful retries as well as the initial load.
            if (document.getElementById('launchScreen')) saveSnapshot(source, values[0]).catch(() => {});
          }
          return values;
        }).catch(error => {
          if (loading === request) loading = null;
          throw error;
        });
      loading = request;
    }
    return loading;
  }

  // Only the public publication is persisted. No tokens, account data or private feeds.
  const snapshotKey = source => new URL('/api/v1/mobile/radar/dashboard', source.key).href;
  async function saveSnapshot(source, data) {
    const cache = await window.caches.open(snapshotCache);
    if (prepared?.[0] === data) await cache.put(snapshotKey(source), new Response(JSON.stringify(data)));
  }
  async function readSnapshot(source) {
    try {
      const cache = await window.caches.open(snapshotCache);
      const response = await cache.match(snapshotKey(source));
      if (!response || prepared) return false;
      const values = [validate(await response.json()), await geoLoading];
      if (cacheKey !== source.key || prepared) return false;
      saved = values;
      return true;
    } catch { return false; } // Storage can be unavailable in restricted WebViews.
  }
  async function preload() {
    const source = currentSource();
    const fresh = prepare(source).then(() => true, () => false);
    const local = readSnapshot(source);
    // Use the first success. A cache miss alone must not dismiss the launch screen.
    if (!await Promise.race([fresh, local])) await Promise.all([fresh, local]);
  }

  async function mount(target, focus) {
    const source = currentSource();
    if (root === target && root.dataset.ready && (!prepared || payload === prepared[0])) {
      if (focus && focus !== selected && payload.boards.some(b => b.id === focus)) {
        selected = focus;
        render();
      }
      return;
    }
    root = target;
    const ticket = ++generation;
    root.classList.add('db-root');
    try {
      let values = prepared || saved;
      if (!values) {
        const status = el('p', 'db-loading', '正在加载态势数据…');
        status.setAttribute('role', 'status');
        root.replaceChildren(status);
        values = await prepare(source);
      }
      if (ticket !== generation) return;
      [payload, geo] = values;
      if (focus && payload.boards.some(b => b.id === focus)) selected = focus;
      if (!payload.boards.some(b => b.id === selected)) selected = payload.boards[0].id;
      render();
      root.dataset.ready = 'true';
      observer?.disconnect();
      let previous = root.clientWidth;
      observer = new ResizeObserver(() => {
        if (!root.clientWidth || Math.abs(root.clientWidth - previous) < 3) return;
        previous = root.clientWidth;
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(redraw, 120);
      });
      observer.observe(root);
    } catch (error) {
      if (ticket === generation) root.replaceChildren(el('p', 'db-note', error.message), btn('重新加载', () => mount(root, focus)));
    }
  }

  const iconPaths = {
    cn1: 'M4 8 12 3l8 5v10a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3Z M9 16v-3m3 3v-6m3 6v-4',
    cn2: 'M7 3h10l4 4v10l-4 4H7l-4-4V7Z M8 13l4-4 4 4m-7 3h6',
    combo: 'M2 8l10-5 10 5-10 5Z M2 12l10 5 10-5M2 16l10 5 10-5',
    fda: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0Z M8 12l3 3 5-6',
    drug: 'M9 3h6v4H9Z M10 7v2l-3 3v7q0 2 2 2h6q2 0 2-2v-7l-3-3V7 M7 13h10M7 17h10',
    list: 'M7 3h10a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V7a4 4 0 0 1 4-4Z M8 8h.1m3 0h5M8 12h.1m3 0h5M8 16h.1m3 0h4',
    calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2Z M8 3v4m8-4v4M3 10h18m-13 5 3 3 5-5',
    globe: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0Z M3 12h18M12 3q-8 9 0 18 8-9 0-18Z',
    trend: 'M3 18l7-7 4 4 7-9m-6 0h6v6',
    target: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0Z M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z M12 1v5m0 12v5M1 12h5m12 0h5',
  };
  const metricIcons = {
    cn1: ['drug', 'list', 'calendar', 'globe'],
    cn2: ['drug', 'calendar', 'trend', 'list'],
    combo: ['combo', 'globe', 'target', 'list'],
    fda: ['list', 'target', 'drug', 'trend'],
  };
  function boardIcon(name) {
    const svg = d3.create('svg').attr('viewBox', '0 0 24 24').attr('class', 'db-icon').attr('aria-hidden', 'true');
    svg.append('path').attr('d', iconPaths[name] || iconPaths.list);
    return svg.node();
  }

  function render() {
    const b = board();
    const inApp = root.id === 'radarDashboard';
    const presentation = payload.presentation || {};
    root.style.setProperty('--db-desktop-columns', presentation.desktop_columns || 2);
    root.style.setProperty('--db-wide-columns', presentation.wide_columns || 3);
    root.classList.toggle('db-no-motion', presentation.motion === false);
    const tabs = el('nav', 'db-tabs'); tabs.setAttribute('aria-label', '态势主题');
    payload.boards.forEach(item => {
      const tab = btn(item.title.replace('获批', '').replace('新药审评五年纵览', '审评'), () => {
        if (selected === item.id) return;
        selected = item.id; closeAll(); render();
      }, 'db-tab' + (item.id === selected ? ' is-active' : ''));
      if (inApp) tab.prepend(boardIcon(item.id));
      tab.setAttribute('aria-pressed', String(item.id === selected)); tabs.append(tab);
    });
    const masthead = el('header', 'db-masthead');
    const toolbar = el('div', 'db-toolbar');
    const expand = btn(root.classList.contains('db-expanded') ? '退出大屏' : '大屏模式', () => {
      root.classList.toggle('db-expanded');
      expand.textContent = root.classList.contains('db-expanded') ? '退出大屏' : '大屏模式';
      requestAnimationFrame(redraw);
    });
    add(toolbar, el('span', 'db-eyebrow', 'BIORADAR / LANDSCAPE'), expand);
    const subtitle = add(el('p', 'db-subtitle'), el('span', '', b.period), '　', el('span', '', b.subtitle));
    add(masthead, toolbar, el('h1', '', b.title), subtitle);
    const metrics = el('div', 'db-metrics');
    b.metrics.forEach(([label, value], i) => {
      const m = el('div', 'db-metric'); m.style.setProperty('--accent', color(i));
      const caption = el('span', '', label);
      if (inApp) caption.append(boardIcon(metricIcons[b.id]?.[i]));
      add(m, caption, el('strong', '', fmt(value))); metrics.append(m);
    });
    const actions = el('div', 'db-reading-actions');
    add(actions, el('span', '', '点击图形查看数据或对应药品'), btn(`药品明细 · ${b.records.length}`, () => recordsDialog(b.records.map(r => r.id), '全部药品明细')));
    const grid = el('div', 'db-grid');
    b.panels.forEach((p, i) => {
      const card = el('section', 'db-panel');
      card.style.setProperty('--db-span-desktop', Math.min(p.desktop_span || 1, presentation.desktop_columns || 2));
      card.style.setProperty('--db-span-wide', Math.min(p.desktop_span || 1, presentation.wide_columns || 3));
      const heading = el('header', 'db-panel-heading');
      add(heading, el('span', 'db-index', String(i + 1).padStart(2, '0')), el('h2', '', p.title),
        btn('放大', () => chartDialog(p), 'db-small-button'));
      const chart = el('div', 'db-chart'); chart.dataset.panel = p.id;
      add(card, heading, chart);
      if (p.note) card.append(el('p', 'db-note', p.note));
      const foot = el('div', 'db-panel-foot');
      add(foot, el('span', '', p.kind === 'network' ? '节点与连线可点选' : '单位：' + (p.kind === 'percent' ? '%' : p.unit || '个')),
        btn('查看数据', () => tableDialog(p), 'db-small-button'));
      add(card, foot); grid.append(card);
    });
    const coverage = b.coverage_note ? el('p', 'db-coverage', b.coverage_note) : null;
    const cached = payload !== prepared?.[0] ? add(el('div', 'db-note'),
      el('span', '', '正在显示上次保存的数据 '),
      btn('刷新', async event => {
        const control = event.currentTarget;
        control.disabled = true;
        try {
          await prepare(currentSource());
          if (control.isConnected) mount(root, selected);
        } catch {
          control.disabled = false;
          control.textContent = '刷新失败，重试';
        }
      })) : null;
    root.replaceChildren(...[tabs, cached, masthead, metrics, actions, coverage, grid,
      el('footer', 'db-footer', '药研雷达　/　BIOPHARMA INTELLIGENCE　·　资料快照，非实时统计')].filter(Boolean));
    requestAnimationFrame(redraw);
    animateEntrance();
  }

  function animateEntrance() {
    revealObserver?.disconnect();
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    if (reduced.matches || payload.presentation?.motion === false || !window.IntersectionObserver) return;
    // Animate each card once, when it actually enters the scrolling viewport.
    // Cards remain visible without JS/animation support, and resize never replays.
    revealObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        revealObserver.unobserve(entry.target);
        if (reduced.matches) return;
        entry.target.animate([{opacity: .55, transform: 'translateY(10px)'},
          {opacity: 1, transform: 'translateY(0)'}], {duration: 360, easing: 'cubic-bezier(.2,.7,.2,1)'});
      });
    }, {threshold: .04});
    root.querySelectorAll('.db-masthead,.db-metric,.db-panel').forEach(card => revealObserver.observe(card));
  }

  function redraw() {
    if (!root || !root.clientWidth || !payload) return;
    root.querySelectorAll('.db-chart[data-panel]').forEach(target => {
      const p = board().panels.find(item => item.id === target.dataset.panel);
      if (p) draw(target, p);
    });
  }
  function svg(target, height) {
    const width = Math.max(250, target.clientWidth);
    return d3.select(target).append('svg').attr('viewBox', `0 0 ${width} ${height}`)
      .attr('width', '100%').attr('height', height).attr('class', 'db-svg');
  }
  function interactive(selection, label, action) {
    const mark = selection.node();
    const highlight = mark.closest('.db-edge') || mark;
    const release = () => highlight.classList.remove('is-pressed');
    selection.attr('role', 'button').attr('tabindex', 0).attr('aria-label', label)
      .on('mousedown.highlight', event => {
        if (event.button === 0) event.preventDefault();
      })
      .on('pointerdown.highlight', event => {
        if (!event.isPrimary || event.button !== 0) return;
        highlight.classList.remove('is-keyboard-focused');
        highlight.classList.add('is-pressed');
      })
      .on('pointerup.highlight pointercancel.highlight pointerleave.highlight lostpointercapture.highlight', release)
      .on('focus.highlight', () => {
        if (!highlight.classList.contains('is-pressed') && mark.matches(':focus-visible')) {
          highlight.classList.add('is-keyboard-focused');
        }
      })
      .on('blur.highlight', () => highlight.classList.remove('is-keyboard-focused'))
      .on('click', event => {
        release();
        if (event.detail && document.activeElement?.closest('.db-svg [role=button]')) {
          document.activeElement.blur();
        }
        action();
      }).on('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          highlight.classList.add('is-keyboard-focused');
          action();
        }
      });
    selection.append('title').text(label);
  }
  function selectCategory(p, index) {
    if (p.drill?.[index]?.length) recordsDialog(p.drill[index], `${p.title} · ${p.categories[index]}`);
    else tableDialog(p, p.categories[index]);
  }
  function legend(target, series) {
    const list = el('div', 'db-legend');
    series.forEach((s, i) => {
      const item = el('span', ''); const dot = el('i'); dot.style.background = color(i);
      add(item, dot, el('span', '', s.name)); list.append(item);
    });
    target.append(list);
  }

  function draw(target, p) {
    target.replaceChildren();
    if (p.kind === 'network') return network(target, p);
    if (p.kind === 'map') return mapChart(target, p);
    if (p.kind === 'records') return recordPreview(target, p.ids);
    if (p.kind === 'rank') return ranks(target, p);
    if (p.kind === 'donut') return donut(target, p);
    cartesian(target, p);
  }
  function ranks(target, p, limit) {
    const max = Math.max(...p.series[0].values, 1);
    p.categories.slice(0, limit || p.categories.length).forEach((category, i) => {
      const row = btn('', () => selectCategory(p, i), 'db-rank');
      const rail = el('span', 'db-rail'); const fill = el('span', 'db-fill');
      fill.style.width = `${p.series[0].values[i] / max * 100}%`; rail.append(fill);
      add(row, el('span', 'db-rank-label', category), el('strong', '', fmt(p.series[0].values[i])), rail);
      row.setAttribute('aria-label', `${category}，${fmt(p.series[0].values[i])}${p.unit}，查看数据`);
      target.append(row);
    });
  }
  function donut(target, p) {
    const plot = svg(target, 240), w = Math.max(250, target.clientWidth);
    const pie = d3.pie().sort(null).value(d => d)(p.series[0].values);
    const total = d3.sum(p.series[0].values);
    const arc = d3.arc().innerRadius(72).outerRadius(102).padAngle(.025).cornerRadius(3);
    const g = plot.append('g').attr('transform', `translate(${w / 2},116)`);
    pie.forEach((slice, i) => interactive(g.append('path').attr('d', arc(slice)).attr('fill', color(i)),
      `${p.categories[i]}：${fmt(slice.value)}${p.unit}，${fmt(slice.value / total * 100)}%`, () => selectCategory(p, i)));
    g.append('text').attr('text-anchor', 'middle').attr('y', 1).attr('class', 'db-donut-total').text(total);
    g.append('text').attr('text-anchor', 'middle').attr('y', 26).attr('class', 'db-axis-label').text('收录总量');
    const list = el('div', 'db-donut-legend');
    p.categories.forEach((label, i) => {
      const row = btn('', () => selectCategory(p, i), 'db-donut-row');
      const dot = el('i'); dot.style.background = color(i);
      add(row, dot, el('span', '', label), el('strong', '', fmt(p.series[0].values[i])),
        el('small', '', fmt(p.series[0].values[i] / total * 100) + '%')); list.append(row);
    });
    target.append(list);
  }
  function cartesian(target, p) {
    const width = Math.max(250, target.clientWidth), height = 310;
    const rotate = p.categories.length > 7 || p.categories.some(c => c.length > 6);
    const m = {top: 32, right: 12, bottom: rotate ? 78 : 44, left: 40};
    const plot = svg(target, height), bottom = height - m.bottom;
    const x = d3.scaleBand().domain(p.categories).range([m.left, width - m.right]).padding(.28);
    const stacked = ['stack', 'percent'].includes(p.kind);
    const normalized = p.kind === 'percent';
    const values = p.series.map(s => s.values.map(v => Number(v) || 0));
    const totals = p.categories.map((_, i) => d3.sum(values, s => s[i]));
    const high = normalized ? 100 : stacked ? d3.max(totals) : d3.max(values.flat());
    const low = normalized ? 0 : Math.min(0, ...values.flat());
    const upper = Math.max(0, high ?? 0);
    const y = d3.scaleLinear().domain([low, upper === low ? 1 : upper]).nice().range([bottom, m.top]);
    const grid = plot.append('g').attr('class', 'db-grid-lines').attr('transform', `translate(${m.left},0)`)
      .call(d3.axisLeft(y).ticks(4).tickSize(-(width - m.left - m.right)).tickFormat(''));
    if (low < 0) grid.selectAll('.tick line').classed('db-zero-line', v => v === 0);
    plot.append('g').attr('class', 'db-axis').attr('transform', `translate(${m.left},0)`)
      .call(d3.axisLeft(y).ticks(4).tickSize(0).tickPadding(7).tickFormat(v => fmt(v) + (normalized || p.unit === '%' ? '%' : '')));
    const ax = plot.append('g').attr('class', 'db-axis').attr('transform', `translate(0,${bottom})`)
      .call(d3.axisBottom(x).tickSize(0).tickPadding(12));
    if (rotate) ax.selectAll('text').attr('transform', 'rotate(-40)').attr('text-anchor', 'end');
    const sub = d3.scaleBand().domain(p.series.map(s => s.name)).range([0, x.bandwidth()]).padding(.12);
    p.series.forEach((series, j) => {
      const fill = color(j);
      if (p.kind === 'line') {
        const line = d3.line().defined((v, i) => series.values[i] != null)
          .x((v, i) => x(p.categories[i]) + x.bandwidth() / 2).y(v => y(v));
        plot.append('path').attr('d', line(values[j])).attr('fill', 'none').attr('stroke', fill).attr('stroke-width', 2.5);
      }
      p.categories.forEach((cat, i) => {
        if (series.values[i] == null) return;
        const raw = values[j][i], val = normalized ? (totals[i] ? raw / totals[i] * 100 : 0) : raw;
        const start = stacked ? d3.sum(values.slice(0, j), s => normalized ? (totals[i] ? s[i] / totals[i] * 100 : 0) : s[i]) : 0;
        let mark;
        if (p.kind === 'line') {
          mark = plot.append('circle').attr('cx', x(cat) + x.bandwidth() / 2).attr('cy', y(raw)).attr('r', 5).attr('fill', fill);
        } else {
          const grouped = p.kind === 'group';
          mark = plot.append('rect').attr('x', x(cat) + (grouped ? sub(series.name) : 0))
            .attr('y', Math.min(y(start), y(start + val)))
            .attr('width', grouped ? sub.bandwidth() : x.bandwidth())
            .attr('height', Math.abs(y(start) - y(start + val))).attr('rx', stacked ? 0 : 2).attr('fill', fill);
        }
        interactive(mark, `${cat}，${series.name}：${fmt(normalized ? val : raw)}${normalized ? '%' : p.unit}`,
          () => selectCategory(p, i));
      });
    });
    if (stacked || p.kind === 'bar') p.categories.forEach((cat, i) => {
      if (normalized) return;
      plot.append('text').attr('class', 'db-value-label').attr('x', x(cat) + x.bandwidth() / 2)
        .attr('y', y(totals[i]) - 10).attr('text-anchor', 'middle')
        .text(fmt(totals[i]) + (p.percentLabels ? ` · ${fmt(p.percentLabels[i])}%` : ''));
    });
    legend(target, p.series);
    const picker = choiceButton(p.title + '选择数据', [
      ['', '选择年份 / 分组查看数据'], ...p.categories.map((c, i) => [i, c])
    ], '', 'db-select');
    picker.addEventListener('change', () => {
      if (picker.value !== '') selectCategory(p, Number(picker.value));
      picker.setChoice('');
    });
    target.append(picker);
  }

  function mapChart(target, p) {
    const plot = svg(target, 300), width = Math.max(250, target.clientWidth);
    const projection = d3.geoMercator().fitExtent([[8, 10], [width - 8, 290]], geo);
    const path = d3.geoPath(projection);
    const match = name => p.categories.findIndex(c => name === c || name.startsWith(c));
    const scale = d3.scaleSequential(d3.interpolateRgb('#163a54', '#37d5e9')).domain([0, d3.max(p.series[0].values)]);
    geo.features.forEach(f => {
      const name = f.properties.name || '', index = match(name);
      const value = index >= 0 ? p.series[0].values[index] : null;
      const area = plot.append('path').attr('d', path(f)).attr('fill', value == null ? '#183047' : scale(value))
        .attr('stroke', '#789cb5').attr('stroke-width', .6);
      if (index >= 0) {
        interactive(area, `${name}：${value}，查看对应数据`, () => selectCategory(p, index));
      } else if (name) {
        interactive(area, `${name}：当前看板未收录数据`, () => show(name, body => {
          body.append(el('p', 'db-note', '当前看板未收录该地区的数据。'));
        }));
      }
    });
    target.append(el('p', 'db-note', '点击地区查看详情。浅色数值较高，灰色表示当前看板未收录该地区的数据。'));
    ranks(target, p, 6);
    const more = el('details', 'db-more'); add(more, el('summary', '', `全部地区 / 国家 · ${p.categories.length}`));
    const all = el('div'); ranks(all, p); more.append(all); target.append(more);
  }

  function network(target, p) {
    const width = Math.max(250, target.clientWidth), height = width < 500 ? 440 : 540;
    const plot = svg(target, height).attr('class', 'db-svg db-network');
    const canvas = plot.append('g');
    const nodes = p.nodes.map(n => ({...n})), links = p.edges.map(e => ({...e}));
    const simulation = d3.forceSimulation(nodes).force('link', d3.forceLink(links).id(d => d.id).distance(70))
      .force('charge', d3.forceManyBody().strength(-55)).force('center', d3.forceCenter(width / 2, height / 2))
      .force('x', d3.forceX(width / 2).strength(.16)).force('y', d3.forceY(height / 2).strength(.16))
      .force('collide', d3.forceCollide(27)).stop();
    simulation.tick(180);
    const minX = d3.min(nodes, n => n.x) - 35, maxX = d3.max(nodes, n => n.x) + 35;
    const minY = d3.min(nodes, n => n.y) - 35, maxY = d3.max(nodes, n => n.y) + 35;
    const k = Math.min(width / (maxX - minX), height / (maxY - minY), 1.3);
    const initial = d3.zoomIdentity.translate((width - k * (maxX + minX)) / 2, (height - k * (maxY + minY)) / 2).scale(k);
    const zoom = d3.zoom().scaleExtent([.25, 4]).filter(event => event.type !== 'wheel' || event.ctrlKey)
      .on('zoom', event => canvas.attr('transform', event.transform));
    plot.call(zoom).call(zoom.transform, initial).on('dblclick.zoom', null);
    links.forEach(link => {
      const g = canvas.append('g').attr('class', 'db-edge');
      g.append('line').attr('class', 'db-edge-line')
        .attr('x1', link.source.x).attr('y1', link.source.y).attr('x2', link.target.x).attr('y2', link.target.y)
        .attr('stroke', '#9db8ce').attr('stroke-opacity', .65).attr('stroke-width', 1 + link.count);
      const hit = g.append('line').attr('x1', link.source.x).attr('y1', link.source.y).attr('x2', link.target.x).attr('y2', link.target.y)
        .attr('stroke', 'transparent').attr('stroke-width', 18);
      interactive(hit, `${link.source.id} 与 ${link.target.id}：${link.count} 个共现复方`,
        () => recordsDialog(link.ids, `${link.source.id} ↔ ${link.target.id} · ${link.count} 个复方`));
    });
    nodes.forEach((n, i) => {
      const g = canvas.append('g').attr('transform', `translate(${n.x},${n.y})`);
      g.append('circle').attr('r', 11 + Math.sqrt(n.count) * 4).attr('fill', color(i % 4)).attr('fill-opacity', .23)
        .attr('stroke', color(i % 4)).attr('stroke-width', 1.4);
      g.append('text').attr('text-anchor', 'middle').attr('dy', 4).attr('class', 'db-network-label')
        .text(n.id.length > 16 ? n.id.slice(0, 14) + '…' : n.id);
      interactive(g, `${n.id}，涉及 ${n.count} 个连线复方`, () => recordsDialog(n.ids, `${n.id} · 关联复方`));
    });
    const controls = el('div', 'db-network-controls');
    add(controls, btn('＋ 放大', () => plot.call(zoom.scaleBy, 1.4)), btn('－ 缩小', () => plot.call(zoom.scaleBy, .7)),
      btn('复位', () => plot.call(zoom.transform, initial)));
    const focus = choiceButton('聚焦靶点网络', [
      ['', '网络总览 · 选择靶点放大其关联区域'],
      ...nodes.slice().sort((a,b) => b.count - a.count).map(n => [n.id, `${n.id} · ${n.count} 个复方`])
    ], '', 'db-select');
    focus.addEventListener('change', () => {
      const n = nodes.find(n => n.id === focus.value);
      if (!n) { plot.call(zoom.transform, initial); return; }
      const nearby = [n];
      links.forEach(l => { if (l.source.id === n.id) nearby.push(l.target); if (l.target.id === n.id) nearby.push(l.source); });
      const x0 = d3.min(nearby, n => n.x) - 40, x1 = d3.max(nearby, n => n.x) + 40;
      const y0 = d3.min(nearby, n => n.y) - 40, y1 = d3.max(nearby, n => n.y) + 40;
      const scale = Math.min(width / (x1 - x0), height / (y1 - y0), 2.5);
      plot.call(zoom.transform, d3.zoomIdentity.translate(width / 2 - scale * (x0 + x1) / 2,
        height / 2 - scale * (y0 + y1) / 2).scale(scale));
    });
    const picker = choiceButton('选择靶点', [
      ['', '选择靶点查看关联复方'],
      ...nodes.slice().sort((a,b) => a.id.localeCompare(b.id)).map(n => [n.id, n.id])
    ], '', 'db-select');
    picker.addEventListener('change', () => {
      const n = nodes.find(n => n.id === picker.value);
      if (n) recordsDialog(n.ids, n.id + ' · 关联复方');
      picker.setChoice('');
    });
    add(target, controls, focus, picker, el('p', 'db-note', '拖动平移，双指缩放；颜色仅用于区分节点，不代表靶点类别。'));
  }

  function ensureDialog() {
    if (modal) return;
    modal = el('dialog', 'db-dialog'); modal.setAttribute('aria-label', '看板详情');
    modal.addEventListener('cancel', e => { e.preventDefault(); back(); });
    modal.addEventListener('click', e => { if (e.target === modal) back(); });
    document.body.append(modal);
  }
  function show(title, build) {
    ensureDialog();
    modal.classList.toggle('db-no-motion', payload.presentation?.motion === false);
    if (!modal.open) opener = document.activeElement;
    history.push({title, build});
    dialogContent();
    if (!modal.open) modal.showModal();
    requestAnimationFrame(() => history[history.length - 1]?.after?.());
  }
  function dialogContent() {
    const view = history[history.length - 1];
    const head = el('header', 'db-dialog-head');
    add(head, btn(history.length > 1 ? '← 返回' : '关闭', back), el('h2', '', view.title));
    const body = el('div', 'db-dialog-body'); modal.replaceChildren(head, body);
    view.build(body); head.querySelector('button').focus();
  }
  function back() {
    if (modal?.open) {
      history.pop();
      if (history.length) { dialogContent(); requestAnimationFrame(() => history[history.length - 1]?.after?.()); }
      else { modal.close(); opener?.isConnected && opener.focus(); }
      return true;
    }
    if (root?.classList.contains('db-expanded')) { root.classList.remove('db-expanded'); render(); return true; }
    return false;
  }
  function closeAll() { history.length = 0; if (modal?.open) modal.close(); }
  function chartDialog(p) {
    show(p.title, body => {
      const chart = el('div', 'db-chart'); body.append(chart);
      const view = history[history.length - 1]; view.after = () => { if (chart.isConnected) draw(chart, p); };
      if (p.note) body.append(el('p', 'db-note', p.note));
      body.append(btn('查看数据', () => tableDialog(p)));
    });
  }
  function tableDialog(p, category) {
    if (p.kind === 'records') return recordsDialog(p.ids, p.title);
    show(p.title + ' · 数据', body => {
      if (category) body.append(el('p', 'db-note', `选择：${category}`));
      let headers, rows;
      if (p.kind === 'network') {
        headers = ['靶点 A', '靶点 B', '共现复方数', '操作'];
        rows = p.edges.map(e => [e.source, e.target, e.count, btn('查看药物', () => recordsDialog(e.ids, `${e.source} ↔ ${e.target}`))]);
      } else {
        headers = ['年份 / 分组', ...p.series.map(s => s.name)];
        rows = p.categories.map((c, i) => [c, ...p.series.map(s => p.kind === 'percent'
          ? fmt(s.values[i] / (d3.sum(p.series, item => Number(item.values[i]) || 0) || 1) * 100) + '%'
          : s.values[i])]);
        if (p.percentLabels) {
          headers.push('补充占比');
          rows.forEach((row, i) => row.push(fmt(p.percentLabels[i]) + '%'));
        }
      }
      const wrap = el('div', 'db-table-scroll'); wrap.tabIndex = 0; wrap.setAttribute('aria-label', '可横向滚动的数据表');
      const t = el('table', 'db-table'), thead = el('thead'), hr = el('tr');
      headers.forEach(h => { const th = el('th', '', h); th.scope = 'col'; hr.append(th); });
      thead.append(hr); t.append(thead);
      const tbody = el('tbody');
      rows.forEach(row => { const tr = el('tr'); row.forEach(v => { const td = el('td'); td.append(v instanceof Node ? v : fmt(v)); tr.append(td); }); tbody.append(tr); });
      add(t, tbody); add(wrap, t); add(body, wrap);
    });
  }
  function recordPreview(target, ids) {
    const allowed = new Set(ids), records = board().records.filter(r => allowed.has(r.id));
    records.slice(0, 5).forEach(r => target.append(btn(r.name, () => recordDialog(r), 'db-record-link')));
    target.append(btn(`查看全部 ${records.length} 个药品`, () => recordsDialog(ids, '药品明细')));
  }
  function recordDialog(r) {
    show(r.name, body => {
      const dl = el('dl', 'db-fields');
      r.fields.forEach(([label, value]) => add(dl, el('dt', '', label), el('dd', '', value)));
      add(body, dl);
    });
  }
  function recordsDialog(ids, title) {
    const allowed = new Set(ids), records = board().records.filter(r => allowed.has(r.id));
    let search = '', page = 0;
    show(title, body => {
      if (board().coverage_note) body.append(el('p', 'db-note', board().coverage_note));
      const input = el('input', 'db-input'); input.type = 'search'; input.placeholder = '搜索药名、企业、靶点';
      input.setAttribute('aria-label', '搜索药品明细'); input.value = search;
      const status = el('p', 'db-note'); status.setAttribute('role', 'status');
      const list = el('div', 'db-records');
      const pager = el('div', 'db-network-controls');
      const update = () => {
        const filtered = records.filter(r => (r.name + ' ' + r.fields.map(f => f[1]).join(' ')).toLowerCase().includes(search.toLowerCase()));
        const pages = Math.max(1, Math.ceil(filtered.length / 30)); page = Math.min(page, pages - 1);
        status.textContent = `找到 ${filtered.length} 个药品 · 第 ${page + 1} / ${pages} 页`;
        list.replaceChildren(...filtered.slice(page * 30, page * 30 + 30).map(r => {
          const item = btn('', () => recordDialog(r), 'db-record-link');
          add(item, el('strong', '', r.name), el('small', '', r.fields.slice(0, 3).map(f => f[1]).join(' · '))); return item;
        }));
        const previous = btn('上一页', () => { page--; update(); }); previous.disabled = page === 0;
        const next = btn('下一页', () => { page++; update(); }); next.disabled = page >= pages - 1;
        pager.replaceChildren(previous, next);
      };
      input.addEventListener('input', () => { search = input.value; page = 0; update(); });
      add(body, input, status, list, pager); update();
    });
  }
  return {preload, mount, back, release};
})();

document.addEventListener('DOMContentLoaded', () => {
  const target = document.getElementById('standaloneDashboard');
  if (target) {
    BioDashboard.mount(target);
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !document.querySelector('.db-dialog[open]')) BioDashboard.back(); });
  }
});
