import { createAboutFlow, mechanismExample } from './about-flow.mjs?v=20261210-topic-flow';
import { createMobileGateway } from './mobile-api.mjs?v=20261211-session';
import { mountPublicPages } from './public-pages.mjs?v=20261210-article-page';

const labels = {
  ask: '问雷达', pulse: '资讯', daily: '洞察报告', calendar: '关键日历',
  favorites: '收藏', topics: '专题工作台', radar: '态势总览', about: '关于 BioRadar'
};
const columns = {
  '': '全部资讯', clinical: '临床试验', regulatory: '监管审评',
  industry: '产业动态', research: '科研进展', pharmacy: '药学', frontline: '一线'
};
const states = {
  partial_coverage: '覆盖不全', unresolved: '对象没认准', ambiguous: '多个候选'
};
const intros = {
  pulse: '浏览临床、监管、产业和科研动态，展开条目核对来源与证据。',
  ask: '查数问图与深度研判。事实和待核线索分开展示，可逐条查证。',
  calendar: '查看监管期限、临床计划和专利节点。关注记录保存在当前浏览器。',
  topics: '浏览重点专题，用自然语言描述监测需求，并将专题保存为持续关注项。',
  favorites: '集中查看已收藏的资讯、专题简报和洞察报告条目。',
  about: '中国药科大学智库生物医药情报系统。汇集公开信息，组织成可检索、可追溯的对象和证据。'
};
const asList = value => Array.isArray(value) ? value : [];
const segment = value => encodeURIComponent(String(value));
const documentId = item => item.doc_id || item.article_id || item.report_id || item.id || item.event_id;
const bookmarkFields = [
  'title', 'lead', 'summary', 'source', 'company_group', 'disclosed_date_cst', 'published_at',
  'column_code', 'tags', 'badges', 'entity_tags', 'withdrawn', 'has_correction', 'is_demo',
  'card_kind', 'result_nature', 'biocheck_status', 'template_title', 'guardrail_note',
  'late_arrival_note', 'object_id', 'version_id'
];

function bookmarkRecord(item, id, kind, sample, accountId) {
  const preview = {};
  for (const field of bookmarkFields) {
    if (item[field] != null) preview[field] = item[field];
  }
  return { id, kind, title: item.title, sample, accountId, preview };
}

export function mountWorkbench(ui) {
  const { demo, node, button, message, showDrawer, drawer, drawerBody, drawerFoot, linkToSource, configureDaily, startDaily } = ui;
  const find = selector => document.querySelector(selector);
  const target = find('#mobile-view');
  const connection = find('#gateway');
  const gateway = createMobileGateway(find('meta[name="bioradar-mobile-api"]').content, {
    persistSession: !demo,
    onSessionExpired: () => {
      if (!demo) {
        if (drawer.open) drawer.close();
        renderRoute();
      }
    }
  });
  configureDaily(gateway);
  const showPage = mountPublicPages({ demo, gateway, node, onLogin: updateAccount });
  const fixtures = demo ? fetch('./mobile-fixtures.json').then(response => {
    if (!response.ok) throw new Error('移动端样例加载失败。');
    return response.json();
  }) : null;
  // A failed fixture request is reported by the page that uses it.
  fixtures?.catch(() => {});
  let routeTask, drawerTask, current = '', dailyStarted = false, topic = '';
  let bookmarks = read('bioradar.workbench.favorites', {});
  let watched = new Set(read('bioradar.calendar.watch', []));
  let feed = { mine: false, column: '', label: '', cursors: [''] };
  let pulseMode = 'all', personalTopic = '';
  let pulseScope = {};
  const demoTopics = new Set(read('bioradar.demo.followed-topics', []));
  let pulseQuery = '', pulseNature = '', pulseTrack = '';
  let pulseFiltersOpen = false, renderedHash = '';
  const pulseNatures = [['', '全部性质'], ['fact', '事实'], ['clue', '线索']];
  const row = (...children) => node('div', 'toolbar workbench-controls', ...children);
  const tag = (text, classes = '') => text ? node('span', 'tag ' + classes, text) : null;
  const text = (value, classes = '') => value ? node('p', classes, String(value)) : null;
  const action = (title, handler) => button(title, 'btn', handler);
  const primary = (title, handler) => button(title, 'btn btn--accent', handler);

  function read(key, initial) {
    try { return JSON.parse(localStorage.getItem(key)) ?? initial; } catch { return initial; }
  }
  function save(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* session only */ }
  }
  function heading(label, intro) {
    return node('header', 'view__head', node('div', '', node('h1', '', label), text(intro, 'lede')));
  }
  function availability(payload) {
    const parts = [states[payload.status], payload.coverage_statement, payload.guardrail_notice,
      payload.mock ? '当前网关返回演示内容。' : ''].filter(Boolean);
    return parts.length ? message(parts.join(' · ')) : null;
  }
  function offlineNote() { return message('移动端离线样例，当前页面不代表网关实时数据。'); }
  function notConnected() {
    return message('连接移动网关后可查看已发布内容。', showConnection);
  }
  function unavailable() {
    return message('当前移动后端尚未提供此页面的正式接口。');
  }
  function setDrawer(title, ...contents) {
    drawerTask?.abort();
    drawerTask = new AbortController();
    showDrawer(title, ...contents);
    drawerFoot.append(action('关闭', () => drawer.close()));
    return drawerTask;
  }
  async function drawerLoad(title, loader, render) {
    const task = setDrawer(title, message('正在加载…'));
    try {
      const data = await loader(task.signal);
      if (!task.signal.aborted) drawerBody.replaceChildren(...render(data).filter(Boolean));
    } catch (error) {
      updateAccount();
      if (!task.signal.aborted) drawerBody.replaceChildren(message(error.message, () => drawerLoad(title, loader, render)));
    }
  }
  function updateAccount() {
    const account = gateway.connected ? gateway.account : demo ? '演示管理员' : '登录账户';
    const status = gateway.connected ? '已登录 · 移动网关' : demo ? '演示模式' : '未登录';
    find('#account-name').textContent = account;
    find('#account-status').textContent = status;
    connection.querySelector('.rail__avatar').textContent = Array.from(account)[0];
    connection.title = account + ' · ' + status;
  }
  function showConnection() {
    if (demo && !gateway.connected) {
      setDrawer('当前账户', text('演示管理员 · 演示模式'),
        action('返回登录页', () => { drawer.close(); location.hash = '#/login'; }));
      return;
    }
    if (gateway.connected) {
      setDrawer('移动网关', text('当前账号 ' + gateway.account),
        action('断开连接', () => {
          gateway.disconnect(); topic = ''; personalTopic = ''; pulseScope = {};
          feed = { mine: false, column: '', label: '', cursors: [''] };
          drawer.close(); updateAccount(); location.hash = '#/login';
        }));
      return;
    }
    const user = node('input', '');
    user.autocomplete = 'username'; user.required = true; user.maxLength = 128;
    const secret = node('input', '');
    secret.autocomplete = 'current-password'; secret.type = 'password'; secret.required = true; secret.maxLength = 256;
    const submit = node('button', 'btn btn--accent', '登录网关');
    submit.type = 'submit';
    const status = node('p', 'prov', '网关地址由部署配置提供。');
    status.setAttribute('role', 'status');
    const form = node('form', 'login__form mobile-login',
      node('label', 'field', '账号', user), node('label', 'field', '密码', secret), submit, status);
    const task = setDrawer('连接移动网关', form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!user.value.trim() || !secret.value || submit.disabled) return;
      submit.disabled = true;
      status.textContent = '正在登录…';
      try {
        await gateway.login(user.value.trim(), secret.value, task.signal);
        if (task.signal.aborted) return;
        secret.value = '';
        updateAccount(); drawer.close(); renderRoute();
      } catch (error) {
        if (!task.signal.aborted) { status.textContent = error.message; submit.disabled = false; }
      }
    });
  }

  function tabs(options, selected, setter, classes = 'seg') {
    return node('div', classes, ...options.map(([value, label]) => {
      const item = button(label, '', () => setter(value));
      item.setAttribute('aria-pressed', String(value === selected));
      return item;
    }));
  }
  function bookmarkKeys(id, kind) {
    const sample = demo && !gateway.connected;
    const accountId = gateway.accountId;
    const legacy = (sample ? 'demo:' : 'live:') + kind + ':' + id;
    const key = sample ? legacy : 'live:' + segment(accountId) + ':' + kind + ':' + id;
    return { key, legacy, sample, accountId };
  }
  function restoreBookmarkPreview(item, kind, refresh = false) {
    const id = documentId(item);
    if (!id || !item.title) return null;
    const { key, legacy, sample, accountId } = bookmarkKeys(id, kind);
    const existing = bookmarks[key] ?? bookmarks[legacy];
    if (!existing || (existing.preview && !refresh)) return null;
    const updated = bookmarkRecord(item, id, kind, sample, accountId);
    updated.preview = { ...existing.preview, ...updated.preview };
    if (key !== legacy) delete bookmarks[legacy];
    bookmarks[key] = updated;
    save('bioradar.workbench.favorites', bookmarks);
    return updated;
  }
  function bookmark(item, kind, saved = false) {
    const id = documentId(item);
    if (!id) return null;
    const { key, legacy, sample, accountId } = bookmarkKeys(id, kind);
    const activeKey = () => [key, legacy].find(candidate => Object.hasOwn(bookmarks, candidate));
    const element = button('', 'bookmark', () => {
      const existing = activeKey();
      if(!sample && gateway.connected) {
        void gateway.request('docs/'+segment(id)+'/favorites/state',{body:{enabled:!existing}})
          .catch(()=>console.warn('收藏状态未同步至服务器'));
      }
      if (existing) delete bookmarks[existing];
      else bookmarks[key] = bookmarkRecord(item, id, kind, sample, accountId);
      save('bioradar.workbench.favorites', bookmarks);
      reflect();
      if (saved) refreshFavoritesAfterRemoval(element);
    });
    element.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5h8v11l-4-2.8-4 2.8z"/></svg>';
    function reflect() {
      const active = Boolean(activeKey());
      element.setAttribute('aria-pressed', String(active));
      element.setAttribute('aria-label', active ? '取消收藏' : '收藏情报');
      if (saved) element.title = active ? '取消收藏' : '收藏情报';
    }
    reflect();
    return element;
  }
  function feedCard(item, kind = 'article', saved = false, pulseCard = null) {
    const id = documentId(item);
    if (!saved) restoreBookmarkPreview(item, kind);
    const open = () => {
      if (kind === 'article' && id) openArticle(id, gateway.connected || saved ? null : item, saved, Boolean(pulseCard));
      else if (id && gateway.connected) openDocument(id, kind);
      else openSampleSignal(item);
    };
    const clue = item.card_kind === 'lead' || item.result_nature === 'clue';
    const title = button(item.title, 'feed__ttl workbench-story-link', open);
    if (pulseCard) {
      const { date, topicName } = pulseCard;
      const column = item.column_code || { reg: 'regulatory', rd: 'research', industry: 'industry' }[item.category];
      const headingTag = kind === 'report' ? 'h2' : 'h3';
      const dateLabel = date && node('time', '', date);
      if (dateLabel) dateLabel.dateTime = date;
      if (id) title.dataset.pulseDocument = id;
      return node('article', 'pulse-card',
        node('div', 'pulse-card__labels', tag(topicName, 'tag--info'), tag(columns[column], 'tag--info'), tag(item.backfill && '近 14 天'),
          tag(item.withdrawn && '已撤回', 'tag--warn'), tag(item.has_correction && '已更正', 'tag--info'),
          tag(clue ? '线索 · 待核' : ['supported','passed'].includes(item.verify_status || item.biocheck_status) ? '已核验' : '', clue ? 'tag--warn' : '')),
        bookmark(item, kind), node(headingTag, '', title),
        text(item.lead || item.summary, 'pulse-card__summary'),
        node('div', 'pulse-card__source', item.source || item.company_group, dateLabel));
    }
    const info = node('div', 'feed__meta', tag(item.withdrawn && '已撤回', 'tag--warn'),
      tag(item.has_correction && '已更正', 'tag--info'), tag(item.is_demo && '联调样例'),
      tag(clue ? '◇ 线索 · 待核' : ['supported','passed'].includes(item.verify_status || item.biocheck_status) ? '✓ 已核验' : ''),
      tag(columns[item.column_code]), ...asList(item.tags ?? item.badges).map(value => tag(value)),
      ...entityTags(item.entity_tags));
    if (kind === 'report' && !saved) return node('article', 'card topic-brief',
      node('h3', '', title), text(item.lead || item.summary), info,
      text(item.published_at, 'prov'), bookmark(item, kind), action('阅读简报 →', open));
    const summary = text(item.lead || item.summary, 'feed__pts');
    const attribution = node('div', 'feed__attribution', text(item.source || item.company_group),
      text((item.disclosed_date_cst || item.published_at || '').slice(0, 10)), info);
    if (saved) return node('article', 'saved-card favorite-story favorite-story--bookmarked',
      node('div', 'favorite-story__body', node('h2', '', title), summary,
        kind === 'report' ? tag('专题简报') : null, attribution),
      bookmark(item, kind, true));
    const card = node('article', 'feed__row workbench-story',
      node('div', 'feed__head workbench-feed-head', node('span', 'feed__idx'),
        node('div', 'feed__story', node('h3', '', title), summary, attribution),
        bookmark(item, kind)));
    card.addEventListener('click', event => {
      if (!event.target.closest('button, a')) open();
    });
    return card;
  }

  function activity(doc_id,kind,dwell_ms) {
    if (!gateway.connected || demo || !doc_id) return;
    const event={event_id:crypto.randomUUID(),doc_id,kind,dwell_ms};
    void gateway.request('me/events',{body:{events:[event]}}).catch(()=>console.warn('未能记录阅读行为'));
  }
  function renderPulseFeed(list, items) {
    if(gateway.connected && !feed.mine && !demo) {
      list.replaceChildren(...items.map(item=>feedCard(item,'article',false,{date:item.published_at?.slice(0,10)})));
      return;
    }
    const days = new Map();
    for (const item of items) {
      const raw = item.disclosed_date_cst || item.published_at || '';
      const date = raw.match(/^\d{4}-\d{2}-\d{2}/)?.[0] ?? '日期未提供';
      if (!days.has(date)) days.set(date, []);
      days.get(date).push(item);
    }
    list.replaceChildren(...[...days].map(([date, entries]) =>
      node('section', 'pulse-day', node('header', 'pulse-day__heading', node('h2', '', date),
        node('span', '', entries.length + ' 条')),
        ...entries.map(item => feedCard(item, 'article', false, { date: date === '日期未提供' ? '' : date })))));
  }

  async function personalTopics(signal) {
    const live = gateway.connected;
    const envelope = live ? await gateway.request('topics', { signal }) : { data: (await fixtures)?.topics };
    const data = envelope.data ?? {};
    const mine = asList(data.live_topics).filter(item =>
      live ? item.source === 'user' || item.subscribed === true : demoTopics.has(item.topic_id));
    const names = new Map(mine.map(item => [item.topic_id, item.label || item.title]));
    if (personalTopic && !names.has(personalTopic)) personalTopic = '';
    const issue = live && personalTopic ? await gateway.request('topics', {
      params: { topic_id: personalTopic }, signal
    }) : envelope;
    const reports = asList(issue.data?.reports).filter(item => names.has(item.topic_id) &&
      (!personalTopic || item.topic_id === personalTopic));
    const manage = node('a', 'btn btn--accent', '前往专题工作台 →'); manage.href = '#/app/topics';
    return [row(manage, !live ? text('离线演示 · 关注记录保存在当前浏览器', 'prov') : null),
      mine.length ? tabs([['', '全部专题'], ...names], personalTopic, value => {
        personalTopic = value; renderRoute();
      }, 'pulse-chips') : null,
      availability(issue),
      reports.length ? node('div', 'pulse-list', ...reports.map(item => feedCard(item, 'report', false, {
        topicName: names.get(item.topic_id), date: (item.published_at || '').slice(0, 10)
      }))) :
        message(mine.length ? '这些专题还没有可阅读的简报。' : '在专题工作台定制或关注专题后，简报会汇集到这里。')];
  }

  async function pulse(signal) {
    if (!gateway.connected && !fixtures) return [notConnected()];
    const mode = tabs([['all', '全部资讯'], ['topics', '我的专题']], pulseMode,
      value => { pulseMode = value; renderRoute(); }, 'pilltab pilltab--slide');
    if (pulseMode === 'topics') return [mode, ...await personalTopics(signal)];
    const mine = feed.mine;
    const sample = !gateway.connected && fixtures ? (await fixtures).pulse : null;
    const sampleOutsideScope = sample && Object.keys(pulseScope).length > 0;
    const envelope = gateway.connected ? await gateway.request(mine ? 'articles/mine' : 'feed', {
      params: mine ? { limit: 20, cursor: feed.cursors.at(-1) } :
        { ...pulseScope, cursor: feed.cursors.at(-1), limit: 20, column: feed.column, label: feed.label }, signal
    }) : { status: 'normal', data: { items: (sampleOutsideScope ? [] : sample.important_signals).filter(item =>
      !feed.column || ({ reg: 'regulatory', rd: 'research', industry: 'industry' })[item.category] === feed.column) } };
    const data = envelope.data ?? {};
    const tools = gateway.connected ? node('details', 'pulse-more pulse-operations',
      node('summary', '', '更多操作'), row(
      action(mine ? '平台资讯' : '我的资讯', () => {
        feed.mine = !mine; feed.cursors = ['']; renderRoute();
      }),
      gateway.capabilities.async_jobs ? action('任务记录', openJobs) : null,
      action('通知' + (data.unread_notices ? ' · ' + data.unread_notices : ''), () => openNotifications()),
      action('在跟的研判', () => openJudgments()),
      action('数据说明', openGatewayMeta))) : null;
    const controls = row(
      feed.cursors.length > 1 ? action('上一页', () => {
        feed.cursors.pop(); renderRoute();
      }) : null,
      data.next_cursor ? action('下一页', () => {
        feed.cursors.push(data.next_cursor); renderRoute();
      }) : null);
    const telemetry = !sampleOutsideScope && sample?.telemetry_bar;
    const stats = telemetry && node('div', 'telemetry', ...[
      ['monthly_new_acceptances', '本月新增受理', 'regulatory'],
      ['overseas_moves', '海外动作', 'industry'],
      ['regulatory_alerts', '监管预警', 'regulatory']
    ].map(([key, label, column]) => {
      const card = node('button', 'telemetry__cell', node('div', 'telemetry__n', telemetry[key]),
        node('div', 'telemetry__l', label));
      card.type = 'button';
      card.addEventListener('click', () => { pulseMode = 'all'; feed.column = column; feed.label = ''; feed.cursors = ['']; renderRoute(); });
      return card;
    }));
    const items = [...asList(data.items)];
    if (sample) items.sort((a, b) =>
      String(b.disclosed_date_cst ?? '').localeCompare(String(a.disclosed_date_cst ?? '')));
    const list = node('div', 'pulse-list');
    const count = node('p', 'pulse-filter-count');
    count.setAttribute('role', 'status');
    const search = node('input', 'workbench-input');
    search.type = 'search'; search.placeholder = '搜索本页标题或主体'; search.value = pulseQuery;
    search.setAttribute('aria-label', '搜索本页资讯');
    const columnSelect = node('select', 'workbench-input', ...Object.entries(columns).map(([value, label]) => {
      const option = node('option', '', value ? label : '全部领域');
      option.value = value;
      return option;
    }));
    columnSelect.value = feed.column;
    columnSelect.setAttribute('aria-label', '资讯领域');
    columnSelect.addEventListener('change', () => {
      feed.column = columnSelect.value; feed.label = ''; feed.cursors = ['']; renderRoute();
    });
    const tracks = [...new Set(items.map(item => item.track).filter(value => value && value !== '—'))];
    const trackBar = tracks.length ? node('div', 'chiprow', node('span', 'cl', '赛道'),
      tabs([['', '全部赛道'], ...tracks.map(track => [track, track])], pulseTrack,
        value => { pulseTrack = value; renderRoute(); }, 'pulse-chips')) : null;
    const moreFilters = !mine || trackBar ? node('details', 'pulse-more',
      node('summary', '', '更多筛选'),
      node('div', 'pulse-more__filters',
        !mine ? row(action('视域 · ' + (scopeLabel(pulseScope) || (sample ? '江苏动态' : '全部')), openPulseScope)) : null,
        !mine && gateway.connected && data.available_labels?.length ? tabs([['', '全部标签'], ...data.available_labels.map(x => [x, x])], feed.label,
          value => { feed.label = value; feed.cursors = ['']; renderRoute(); }, 'pulse-chips') : null,
        trackBar)) : null;
    if (moreFilters) {
      moreFilters.open = pulseFiltersOpen;
      moreFilters.addEventListener('toggle', () => { pulseFiltersOpen = moreFilters.open; });
    }
    const selected = node('div', 'pulse-active');
    const natureButtons = tabs(pulseNatures, pulseNature, value => {
      pulseNature = value;
      pulseNatures.forEach(([key], index) => natureButtons.children[index].setAttribute('aria-pressed', String(key === value)));
      updateList();
    }, 'pulse-chips');
    function clearFilters() {
      pulseQuery = ''; pulseNature = ''; pulseTrack = ''; pulseScope = {};
      feed.column = ''; feed.label = ''; feed.cursors = ['']; renderRoute();
    }
    const seen=new Set();
    const observer=window.IntersectionObserver && gateway.connected ? new IntersectionObserver(entries=>{
      for(const entry of entries) if(entry.intersectionRatio>=0.5 && !document.hidden && !signal.aborted) {
        const id=entry.target.querySelector('[data-pulse-document]')?.dataset.pulseDocument;
        if(id&&!seen.has(id)){seen.add(id);activity(id,'impression');}
      }
    },{threshold:0.5}) : null;
    signal.addEventListener('abort',()=>observer?.disconnect(),{once:true});
    function updateList() {
      const query = pulseQuery.trim().toLowerCase();
      const shown = items.filter(item => {
        const nature = item.result_nature || (item.card_kind === 'lead' ? 'clue' : '');
        return (!pulseNature || nature === pulseNature) &&
          (!tracks.includes(pulseTrack) || item.track === pulseTrack) &&
          (!query || [item.title, item.company_group, item.lead, item.summary].some(value =>
            String(value ?? '').toLowerCase().includes(query)));
      });
      count.textContent = '本页显示 ' + shown.length + ' 条';
      const applied = [
        mine ? '我的资讯' : null, !mine && feed.column ? columns[feed.column] : null,
        !mine ? scopeLabel(pulseScope) : null, !mine ? feed.label : null,
        pulseNatures.find(([value]) => value && value === pulseNature)?.[1],
        tracks.includes(pulseTrack) ? pulseTrack : null, query ? '搜索：' + pulseQuery.trim() : null
      ].filter(Boolean);
      const hasFilters = applied.some(label => label !== '我的资讯');
      const clear = selected.querySelector('button');
      const chips = applied.map(label => tag(label, 'tag--info'));
      selected.replaceChildren(...chips);
      if (hasFilters) selected.append(clear || button('清除筛选', 'pulse-clear', clearFilters));
      observer?.disconnect();
      renderPulseFeed(list, shown);
      list.querySelectorAll('.pulse-card').forEach(card=>observer?.observe(card));
      if (!shown.length) list.append(message(items.length ? '当前筛选条件下没有资讯。' :
        envelope.message && envelope.message !== 'ok' ? envelope.message : '暂无已发布或生成的资讯。'));
    }
    search.addEventListener('input', () => { pulseQuery = search.value; updateList(); });
    updateList();
    const briefing = node('a', 'btn', '查看洞察报告 →');
    briefing.href = '#/app/daily';
    const alerts = action('监管预警 →', () => {
        feed.mine = false; feed.column = 'regulatory'; feed.label = ''; feed.cursors = [''];
        pulseNature = ''; pulseTrack = ''; pulseQuery = ''; renderRoute();
    });
    return [node('div', 'pulse-toolbar', mode, node('div', 'pulse-toolbar__actions',
      gateway.connected && gateway.capabilities.generated_content ? primary('定制资讯', composeBrief) : null, tools)),
      node('section', 'pulse-filter',
        node('div', 'pulse-filter__main', !mine ? columnSelect : null, search, moreFilters),
        node('div', 'pulse-filter__status',
          natureButtons, selected, count),
        node('div', 'pulse-filter__links', briefing, alerts, sample ? text('移动端离线样例', 'prov') : null)),
      sampleOutsideScope ? message('离线样例仅覆盖江苏重点监测范围。可清除筛选回到样例范围。') : null,
      stats, availability(envelope), list,
      controls.childElementCount ? controls : null];
  }

  const scopeNames = new Map();
  function scopeLabel(scope) {
    return Object.entries(scope).map(([key, value]) => scopeNames.get(key + ':' + value) || value).join(' · ');
  }
  function openPulseScope() {
    return drawerLoad('资讯视域', async signal => gateway.connected ?
      gateway.request('scope/options', { signal }) : { data: (await fixtures).scope }, envelope => {
      const data = envelope.data ?? {};
      const demoScope = !gateway.connected;
      const options = [
        ['space_code', '地区', asList(data.regions ?? data.space_scopes)],
        ['park_name', '园区', asList(data.parks ?? data.jiangsu_sub_parks)],
        ['pool_id', '监测池', asList(data.pools ?? data.monitoring_pools)]
      ];
      const form = node('form', 'workbench-scope');
      for (const [key, title, choices] of options) {
        if (!choices.length) continue;
        const select = node('select', 'workbench-input');
        select.name = key;
        const all = node('option', '', demoScope ? '样例默认范围' : '全部'); all.value = ''; select.append(all);
        for (const item of choices) {
          const value = typeof item === 'string' ? item : item[key] ?? item.code ?? item.name;
          if (!value || (demoScope && (item.default || value === '全省' || value === 'js_focus_43'))) continue;
          const label = item.label || value;
          scopeNames.set(key + ':' + value, label);
          const option = node('option', '', label); option.value = value; select.append(option);
        }
        select.value = pulseScope[key] || '';
        form.append(node('label', 'field', title, select));
      }
      const apply = node('button', 'btn btn--accent', '应用视域'); apply.type = 'submit';
      const useScope = scope => {
        pulseScope = scope; feed.cursors = ['']; drawer.close(); renderRoute();
      };
      if (form.childElementCount) form.append(row(apply, action('清除筛选', () => useScope({}))));
      form.addEventListener('submit', event => {
        event.preventDefault();
        useScope(Object.fromEntries([...new FormData(form)].filter(([, value]) => value)));
      });
      return [availability(envelope), form.childElementCount ? form : message('网关暂未返回可选视域。')];
    });
  }

  async function topics(signal) {
    const compose = node('section', 'mcpcta',
      node('div', '', node('h4', '', '自然语言定制专题'), text('描述希望持续监测的对象或研究问题，生成专题配方后可检查并保存。')),
      primary('定制专题 →', () => gateway.connected && gateway.capabilities.generated_content
        ? composeTopic() : setDrawer('定制专题', message('请连接已开启生成能力的移动网关。', showConnection))));
    if (!gateway.connected && !fixtures) return [compose, notConnected()];
    const envelope = gateway.connected ? await gateway.request('topics', { params: { topic_id: topic }, signal }) :
      { data: (await fixtures).topics };
    const data = envelope.data ?? {};
    const availableTopics = asList(data.live_topics);
    const selected = availableTopics.find(item => item.topic_id === topic);
    const filters = [['', '全部专题'], ...availableTopics.map(item => [item.topic_id, item.label || item.name || item.topic_name])];
    const reports = asList(data.reports).filter(item => !topic || item.topic_id === topic);
    function followControl(entry) {
      const id = entry.topic_id;
      const followed = gateway.connected ? entry.subscribed : demoTopics.has(id);
      const control = action(followed ? '取消关注' : '关注专题', async () => {
        control.disabled = true;
        try {
          if (gateway.connected) {
            await gateway.request('topics/' + segment(id) + '/subscribe', { body: { push: !followed } });
          } else {
            if (followed) demoTopics.delete(id); else demoTopics.add(id);
            save('bioradar.demo.followed-topics', [...demoTopics]);
          }
          personalTopic = '';
          await renderRoute();
          for (const replacement of target.querySelectorAll('[data-follow-topic]')) {
            if (replacement.dataset.followTopic === id) { replacement.focus({ preventScroll: true }); break; }
          }
        } catch (error) {
          control.disabled = false;
          setDrawer('专题关注', message(error.message));
        }
      });
      control.dataset.followTopic = id;
      control.setAttribute('aria-pressed', String(Boolean(followed)));
      return control;
    }
    const topicCards = node('section', 'sec topics-section', node('div', 'sec__t', node('h2', '', '可关注的专题')),
      tabs(filters, topic, value => { topic = value; renderRoute(); }),
      node('div', 'topicgrid', ...availableTopics.map((entry, index) => {
        const id = entry.topic_id;
        const latest = asList(data.reports).find(item => item.topic_id === id);
        const title = button(filters[index + 1][1], 'tcard__name topic-card-title', () => { topic = id; renderRoute(); });
        title.setAttribute('aria-pressed', String(topic === id));
        return node('article', 'tcard topic-summary', node('h3', '', title),
          latest ? node('p', 'tcard__latest', latest.title) :
            !topic || topic === id ? node('p', 'tcard__latest', '暂无简报') : null,
          latest && text((latest.disclosed_date_cst || latest.published_at || '').slice(0, 10), 'prov'),
          node('div', 'topic-card-actions', followControl(entry)));
      })));
    return [compose, gateway.connected ? row(
      gateway.capabilities.async_jobs ? action('任务记录', openJobs) : null) : offlineNote(),
    topicCards, availability(envelope),
    selected && gateway.connected && gateway.capabilities.generated_content ?
      row(primary('运行专题', () => submitJob('topics/' + segment(topic) + '/runs', {}))) : null,
    node('section', 'sec topics-section', node('div', 'sec__t', node('h2', '', '专题简报')),
      node('div', 'topic-brief-grid', ...reports.map(item => feedCard(item, 'report')))),
    !reports.length && message('暂无专题简报。')];
  }

  function sampleSignalContents(item, headingTag = 'h4') {
    return [node(headingTag, 'evidence-title', item.title),
      text(item.summary || item.template_title), text(item.guardrail_note, 'prov'),
      text([item.source, item.disclosed_date_cst, item.late_arrival_note].filter(Boolean).join(' · '), 'prov'),
      item.object_id || item.version_id ? node('div', 'evidence-links',
        item.object_id ? action('查看对象档案', () => openObject(item.object_id)) : null,
        item.version_id ? action('查看原件', () => openProvenance(item.version_id, true)) : null) : null];
  }

  function openSampleSignal(item) {
    setDrawer('证据卷宗', ...sampleSignalContents(item));
  }

  function openProvenance(id, sample = false, proof = null) {
    return drawerLoad('原件溯源', async signal => gateway.connected && !sample
      ? (proof ? gateway.request('provenance/hosted',{signal,body:{version_id:id,proof}}) : gateway.request('provenance/' + segment(id), { signal }))
      : { data: (await fixtures)?.provenance[id] }, envelope => {
      const record = envelope.data;
      if (!record) return [message('当前范围内没有可展示的原件。')];
      return [availability(envelope), node('h4', 'evidence-title', record.title || record.source_name || '来源记录'),
        text(record.excerpt || record.quoted_excerpt), text(record.version_id && '版本 ' + record.version_id, 'prov'),
        ...provenanceMedia(record.related_media, sample),
        ...asList(record.reader_sources).map(source => linkToSource(source.title || source.name || '原始来源', source.url)),
        linkToSource('打开官方来源 ↗', record.original_url)];
    });
  }

  function provenanceMedia(attachments, sample) {
    return asList(attachments).map((item, index) => {
      const label = item.title || (item.page_no ? '原件第 ' + item.page_no + ' 页' : '原件图片 ' + (index + 1));
      const content = node('div', 'evidence-media-preview');
      const control = action('查看图片', async () => {
        const task = drawerTask;
        control.disabled = true;
        content.replaceChildren(message('正在读取图片…'));
        try {
          const key = item.media_sha256;
          if (sample || !gateway.connected || typeof key !== 'string' || !/^[\w-]{1,128}$/.test(key)) {
            content.replaceChildren(message('当前数据未提供可读取的图片。可打开下方官方来源查看原件。'));
            return;
          }
          const image = await gateway.request('media/' + segment(key), { signal: task.signal, binary: true });
          if (task.signal.aborted) return;
          if (!/^image\/(png|jpe?g|webp|gif|avif)$/i.test(image.type)) {
            content.replaceChildren(message('网关未返回可预览的图片。')); return;
          }
          const url = URL.createObjectURL(image);
          task.signal.addEventListener('abort', () => URL.revokeObjectURL(url), { once: true });
          const img = node('img', 'evidence-media-image');
          img.alt = label; img.src = url;
          content.replaceChildren(img);
        } catch (error) {
          if (!task.signal.aborted) content.replaceChildren(message(error.status === 404 ?
            '共用网关暂未提供这张图片。可打开官方来源查看原件。' : error.message));
        } finally {
          if (!task.signal.aborted) control.disabled = false;
        }
      });
      return node('section', 'evidence-section', node('h4', '', label), control, content);
    });
  }

  const articleSamples = new Map();
  function openArticle(id, sample, fromFavorites = false, fromPulse = false) {
    if (sample) articleSamples.set(String(id), sample);
    if (fromPulse) history.replaceState({ ...history.state, pulseReturn: { id: String(id), top: window.scrollY } }, '');
    location.hash = '#/app/pulse/' + segment(id);
    history.replaceState({ ...history.state, fromFavorites, fromPulse }, '');
  }

  function openDocument(id, kind) {
    if (kind !== 'report') return openArticle(id);
    return drawerLoad('专题简报',
      signal => gateway.request('reports/' + segment(id), { signal }),
      envelope => documentContents(envelope, id, true));
  }

  function documentContents(envelope, id, report = false) {
  const documentData = envelope.data;
  restoreBookmarkPreview({ ...documentData, id }, report ? 'report' : 'article', true);
  const sources = asList(documentData.citations);
  const citations = new Map();
  sources.forEach((source, index) => {
    for (const key of [source.id, source.card_id, source.version_id].filter(Boolean)) {
      citations.set(key, { source, index });
    }
  });
  const footnotes = ids => asList(ids).map(key => citations.get(key)).filter(Boolean).map(({ index }) =>
    button('[' + (index + 1) + ']', 'askcite', () => {
      const target = find('#source-' + index);
      if (!target) return;
      target.closest('details').open = true;
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: 'nearest' });
    }));
  const classified = (item, classes = '') => node('p', classes,
    item.nature === 'clue' ? tag('线索 · 待核', 'tag--warn') : null,
    item.text, ...footnotes(item.citation_ids));
  const sourceRows = sources.map((source, index) => {
    const version = source.version_id || source.evidence_version_id;
    const card = node('section', 'card evidence-section',
      node('h4', '', '[' + (index + 1) + '] ' + (source.label || source.source_name || '参考来源')),
      text(source.support_note, 'prov'),
      ...asList(source.reader_sources).map(ref => linkToSource(ref.title || ref.name || '原始来源', ref.url)),
      version ? action('查看版本存证', () => openProvenance(version)) : null);
    card.id = 'source-' + index;
    card.tabIndex = -1;
    return card;
  });
  const blocks = asList(documentData.blocks).map(block => {
    let fragment;
    if (block.type === 'heading') fragment = node('h4', '', block.text);
    else if (block.type === 'paragraph') fragment = classified(block);
    else if (block.type === 'bullet_list') fragment = node('ul', '',
      ...asList(block.items).map(item => node('li', '', classified(item))));
    else if (block.type === 'stat_row') fragment = node('div', 'grid g2', ...asList(block.items).map(item =>
      node('div', 'card', node('strong', '', (item.value ?? '未提供') + (item.unit || '')),
        text(item.label), text(item.subtext, 'prov'), ...footnotes(item.citation_ids))));
    else if (block.type === 'table') fragment = node('div', 'workbench-table', text(block.caption),
      node('table', 'kvt', node('thead', '',
        node('tr', '', ...asList(block.columns).map(column => node('th', '', column)))),
      node('tbody', '', ...asList(block.rows).map(cells =>
        node('tr', '', ...asList(cells).map(cell => node('td', '', String(cell ?? '—'))))))),
      ...footnotes(block.citation_ids));
    else if (block.type === 'figure') fragment = node('figure', 'card', text(block.caption),
      ...footnotes([block.citation_id]),
      block.media_sha256 ? action('打开配图', () => openMedia(block.media_sha256, block.caption)) : null);
    else if (block.type === 'expert_commentary') fragment = node('aside', 'callout', tag('专家观点 · 待核'),
      text(block.author_name), text(block.quote_original), ...asList(block.points_zh).map(point => text(point)),
      linkToSource('查看原帖 ↗', block.source_url));
    else if (block.type === 'lead_notice') fragment = node('aside', 'callout callout--warn',
      tag('社媒线索 · 未经官方证实'), text(block.unverified_note), text(block.claim_zh),
      ...asList(block.alternatives).map(value => text('其他解释 · ' + value)), linkToSource('查看出处 ↗', block.source_url));
    else if (block.type === 'judgment_box') fragment = renderJudgment(documentData.judgment);
    else if (block.text) fragment = node('aside', 'callout', text(block.text));
    if (fragment && block.id) fragment.id = 'block-' + block.id;
    return fragment;
  });
  const changes = asList(documentData.changes ?? documentData.corrections).map(change =>
    node('div', 'callout', tag(change.type === 'withdrawal' ? '已撤回' : '更正记录', 'tag--warn'),
      text(change.reason || change.summary)));
  if (report) {
    for (const format of asList(documentData.exportable_formats).filter(value => ['md', 'docx'].includes(value))) {
      drawerFoot.prepend(action('导出 ' + format.toUpperCase(), () => exportReport(id, format)));
    }
  }
  const contents = blocks.length ? blocks : asList(documentData.sections).map(section =>
    node('section', 'evidence-section', node('h4', '', section.title), text(section.text || section.body),
      ...footnotes(section.citation_ids)));
  const evidenceSources = sourceRows.length ? node('details', 'evidence-source-list',
    node('summary', '', '证据与原件（' + sourceRows.length + '）'), ...sourceRows) : null;
  if (!report && documentData.evidence_sections?.length) {
    const evidence = node('details', 'evidence-source-list',
      node('summary', '', '查看证据'),
      ...documentData.evidence_sections.map(group => node('section', 'evidence-section',
        node('h4', '', group.title), ...asList(group.lines).map(line => text(line)))),
      ...sourceRows);
    evidence.firstElementChild.style.textAlign = 'right';
    evidence.addEventListener('toggle',()=>{if(evidence.open)activity(id,'evidence');});
    return [availability(envelope), documentData.withdrawn && message('本文已撤回。'),
      evidence, node('h1', 'evidence-title', documentData.title), text(documentData.published_at, 'prov'),
      ...changes, ...asList(documentData.blocks).flatMap((block,i) =>
        block.type === 'paragraph' ? [text(block.text)] : block.type === 'figure' ? [blocks[i]] : []),
      detailFeedback(documentData.doc_id || documentData.id || id, documentData.feedback)];
  }
  if (evidenceSources) evidenceSources.open = true;
  const fullText = contents.length ? node('details', 'evidence-source-list',
    node('summary', '', '完整正文'),
    asList(documentData.toc).length ? row(...documentData.toc.map(item => action(item.text,
      () => document.getElementById('block-' + item.block_id)?.scrollIntoView({ block: 'nearest' })))) : null,
    ...contents) : null;
  if (fullText && (!report || !sourceRows.length)) fullText.open = true;
  return [availability(envelope), documentData.withdrawn && message('本文已撤回。'),
    node(report ? 'h4' : 'h1', 'evidence-title', documentData.title), text(documentData.lead || documentData.summary, 'evidence-lead'),
    text(documentData.published_at, 'prov'), row(...entityTags(documentData.entity_tags)), ...changes,
    evidenceSources, fullText,
    detailFeedback(documentData.doc_id || documentData.id || id, documentData.feedback)];
  }
  function entityTags(tags) {
    return gateway.connected ? asList(tags).filter(item => item?.tag_id && item.label)
      .map(item => button(item.label, 'chip', () => openTagPage(item.tag_id))) : [];
  }
  function openTagPage(id, page = 1, column = '') {
    const path = 'tags/' + segment(id);
    return drawerLoad('实体相关资讯', signal => Promise.all([
      gateway.request(path + '/feed', { params: { page, page_size: 20, column }, signal }),
      gateway.request(path + '/summary', { signal })
    ]), ([feed, summary]) => {
      const data = feed.data ?? {};
      const items = asList(data.items);
      return [node('h4', 'evidence-title', data.tag?.label || '相关资讯'), availability(feed), availability(summary),
        summary.status === 'summary_unavailable' ? message('暂无实体概况。') :
          node('section', 'evidence-section', ...asList(summary.data?.blocks).flatMap(block => [
            text(block.text), ...asList(block.items).map(item => text(item.text))
          ])),
        tabs(Object.entries(columns), column, value => openTagPage(id, 1, value), 'subtab'),
        ...items.map(item => feedCard(item)), !items.length && message('该标签暂无可见资讯。'),
        row(page > 1 ? action('上一页', () => openTagPage(id, page - 1, column)) : null,
          data.next_page ? action('下一页', () => openTagPage(id, data.next_page, column)) : null)];
    });
  }
  function openJudgments(page = 1) {
    return drawerLoad('在跟的研判', signal => gateway.request('judgments', { params: { page }, signal }), envelope => {
      const data = envelope.data ?? {};
      const items = asList(data.items);
      return [availability(envelope), ...items.map(renderJudgment),
        !items.length && message('暂无已形成的研判。'),
        row(page > 1 ? action('上一页', () => openJudgments(page - 1)) : null,
          data.next_page ? action('下一页', () => openJudgments(data.next_page)) : null)];
    });
  }
  function renderJudgment(judgment) {
    if (!judgment) return null;
    const labels = { open: '待跟踪', tracking: '跟踪中', confirmed: '已有确认', refuted: '已证伪',
      expired: '已到期', corrected: '已更正', corroborated: '已有旁证', retracted: '已撤回',
      closed: '已结案', decayed: '已到期' };
    const notes = (title, entries) => asList(entries).length ?
      node('section', 'evidence-section', node('h4', '', title),
        node('ul', '', ...entries.map(entry => node('li', '', entry)))) : null;
    return node('aside', 'callout',
      tag((judgment.alert_level === 'worth_watching_hint' ? '值得跟' : '研究判断') +
        ' · ' + (labels[judgment.state] || '状态待确认')),
      text(judgment.claim), text(judgment.why_flagged),
      notes('也可能是', judgment.alternatives), notes('出现以下情况则撤回', judgment.falsifiers),
      text(judgment.review_by && '复看日期 ' + judgment.review_by, 'prov'),
      ...asList(judgment.state_history).map(entry =>
        text([entry.at, labels[entry.state] || '状态更新', entry.note].filter(Boolean).join(' · '), 'prov')));
  }
  function detailFeedback(id, previous) {
    const status = node('p', 'prov', '');
    let selected = typeof previous === 'string' ? previous : previous?.mark;
    const group = row();
    for (const [value, label] of [['useful', '有用'], ['useless', '没用'], ['known', '已知']]) {
      const control = action(label, async () => {
        for (const item of group.children) item.disabled = true;
        try {
          const mark = selected === value ? null : value;
          await gateway.request('docs/' + segment(id) + '/feedback', { body: { mark } });
          selected = mark;
          for (const item of group.children) item.setAttribute('aria-pressed', String(item.dataset.mark === mark));
          status.textContent = '已保存反馈。';
        } catch (error) { status.textContent = error.message; }
        finally { for (const item of group.children) item.disabled = false; }
      });
      control.dataset.mark = value;
      control.setAttribute('aria-pressed', String(selected === value));
      group.append(control);
    }
    return node('section', 'evidence-section', node('h4', '', '反馈'), group, status);
  }
  async function exportReport(id, format) {
    try {
      const blob = await gateway.request('reports/' + segment(id) + '/export', { params: { format }, binary: true });
      const fileUrl = URL.createObjectURL(blob);
      const link = node('a', '', '下载');
      link.href = fileUrl; link.download = 'BioRadar-report.' + format;
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(fileUrl), 30000);
    } catch (error) { drawerBody.append(message(error.message)); }
  }
  function promptForm(title, label, onSubmit) {
    const input = node('textarea', 'workbench-input');
    input.rows = 5; input.maxLength = 4000; input.required = true;
    const status = node('p', 'prov', '提交后可在任务记录中查看进展。');
    const submit = node('button', 'btn btn--accent', '提交任务'); submit.type = 'submit';
    const form = node('form', '', node('label', 'field', label, input), submit, status);
    setDrawer(title, form);
    let attempt;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const prompt = input.value.trim();
      if (submit.disabled || prompt.length < 2) { status.textContent = '请填写至少两个字的研究问题。'; return; }
      if (!attempt || attempt.prompt !== prompt) attempt = { prompt, key: crypto.randomUUID() };
      submit.disabled = true; status.textContent = '正在提交…';
      try { await onSubmit(prompt, attempt.key); }
      catch (error) { submit.disabled = false; status.textContent = error.message; }
    });
  }
  function composeBrief() { promptForm('定制资讯', '研究问题', (prompt, key) => submitJob('articles/generate', { prompt }, key)); }
  function composeTopic() { promptForm('定制专题', '专题需求', (prompt, key) => submitJob('topics/mcp-compile', { prompt }, key)); }
  async function submitJob(path, body, key = crypto.randomUUID()) {
    try {
      const response = await gateway.request(path, { body, key });
      openJobs(response.data.job_id);
    } catch (error) {
      if (path.endsWith('/runs')) setDrawer('运行专题', message(error.message, () => submitJob(path, body, key)));
      else throw error;
    }
  }
  function openJobs(highlight = '') {
    return drawerLoad('任务记录', signal => gateway.request('jobs', { signal }), envelope =>
      [row(action('刷新', () => openJobs(highlight))), ...asList(envelope.data).map(item => {
        const status = { queued: '排队中', running: '处理中', succeeded: '已完成', failed: '生成失败' }[item.status] || item.status;
        return node('div', 'card evidence-section',
          node('strong', '', ({ compile: '专题编译', brief: '资讯生成', topic_report: '专题运行' })[item.kind] || item.kind),
          tag(status, item.job_id === highlight ? 'tag--info' : ''), text(item.error_message || item.created_at, 'prov'),
          item.kind === 'compile' && item.status === 'succeeded' ?
            action('查看配方并保存', () => openCompile(item.job_id)) :
            item.result_id ? action('查看内容', () => openDocument(item.result_id, item.kind === 'topic_report' ? 'report' : 'article')) : null);
      }), !asList(envelope.data).length && message('暂无任务。')]);
  }
  function openCompile(id) {
    return drawerLoad('专题配方', signal => gateway.request('jobs/' + segment(id), { signal }), envelope => {
      const result = envelope.data?.result;
      if (!result?.recipe_id) return [message('配方尚未就绪。')];
      const name = node('input', 'workbench-input'); name.maxLength = 200; name.value = result.suggested_topic_name || '';
      const status = node('p', 'prov', '');
      const saveButton = primary('保存并置顶专题', async () => {
        if (!name.value.trim() || saveButton.disabled) return;
        try {
          saveButton.disabled = true;
          await gateway.request('topics/mcp-create', { body: {
            recipe_id: result.recipe_id, topic_name: name.value.trim(), pin_to_home: true
          } });
          drawer.close(); location.hash = '/app/topics'; renderRoute();
        } catch (error) { saveButton.disabled = false; status.textContent = error.message; }
      });
      return [text(result.recipe?.objective), ...asList(result.recipe?.questions).map(question => text(question)),
        node('label', 'field', '专题名称', name), saveButton, status];
    });
  }

  function openNotifications(page = 1) {
    return drawerLoad('站内通知', signal => gateway.request('notifications', { params: { page, page_size: 20 }, signal }),
      envelope => {
        const items = asList(envelope.data?.items);
        const markRead = (ids, all) => async () => {
          try {
            await gateway.request('notifications/read', { body: all ? { all: true } : { notice_ids: ids } });
            openNotifications(page);
          } catch (error) { drawerBody.append(message(error.message)); }
        };
        return [row(action('全部已读', markRead([], true)),
          page > 1 ? action('上一页', () => openNotifications(page - 1)) : null,
          envelope.data?.next_page ? action('下一页', () => openNotifications(envelope.data.next_page)) : null),
        ...items.map(item => {
          const id = item.notice_id || item.id;
          return node('article', 'card evidence-section', node('h4', '', item.title || '内容更新'),
            text(item.summary), text(item.created_at, 'prov'),
            ...asList(item.field_diffs).map(diff => text([diff.field, diff.before, diff.after].filter(value => value != null).join(' · '))),
            item.content_id || item.doc_id ? action('查看内容', () => openDocument(item.content_id || item.doc_id, item.topic_id ? 'report' : 'article')) : null,
            !item.read && id ? action('标为已读', markRead([id], false)) : null);
        }), !items.length && message('暂无通知。')];
      });
  }
  function openGatewayMeta() {
    return drawerLoad('数据说明', signal => gateway.request('meta', { signal }), envelope => {
      const { sources, not_connected: missing } = envelope.data ?? {};
      return [availability(envelope), ...asList(sources).map(item =>
        text([item.name, item.fresh_to && '更新至 ' + item.fresh_to].filter(Boolean).join(' · '))),
      ...asList(missing).map(item => text([item.name, item.note].filter(Boolean).join(' · '), 'prov')),
      !asList(sources).length && message('暂未取得来源更新日期，请以文章中的资料日期为准。')];
    });
  }

  function openSearch() {
    if (!fixtures) { setDrawer('全局检索 · 对象档案', unavailable()); return; }
    const query = node('input', 'workbench-input'); query.type = 'search'; query.placeholder = '输入对象名称或别名';
    const results = node('div', 'qfindlist');
    const submit = node('button', 'btn btn--accent', '检索'); submit.type = 'submit';
    const form = node('form', 'qfind', query, submit);
    const task = setDrawer('全局检索 · 对象档案', form, results);
    let sequence = 0;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const value = query.value.trim();
      if (!value) return;
      const currentSearch = ++sequence;
      results.replaceChildren(message('正在检索…'));
      try {
        const envelope = { data: { items: (await fixtures).catalog.filter(item =>
          [item.name, ...asList(item.aliases)].some(part => String(part ?? '').toLowerCase().includes(value.toLowerCase()))) } };
        if (task.signal.aborted || currentSearch !== sequence) return;
        if (!envelope) { results.replaceChildren(unavailable()); return; }
        const hits = asList(envelope.data?.items ?? envelope.data?.candidates);
        results.replaceChildren(...[fixtures && offlineNote(), availability(envelope), ...hits.map(item =>
          button(item.name || item.object_id, 'qfindhit', () => openObject(item.object_id))),
        !hits.length && message('当前范围内未命中对象。')].filter(Boolean));
      } catch (error) {
        if (!task.signal.aborted && currentSearch === sequence) results.replaceChildren(message(error.status === 404
          ? '当前移动网关未提供对象检索接口。' : error.message));
      }
    });
    query.focus();
  }
  function openObject(id, layer = 'layer1_ingredient') {
    return drawerLoad('对象档案', async () => ({ data: (await fixtures)?.objects[id] }),
    envelope => {
      const item = envelope.data;
      if (!item?.header) return [availability(envelope), message('样例或网关未收录该对象档案。')];
      const record = item[layer];
      const groups = Array.isArray(record) ? record : record ? Object.entries(record).flatMap(([key, value]) =>
        Array.isArray(value) ? value.map(entry => typeof entry === 'object' ? entry : { [key]: entry }) : [{ [key]: value }]) : [];
      const fields = groups.map(entry => node('div', 'card evidence-section',
        ...Object.entries(entry).filter(([key, value]) => key !== 'version_id' && value != null && typeof value !== 'object')
          .map(([key, value]) => text(key + ' · ' + value)),
        entry.version_id ? action('查看原件', () => openProvenance(entry.version_id, true)) : null));
      return [fixtures && offlineNote(), availability(envelope), node('h4', 'evidence-title', item.header.name_cn || item.header.name),
        tabs([['layer1_ingredient', 'L1 活性成分'], ['layer2_pipelines', 'L2 在研管线'], ['layer3_products', 'L3 上市产品']],
          layer, value => openObject(id, value)), ...fields, !fields.length && message('当前层级无可展示资料。')];
    });
  }

  let month, day = '', calType = '';
  async function calendar(signal) {
    const fixture = fixtures ? (await fixtures).calendar : null;
    month ??= fixture?.month ?? new Intl.DateTimeFormat('sv-SE', {
      timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit'
    }).format(new Date());
    const response = fixture ? { data: fixture } : gateway.connected ? await gateway.request('calendar', {
      params: { month, type: !calType || calType === 'watched' ? 'all' : calType }, signal
    }) : null;
    const synced = response?.data?.synced_at;
    const earliest = response?.data?.earliest_month;
    const freshness = synced && message('最近同步 · ' + new Date(synced).toLocaleString('zh-CN', {
      timeZone: 'Asia/Shanghai', hour12: false
    }));
    const items = asList(response?.data?.milestones).filter(item => typeof item.date === 'string' && item.date.startsWith(month) &&
      (!calType || item.type === calType || (calType === 'js' && item.is_js) ||
        (calType === 'watched' && watched.has(item.milestone_id))));
    const days = [...new Set(items.filter(item => item.date_precision === 'exact').map(item => item.date))].sort();
    function move(offset) {
      const date = new Date(month + '-01T00:00:00Z');
      date.setUTCMonth(date.getUTCMonth() + offset); month = date.toISOString().slice(0, 7); day = ''; renderRoute();
    }
    const previous = action('‹', () => move(-1));
    const next = action('›', () => move(1));
    previous.setAttribute('aria-label', '上个月');
    previous.disabled = Boolean(earliest && month <= earliest);
    next.setAttribute('aria-label', '下个月');
    const dateStrip = node('div', 'weekstrip', ...['', ...days].map(value => {
      const label = value ? '周' + '日一二三四五六'[new Date(value + 'T12:00:00Z').getUTCDay()] : '全部节点';
      const cell = node('button', 'weekcell', node('b', '', value ? value.slice(-2) : '本月'), label);
      cell.type = 'button';
      cell.setAttribute('aria-pressed', String(day === value));
      if (value) cell.setAttribute('aria-label', value + ' ' + label);
      cell.addEventListener('click', () => { day = value; renderRoute(); });
      return cell;
    }));
    return [fixture ? offlineNote() : response ? availability(response) : notConnected(), freshness,
      row(node('div', 'calmove', previous, node('strong', '', month), next),
      tabs([['', '全部'], ['js', '江苏动态'], ['reg', '监管'], ['patent', '专利'], ['trial', '临床'], ['tcm', '中药'], ['watched', '已关注']],
        calType, value => { calType = value; day = ''; renderRoute(); })),
    dateStrip,
    ...['exact', 'estimated_month'].flatMap(precision => {
      const group = items.filter(item => item.date_precision === precision && (!day || item.date === day));
      return group.length ? [node('section', 'calgroup', node('h2', '', precision === 'exact' ? '精确日期' : '预计月份'),
        ...group.map(item => node('article', 'calitem', node('div', 'd',
          precision === 'exact' ? item.date.slice(5) : item.date.slice(0, 7),
          node('small', '', precision === 'exact' ? '精确日期' : '预计月份')),
        node('div', '', node('h4', '', item.title), node('div', 'row', tag(item.badge_label, 'tag--info'), tag(item.org_name)), row(
          item.version_id ? action('查看原件', () => openProvenance(item.version_id, true)) : null,
          action(watched.has(item.milestone_id) ? '取消关注' : '关注节点', () => {
            if (watched.has(item.milestone_id)) watched.delete(item.milestone_id); else watched.add(item.milestone_id);
            save('bioradar.calendar.watch', [...watched]); renderRoute();
          }))))))] : [];
    }), response && !items.length && message('当前月份或筛选条件下未收录节点。')];
  }
  async function radar(signal) {
    const { createSituation } = await import('./situation/view.mjs?v=20261211-ask-motion');
    return [await createSituation(signal, { gateway: demo ? null : gateway, refresh: renderRoute })];
  }

  function askHeading(signal) {
    const arrow = node('span', '', '→');
    arrow.setAttribute('aria-hidden', 'true');
    const viewRadar = node('a', 'ask-heading-link', '查看全球态势', arrow);
    viewRadar.href = '#/app/radar';
    const canvas = node('canvas', 'ask-heading-globe');
    canvas.setAttribute('aria-hidden', 'true');
    import('./situation/view.mjs?v=20261211-ask-motion')
      .then(({ mountGlobePreview }) => {
        if (!signal.aborted) return mountGlobePreview(canvas, signal, { gateway: demo ? null : gateway });
      })
      .catch(() => { if (!signal.aborted) canvas.hidden = true; });
    return node('header', 'view__head ask-heading',
      node('div', 'ask-heading-copy', node('h1', '', '问雷达'),
        node('p', 'ask-heading-slogan', '查清数据，沿证据做判断。'),
        text(intros.ask, 'lede')),
      node('div', 'ask-heading-visual', canvas, viewRadar));
  }

  function liveAsk(input,send,form,answer) {
    const signal=routeTask.signal;
    let thread=null, serial=0;
    const log=node('div');
    function turn(question,result) {
      const refs=asList(result.citations);
      const blocks=[...asList(result.answer_blocks),...asList(result.facts),...asList(result.clues)];
      return node('article','askans',text(question,'askans__q'),
        ...blocks.map(block=>text(block.text||block.heading||block.title)),
        ...refs.map((ref,i)=>ref.version_id && ref.provenance_proof
          ? action('['+(i+1)+'] '+(ref.label||ref.title||'查看原件'),()=>openProvenance(ref.version_id,false,ref.provenance_proof))
          : text(ref.label||ref.title,'prov')),
        text(result.coverage_statement,'prov'));
    }
    async function show(id,before) {
      if(send.disabled)return;
      const seq=++serial;
      try {
        const {data}=await gateway.request('ask/history/'+segment(id),{signal, params:{before}});
        if(seq!==serial||signal.aborted)return;
        if(!before){
          thread=data.can_follow?id:null;
          answer.replaceChildren();
          log.replaceChildren();
          if(!data.can_follow)answer.append(message('这段对话已无法接续，请重新提问。'));
        } else answer.querySelector('.earlier-turns')?.remove();
        answer.prepend(...data.turns.map(item=>turn(item.question,item.answer)));
        if(data.before)answer.prepend(button('查看更早问答','btn earlier-turns',()=>show(id,data.before)));
      } catch(e) {if(seq===serial&&!signal.aborted)log.replaceChildren(message(e.message));}
    }
    async function recent(offset=0) {
      if(send.disabled)return;
      const seq=++serial;
      try {
        const {data}=await gateway.request('ask/history',{signal,params:{offset}});
        if(seq!==serial||signal.aborted)return;
        log.replaceChildren(...data.items.map(item=>row(action(item.question,()=>show(item.conversation_id)),
          action('删除',async()=>{
            if(send.disabled||!confirm('删除这段对话的全部问答？'))return;
            try {
              await gateway.request('ask/history/'+segment(item.conversation_id)+'/delete',{signal,body:{}});
              if(thread===item.conversation_id){thread=null;answer.replaceChildren();}
              recent();
            } catch(e){if(!signal.aborted)log.replaceChildren(message(e.message));}
          }))));
        if(!data.items.length)log.append(message('还没有问答记录。'));
        if(offset)log.append(action('上一页',()=>recent(offset-20)));
        if(data.has_more)log.append(action('下一页',()=>recent(offset+20)));
      } catch(e){if(!signal.aborted)log.replaceChildren(message(e.message));}
    }
    form.onsubmit=async event=>{
      event.preventDefault();
      const query=input.value.trim();
      if(!query||send.disabled)return;
      serial++;
      log.replaceChildren();
      send.disabled=true;
      input.value='';
      const status=message('正在读取证据…');
      answer.append(status);
      try {
        const {data}=await gateway.request('ask',{signal,body:{query,...(thread?{conversation_id:thread}:{})}});
        if(signal.aborted)return;
        thread=data.can_follow?data.conversation_id:null;
        status.replaceWith(turn(query,data));
      } catch(e){
        if(e.status===410)thread=null;
        if(!input.value)input.value=query;
        if(!signal.aborted)status.replaceWith(message(e.message));
      } finally {send.disabled=false;}
    };
    return [row(action('新对话',()=>{if(!send.disabled){serial++;thread=null;answer.replaceChildren();log.replaceChildren();input.value='';}}),
      action('问答历史',()=>recent())),log,form,text('问答按账号保存，最后一轮后 7 天内可追问。','prov'),answer];
  }

  function ask() {
    let mode = 'query';
    const input = node('input', 'workbench-input'); input.type = 'search'; input.placeholder = '输入问题，查看可核对的事实和线索';
    const answer = node('div');
    const send = node('button', 'ask-send');
    send.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6"/></svg>';
    send.type = 'submit'; send.setAttribute('aria-label', '发送问题');
    const form = node('form', 'askbar', input, send);
    const controls = node('div', 'ask-switch');
    const help = node('p', 'ask-mode-help');
    const examples = node('div', 'asksamples');
    const update = () => controls.replaceChildren(tabs([['query', '查数问图'], ['deep', '深度研判']], mode, value => {
      mode = value; answer.replaceChildren(); update(); updateExamples();
    }, 'pilltab pilltab--slide'));
    function updateExamples() {
      help.textContent = mode === 'query' ? '查询对象、事件和指标，查看可追溯的出处。' :
        '按支持证据、反面解释和缺口组织材料，供研究员研判。';
      const questions = mode === 'query' ? ['江苏 ADC 赛道位次如何？', '查询尼莫地平片持有人'] :
        ['评估 GLP-1 与 MASH 的机制证据'];
      examples.replaceChildren(...questions.map(question => button(question, 'asksample', () => {
        input.value = question; form.requestSubmit();
      })));
    }
    update();
    updateExamples();
    if (gateway.connected && !demo) return liveAsk(input,send,form,answer);
    if (!fixtures) { input.disabled = send.disabled = true; return [controls, help, form, unavailable()]; }
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const query = input.value.trim();
      if (!query || send.disabled) return;
      const task = routeTask; const requestedMode = mode;
      send.disabled = true; answer.replaceChildren(message('正在读取证据…'));
      try {
        const data = await fixtures;
        if (task.signal.aborted || mode !== requestedMode) return;
          if (mode === 'deep') {
            if (!/GLP.?1|MASH/i.test(query)) { answer.replaceChildren(message('样例覆盖 GLP-1 与 MASH，可用该关键词预览。')); return; }
            answer.replaceChildren(node('article', 'askans', node('h3', '', '机制证据样例'),
              text(data.mechanism.evidence_grade), ...asList(data.mechanism.material_notes).map(note => text(note, 'prov'))));
            return;
          }
          const envelope = /尼莫地平|NCT04892102/i.test(query) ? { data: data.ask.product } :
            /苏沪|江苏|上海|ADC/i.test(query) ? { data: data.ask.region } : { status: 'partial_coverage', data: {} };
        const result = envelope.data ?? {};
        const references = new Map(asList(result.citations).map(citation => [citation.id, citation]));
        const group = (title, entries) => asList(entries).length ? node('section', 'asksect',
          node('h4', '', title), ...entries.map(item => node('div', 'askline', node('div', 'askline__tx', item.text,
            ...asList(item.citation_ids).map(id => references.get(id)).filter(ref => ref?.version_id)
              .map(ref => button(ref.label || '依据', 'askcite', () => openProvenance(ref.version_id, true))))))) : null;
        answer.replaceChildren(...[availability(envelope),
          node('article', 'askans', text(query, 'askans__q'), group('已提供的事实', result.facts), group('待核线索', result.clues),
            ...asList(result.followups).map(question => action(question, () => { input.value = question; form.requestSubmit(); })),
            !asList(result.facts).length && !asList(result.clues).length && message('当前覆盖范围内未返回可展示的回答。'))].filter(Boolean));
      } catch (error) {
        if (!task.signal.aborted) answer.replaceChildren(message(error.status === 404 ? '当前移动网关未提供问雷达接口。' : error.message));
      } finally { send.disabled = false; }
    });
    return [offlineNote(), controls, help, form, examples,
      row(action('清空问答', () => { input.value = ''; answer.replaceChildren(); })), answer,
      text('研判按出处组织事实、待核线索和证据缺口，结论由研究员作出。', 'askdisc')];
  }
  function about(signal) {
    const link = (title, path, classes = 'btn') => {
      const anchor = node('a', classes, title); anchor.href = '#/app/' + path; return anchor;
    };
    function openCase(version) {
      if (version === 'mechanism') {
        return setDrawer('机制证据评估 · 演示样例',
          node('h4', 'evidence-title', mechanismExample.title),
          ...[['待评估的声明', mechanismExample.claim], ['支撑材料', mechanismExample.support],
            ['证据缺口', mechanismExample.gap]].map(([label, value]) =>
            node('section', 'evidence-section', node('h4', '', label), text(value))),
          text('候选药 A 和通路 B 为虚构示例，用于演示证据判断流程。', 'prov'));
      }
      if (version) return drawerLoad('试验登记证据 · 演示样例', async () => {
        const { fixtureApi } = await import('./daily-fixture.mjs');
        return fixtureApi.evidence(version);
      }, ({ evidence }) => evidence ? [
        node('h4', 'evidence-title', evidence.label),
        text('样例采集日期 · ' + evidence.capturedAt, 'prov'),
        text(evidence.excerpt),
        linkToSource('打开官方登记（当前页面） ↗', evidence.url),
        action('返回情报卡', () => openCase())
      ] : [message('暂无该版本的证据。')]);
      return setDrawer('情报卡 · 试验登记示例',
        node('h4', 'evidence-title', 'NCT07028268 主要完成日期推迟'),
        text('上一版预计 2025 年 12 月，当前版预计 2026 年 12 月。登记未说明推迟原因。'),
        row(action('上一版原件摘录', () => openCase('trial-07028268-prior')),
          action('当前版原件摘录', () => openCase('trial-07028268-current'))),
        link('阅读洞察报告 →', 'daily'));
    }
    return [createAboutFlow({ node, button, signal, onReport: openCase })];
  }
  async function refreshFavoritesAfterRemoval(control) {
    const before = [...target.querySelectorAll('.favorite-list article h2 button')];
    const index = before.indexOf(control.closest('article')?.querySelector('h2 button'));
    await renderRoute();
    if (current !== 'favorites') return;
    const after = [...target.querySelectorAll('.favorite-list article h2 button')];
    (after[Math.min(Math.max(0, index), after.length - 1)] ??
      target.querySelector('.favorite-empty a'))?.focus();
  }
  function favoritePage(signal) {
    const sample = demo && !gateway.connected;
    const accountId = gateway.accountId;
    const stored = Object.entries(bookmarks).filter(([, item]) =>
      item.sample === sample && (sample || item.accountId == null || item.accountId === accountId));
    const daily = ui.getDailyFavorites();
    const count = text('共 ' + (stored.length + daily.length) + ' 条 · 收藏保存在当前浏览器', 'prov');
    if (!stored.length && !daily.length) {
      const entry = node('a', 'btn', '浏览资讯');
      entry.href = '#/app/pulse';
      return [count, node('div', 'favorite-empty', message('暂无收藏。'), entry)];
    }
    const savedCard = item => feedCard({ title: item.title, ...item.preview, id: item.id }, item.kind, true);
    const entries = stored.map(([key, item]) => ({
      key, item, slot: node('div', '', savedCard(item))
    }));
    const missing = entries.filter(({ item }) => !item.preview);
    if (sample && missing.length) {
      fixtures?.then(fixture => {
        if (signal.aborted) return;
        for (const { key, item, slot } of missing) {
          const list = item.kind === 'report' ? fixture.topics?.reports : fixture.pulse?.important_signals;
          const match = asList(list).find(entry => String(documentId(entry)) === String(item.id));
          if (!match || bookmarks[key] !== item) continue;
          const updated = restoreBookmarkPreview(match, item.kind);
          if (updated) slot.replaceChildren(savedCard(updated));
        }
      }).catch(() => { /* Keep the saved title if the demo fixture is unavailable. */ });
    }
    const reports = daily.map(item => {
      const remove = action('取消收藏', () => { item.remove(); refreshFavoritesAfterRemoval(remove); });
      return node('article', 'saved-card favorite-story',
        node('div', 'favorite-story__body',
          node('h2', '', button(item.title, 'feed__ttl workbench-story-link', item.open)),
          text('洞察报告 · ' + item.date, 'prov')),
        row(action('证据卷宗', item.open), remove));
    });
    return [count, node('div', 'favorite-list', ...reports, ...entries.map(entry => entry.slot))];
  }

  const views = { pulse, topics, radar, calendar, ask, about, favorites: favoritePage };
  async function renderRoute() {
    routeTask?.abort();
    if (!showPage(location.hash)) return;
    updateAccount();
    const articleRoute = location.hash.match(/^#\/app\/pulse\/([^/?#]+)$/);
    const pulseReturn = location.hash === '#/app/pulse' && renderedHash !== location.hash ? history.state?.pulseReturn : null;
    renderedHash = location.hash;
    const requested = articleRoute ? 'pulse' : location.hash.match(/^#\/app\/([a-z]+)$/)?.[1];
    current = Object.hasOwn(labels, requested) ? requested : 'daily';
    const task = routeTask = new AbortController();
    find('#view').dataset.page = articleRoute ? 'article' : current;
    find('#daily-view').hidden = current !== 'daily';
    target.hidden = current === 'daily';
    find('#archive').hidden = current !== 'daily';
    document.title = labels[current] + ' · BioRadar';
    for (const link of document.querySelectorAll('.rail__link[data-view]')) {
      if (link.dataset.view === current) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    if (articleRoute) {
      document.title = '资讯正文 · BioRadar';
      const fromFavorites = history.state?.fromFavorites;
      const back = node('a', 'btn article-back', fromFavorites ? '返回收藏' : '返回资讯');
      back.href = fromFavorites ? '#/app/favorites' : '#/app/pulse';
      if (history.state?.fromPulse) back.addEventListener('click', event => {
        if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        history.back();
      });
      const body = node('article', 'card article-reading', message('正在加载资讯…'));
      target.replaceChildren(back, body);
      window.scrollTo({ top: 0, behavior: 'instant' });
      try {
        const id = decodeURIComponent(articleRoute[1]);
        let content;
        if (gateway.connected) {
          content = documentContents(await gateway.request('articles/' + segment(id), { signal: task.signal }), id);
        } else {
          const fixture = await fixtures;
          const sample = articleSamples.get(id) ?? asList(fixture?.pulse?.important_signals)
            .find(item => String(item.doc_id || item.article_id || item.report_id || item.id || item.event_id) === id);
          content = sample ? sampleSignalContents(sample, 'h1') : [message('找不到这条资讯。')];
        }
        if (!task.signal.aborted) {
          body.replaceChildren(...content.filter(Boolean));
          if (gateway.connected && !demo) {
            const owner=gateway.accountId;
            let started=document.hidden?null:performance.now();
            const finish=()=>{
              if(started===null)return;
              const ms=Math.min(3600000,Math.round(performance.now()-started));
              started=null;
              if(ms>=1000 && gateway.accountId===owner)activity(id,'dwell',ms);
            };
            document.addEventListener('visibilitychange',()=>{if(document.hidden)finish();else started=performance.now();},{signal:task.signal});
            task.signal.addEventListener('abort',finish,{once:true});
          }
          const title = body.querySelector('h1');
          if (title) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
        }
      } catch (error) {
        if (!task.signal.aborted) {
          updateAccount();
          body.replaceChildren(message(error.message, renderRoute));
        }
      }
      return;
    }
    if (current === 'daily') {
      if (!dailyStarted) { dailyStarted = true; startDaily(); }
      return;
    }
    const title = current === 'about' || current === 'radar' ? [] :
      [current === 'ask' ? askHeading(task.signal) : heading(current === 'pulse' ? '资讯 · 监测台' : labels[current], intros[current])];
    target.replaceChildren(...title, message('正在加载…'));
    if (current === 'radar') window.scrollTo(0, 0);
    try {
      const contents = await views[current](task.signal);
      if (!task.signal.aborted) {
        target.replaceChildren(...title, ...contents.filter(Boolean));
        if (pulseReturn) {
          target.querySelector(`[data-pulse-document="${CSS.escape(pulseReturn.id)}"]`)?.focus({ preventScroll: true });
          window.scrollTo({ top: pulseReturn.top, behavior: 'instant' });
        }
      }
    } catch (error) {
      updateAccount();
      if (!task.signal.aborted) target.replaceChildren(...title, message(error.message, renderRoute));
    }
  }
  connection.addEventListener('click', showConnection);
  find('#object-search').addEventListener('click', openSearch);
  drawer.addEventListener('close', () => drawerTask?.abort());
  window.addEventListener('hashchange', () => { if (drawer.open) drawer.close(); renderRoute(); });
  renderRoute();
}
