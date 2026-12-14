import { calendarView } from './calendar-view.mjs?v=20261214-calendar';
import { createAboutFlow, mechanismExample } from './about-flow.mjs?v=20261214-about';
import { createMobileGateway } from './mobile-api.mjs?v=20261214-account';
import { mountPublicPages } from './public-pages.mjs?v=20261214-editorial-ui';

const labels = {
  ask: '问雷达', pulse: '资讯', daily: '洞察报告', calendar: '关键日历',
  favorites: '收藏', topics: '专题工作台', radar: '态势总览', about: '关于 BioRadar'
};
const askPath = '#/app/pulse/ask';
const radarBoards = [
  ['class-1', '1类新药'], ['class-2', '2类新药'], ['fda-cder', 'FDA CDER'], ['compound', '复方药物']
];
const columns = {
  '': '全部资讯', clinical: '临床试验', regulatory: '监管审评',
  industry: '产业动态', research: '科研进展', pharmacy: '药学', frontline: '一线'
};
const articleColumnLabels = columns;
const states = {
  partial_coverage: '覆盖不全', unresolved: '对象没认准', ambiguous: '多个候选'
};
const intros = {
  ask: '查数问图与深度研判。事实和待核线索分开展示，可逐条查证。',
  calendar: '查看监管期限、临床计划和专利节点，按日期核对原件。',
  topics: '查看已发布的专题简报，或定制监测对象。',
  favorites: '',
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
  const accountMenu = find('#account-menu');
  const navigation = find('.workbench-nav');
  const appShell = find('#page-app');
  const revealNavigation = find('#workbench-reveal');
  const mobileMenu = find('#workbench-menu');
  const mobileMenuButton = find('#workbench-menu-button');
  const moduleLabel = find('#current-module');
  const radarMenus = [...navigation.querySelectorAll('.workbench-radar-nav')].map(group => {
    const trigger = group.querySelector('button');
    const panel = group.querySelector('.workbench-radar-menu');
    const desktop = group.closest('.workbench-primary') !== null;
    const links = radarBoards.map(([board, label]) => {
      const link = node('a', '', label);
      link.href = '#/app/radar/' + board;
      link.dataset.radarBoard = board;
      return link;
    });
    panel.querySelector('.workbench-radar-links').append(...links);

    function setOpen(open) {
      panel.hidden = !open;
      trigger.setAttribute('aria-expanded', String(open));
    }
    if (desktop) {
      group.addEventListener('pointerenter', event => {
        if (event.pointerType === 'mouse') setOpen(true);
      });
      group.addEventListener('pointerleave', event => {
        if (event.pointerType === 'mouse' && !panel.contains(document.activeElement)) setOpen(false);
      });
    }
    trigger.addEventListener('click', event =>
      setOpen((desktop && event.pointerType === 'mouse') || panel.hidden));
    group.addEventListener('focusout', event => {
      if (!group.contains(event.relatedTarget)) setOpen(false);
    });
    group.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown' && event.target === trigger) {
        event.preventDefault();
        setOpen(true);
        links[0].focus();
      }
      if (event.key === 'Escape' && !panel.hidden) {
        event.preventDefault();
        event.stopPropagation();
        setOpen(false);
        trigger.focus({ preventScroll: true });
      }
    });
    panel.addEventListener('click', event => {
      if (event.target.closest('a')) setOpen(false);
    });
    return { panel, links, setOpen };
  });

  function markRadarBoard(board) {
    for (const { links } of radarMenus) {
      for (const link of links) {
        if (link.dataset.radarBoard === board) link.setAttribute('aria-current', 'page');
        else link.removeAttribute('aria-current');
      }
    }
  }
  let navigationScrollAnchor = window.scrollY;

  function setNavigationCollapsed(collapsed) {
    navigationScrollAnchor = Math.max(0, window.scrollY);
    if (navigation.hasAttribute('data-collapsed') === collapsed) return;
    navigation.toggleAttribute('data-collapsed', collapsed);
    navigation.inert = collapsed;
    revealNavigation.hidden = !collapsed;
    navigation.dispatchEvent(new Event('workbench-navigation-change'));
  }

  function onNavigationScroll() {
    if (appShell.hidden) return;
    const top = Math.max(0, window.scrollY);
    if (top === 0) {
      setNavigationCollapsed(false);
      return;
    }
    navigationScrollAnchor = Math.min(navigationScrollAnchor, top);
    if (navigation.inert || top - navigationScrollAnchor < 32 || top < navigation.offsetHeight) return;
    const menusOpen = [accountMenu, mobileMenu].some(menu => menu.classList.contains('workbench-menu--open') ||
      (typeof menu.showPopover === 'function' && menu.matches(':popover-open')));
    if (drawer.open || menusOpen || radarMenus.some(({ panel }) => !panel.hidden) ||
        navigation.querySelector(':focus-visible')) {
      navigationScrollAnchor = top;
      return;
    }
    setNavigationCollapsed(true);
  }

  function closeMenus() {
    for (const menu of radarMenus) menu.setOpen(false);
    for (const menu of [accountMenu, mobileMenu]) {
      if (typeof menu.hidePopover === 'function') menu.hidePopover();
      else menu.classList.remove('workbench-menu--open');
    }
  }

  function positionMenu(menu, trigger) {
    const bounds = trigger.getBoundingClientRect();
    menu.style.setProperty('--menu-top', (bounds.bottom + 8) + 'px');
    menu.style.setProperty('--menu-right', Math.max(8, innerWidth - bounds.right) + 'px');
  }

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
  let pulseHero, pulseHeroTask, pulseHeroAccount;
  const topicPageSize = 12;
  let topicView = 'all';
  let topicOffset = 0, topicReportCursors = [''];
  let bookmarks = read('bioradar.workbench.favorites', {});
  let watched = new Set(read('bioradar.calendar.watch', []));
  let feed = { mine: false, column: '', label: '' };
  let pulseFeedState;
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
    connection.querySelector('.workbench-avatar').textContent = Array.from(account)[0];
    connection.title = account + ' · ' + status;
    const exitLabel = demo && !gateway.connected ? '返回登录页' : '退出登录';
    find('#account-exit').textContent = exitLabel;
    find('#mobile-account-exit').textContent = exitLabel;
  }
  function clearWorkbenchSession() {
    gateway.disconnect(); topic = ''; personalTopic = ''; pulseScope = {};
    topicView = 'all'; topicOffset = 0; topicReportCursors = [''];
    feed = { mine: false, column: '', label: '' };
    pulseFeedState = undefined;
    if (drawer.open) drawer.close();
    updateAccount();
    location.hash = '#/login';
  }
  let signingOut = false;
  async function leaveWorkbench() {
    if (signingOut) return;
    signingOut = true;
    try {
      if (gateway.connected && gateway.capabilities.reader_tools) {
        await gateway.request('me/logout', { body: {}, signal: AbortSignal.timeout(8000) });
      }
      clearWorkbenchSession();
    } catch (error) {
      if (error.status === 401) {
        clearWorkbenchSession();
      } else {
        setDrawer('退出登录', message('未能在服务器注销本次会话。' +
          (error.name === 'TimeoutError' ? '请求超时。' : error.message), leaveWorkbench),
          action('仅退出此网页', clearWorkbenchSession));
      }
    } finally {
      signingOut = false;
    }
  }

  function openDevices() {
    return drawerLoad('登录设备', signal => gateway.request('me/devices', { signal }), envelope => {
      const devices = asList(envelope.data?.items);
      const clock = new Intl.DateTimeFormat('zh-CN', {
        dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Shanghai'
      });
      const date = value => value && Number.isFinite(Date.parse(value)) ? clock.format(new Date(value)) : '';
      if (!devices.length) return [message('没有可显示的登录设备。')];
      const task = drawerTask;
      return devices.map(item => {
        const details = [date(item.created_at) && '登录 ' + date(item.created_at),
          date(item.expires_at) && '到期 ' + date(item.expires_at)].filter(Boolean).join(' · ');
        const status = node('p', 'prov');
        status.setAttribute('role', 'status');
        const revoke = !item.current && item.id ? action('下线该设备', async () => {
          revoke.disabled = true;
          try {
            await gateway.request('me/devices/' + segment(item.id) + '/revoke', { body: {}, signal: task.signal });
            if (!task.signal.aborted) await openDevices();
          } catch (error) {
            if (!task.signal.aborted) {
              status.textContent = error.message;
              revoke.disabled = false;
            }
          }
        }) : null;
        return node('section', 'card evidence-section', node('h4', '', item.current ? '当前设备' : '其他设备'),
          text(details, 'prov'), revoke, status);
      });
    });
  }

  function showConnection() {
    if (demo && !gateway.connected) {
      setDrawer('当前账户', text('演示管理员 · 演示模式'),
        action('返回登录页', leaveWorkbench));
      return;
    }
    if (gateway.connected) {
      setDrawer('账号与连接', text('当前账号 ' + gateway.account),
        row(gateway.capabilities.reader_tools ? action('登录设备', openDevices) : null,
          action('退出登录', leaveWorkbench)));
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
      if (existing) delete bookmarks[existing];
      else bookmarks[key] = bookmarkRecord(item, id, kind, sample, accountId);
      save('bioradar.workbench.favorites', bookmarks);
      for (const control of target.querySelectorAll(`[data-bookmark-key="${CSS.escape(key)}"]`)) reflect(control);
      if (saved) refreshFavoritesAfterRemoval(element);
    });
    element.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5h8v11l-4-2.8-4 2.8z"/></svg>';
    element.dataset.bookmarkKey = key;
    if (saved) element.dataset.savedBookmark = '';
    function reflect(control) {
      const active = Boolean(activeKey());
      const label = active ? '取消收藏' : '收藏情报';
      control.setAttribute('aria-pressed', String(active));
      control.setAttribute('aria-label', label);
      if (control.hasAttribute('data-saved-bookmark')) control.title = label;
    }
    reflect(element);
    return element;
  }
  function feedCard(item, kind = 'article', saved = false, pulseCard = null) {
    const id = documentId(item);
    if (!saved) restoreBookmarkPreview(item, kind);
    const open = () => {
      if (kind === 'article' && id) openArticle(id, gateway.connected || saved ? null : item, saved, pulseCard?.variant || Boolean(pulseCard));
      else if (id && gateway.connected) openDocument(id, kind);
      else openSampleSignal(item);
    };
    const clue = item.card_kind === 'lead' || item.result_nature === 'clue';
    const title = button(item.title, 'feed__ttl workbench-story-link', open);
    if (pulseCard) {
      const { date, topicName, variant } = pulseCard;
      const column = pulseColumn(item);
      const headingTag = kind === 'report' ? 'h2' : 'h3';
      const dateLabel = date && node('time', '', date);
      if (dateLabel) dateLabel.dateTime = date;
      if (id) title.dataset.pulseDocument = id;
      const tags = [
        tag(topicName, 'tag--info'), tag(articleColumnLabels[column], 'tag--info'),
        tag(item.withdrawn && '已撤回', 'tag--warn'), tag(item.has_correction && '已更正', 'tag--info'),
        tag(item.backfill && '近 14 天'),
        tag(clue ? '线索 · 待核' : ['supported', 'passed'].includes(item.verify_status || item.biocheck_status) ? '已核验' : '', clue ? 'tag--warn' : '')
      ].filter(Boolean);
      const sources = [
        text(item.source || item.company_group), dateLabel,
        item.version_id ? button('查看原件', 'pulse-card__evidence',
          () => openProvenance(item.version_id, !gateway.connected)) : null
      ].filter(Boolean);
      return node('article', variant ? 'pulse-card pulse-card--' + variant : 'pulse-card',
        node(headingTag, '', title), bookmark(item, kind),
        text(item.lead || item.summary, 'pulse-card__summary'),
        tags.length || sources.length ? node('div', 'pulse-card__meta',
          tags.length ? node('div', 'pulse-card__labels', ...tags) : null,
          sources.length ? node('div', 'pulse-card__source', ...sources) : null) : null);
    }
    const info = node('div', 'feed__meta', tag(item.withdrawn && '已撤回', 'tag--warn'),
      tag(item.has_correction && '已更正', 'tag--info'), tag(item.is_demo && '联调样例'),
      tag(clue ? '◇ 线索 · 待核' : ['supported', 'passed'].includes(item.verify_status || item.biocheck_status) ? '✓ 已核验' : ''),
      tag(articleColumnLabels[item.column_code]), ...asList(item.tags ?? item.badges).map(value => tag(value)),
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

  function appendPulseFeed(list, groups, items) {
    for (const item of items) {
      const raw = item.disclosed_date_cst || item.published_at || '';
      const date = raw.match(/^\d{4}-\d{2}-\d{2}/)?.[0] ?? '日期未提供';
      if (!groups.has(date)) {
        const count = node('span');
        const entries = node('div', 'pulse-day__entries');
        groups.set(date, { count, entries });
        list.append(node('section', 'pulse-day',
          node('header', 'pulse-day__heading', node('h2', '', date), count), entries));
      }
      const { count, entries } = groups.get(date);
      entries.append(feedCard(item, 'article', false, {}));
      count.textContent = entries.childElementCount + ' 条';
    }
  }

  function pulseColumn(item) {
    return item.column_code || { reg: 'regulatory', rd: 'research', industry: 'industry', clinical: 'clinical' }[item.category];
  }

  function pulseAvailability(envelope) {
    return availability({
      ...envelope, coverage_statement: envelope.coverage_statement === '仅展示已生成的平台内容，未生成不等于没有事件'
        ? undefined : envelope.coverage_statement
    });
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

  async function pulse(signal, restore = false) {
    if (!gateway.connected && !fixtures) return [notConnected()];
    const mode = tabs([['all', '全部资讯'], ['topics', '我的专题']], pulseMode,
      value => { pulseMode = value; renderRoute(); }, 'pilltab pilltab--slide');
    if (pulseMode === 'topics') return [mode, ...await personalTopics(signal)];
    const { mine, column, label } = feed;
    const scope = { ...pulseScope };
    const sample = !gateway.connected && fixtures ? (await fixtures).pulse : null;
    const sampleOutsideScope = sample && Object.keys(scope).length > 0;
    const feedKey = JSON.stringify([gateway.accountId, mine, column, label, scope]);
    function requestPage({ cursor, page }) {
      const params = mine ? { limit: 20, cursor } : {
        ...scope, limit: 20, column, label, cursor, ...(page > 1 ? { page } : {})
      };
      return gateway.request(mine ? 'articles/mine' : 'feed', { params, signal });
    }
    const nextPage = data => data.next_cursor ? { cursor: data.next_cursor } :
      !mine && data.next_page ? { page: data.next_page } : null;
    let state = restore && pulseFeedState?.key === feedKey ? pulseFeedState : null;
    if (!state) {
      const envelope = sample ? { status: 'normal', data: {
        items: (sampleOutsideScope ? [] : sample.important_signals).filter(item =>
          !column || pulseColumn(item) === column).sort((a, b) =>
          String(b.disclosed_date_cst ?? '').localeCompare(String(a.disclosed_date_cst ?? '')))
      } } : await requestPage({ page: 1 });
      signal.throwIfAborted();
      const firstItems = asList(envelope.data?.items);
      state = pulseFeedState = { key: feedKey, envelope, firstItems, items: [...firstItems],
        ids: new Set(firstItems.map(documentId).filter(Boolean).map(String)), next: nextPage(envelope.data ?? {}),
        requested: new Set() };
    }
    const { envelope, items, firstItems } = state;
    const tools = gateway.connected ? node('details', 'pulse-more pulse-operations',
      node('summary', '', '更多操作'), row(
      action(mine ? '平台资讯' : '我的资讯', () => {
        feed.mine = !mine; renderRoute();
      }),
      gateway.capabilities.async_jobs ? action('任务记录', openJobs) : null,
      action('通知' + (envelope.data?.unread_notices ? ' · ' + envelope.data.unread_notices : ''), () => openNotifications()),
      action('在跟的研判', () => openJudgments()),
      action('数据说明', openGatewayMeta))) : null;
    const list = node('div', 'pulse-list');
    const loader = node('div', 'pulse-loader');
    const loadStatus = node('p', 'prov');
    loadStatus.setAttribute('role', 'status');
    loader.append(loadStatus);
    loader.hidden = !state.next;
    const count = node('p', 'pulse-filter-count');
    count.setAttribute('role', 'status');
    const timeline = node('section', 'pulse-timeline',
      node('header', 'pulse-timeline__head', node('h2', 'pulse-section-title', '近期资讯'), count),
      list, loader);
    const highlights = node('section', 'pulse-highlights');
    const search = node('input', 'workbench-input pulse-search');
    search.type = 'search'; search.placeholder = '搜索标题或主体'; search.value = pulseQuery;
    search.setAttribute('aria-label', '搜索已加载资讯');
    const homeColumns = asList(gateway.capabilities.home_columns);
    const advertised = homeColumns.length ? homeColumns
      .filter(item => Object.hasOwn(columns, item.column_code) && item.column_code)
      .map(item => [item.column_code, columns[item.column_code]]) : Object.entries(columns).slice(1);
    const domains = !mine ? tabs([['', '全部领域'], ...advertised], column, value => {
      feed.column = value; feed.label = ''; pulseTrack = ''; renderRoute();
    }, 'pulse-chips pulse-domains') : null;
    domains?.setAttribute('role', 'group');
    domains?.setAttribute('aria-label', '资讯领域');
    const labelsForDomain = Array.isArray(envelope.data?.available_labels) ? envelope.data.available_labels :
      asList(homeColumns.find(item => item.column_code === column)?.labels);
    const trackBar = node('div', 'pulse-track-filter');
    const tracks = new Set();
    function updateTracks(added) {
      const previous = tracks.size;
      for (const { track } of added) if (track && track !== '—') tracks.add(track);
      if (tracks.size === previous) return;
      const options = [['', '全部赛道'], ...Array.from(tracks, value => [value, value])];
      trackBar.replaceChildren(node('div', 'chiprow', node('span', 'cl', '赛道'),
        tabs(options, pulseTrack,
          value => {
            pulseTrack = value;
            trackBar.querySelectorAll('button').forEach((control, index) =>
              control.setAttribute('aria-pressed', String(options[index][0] === value)));
            updateList();
          }, 'pulse-chips')));
    }
    const selected = node('div', 'pulse-active');
    const natureButtons = tabs(pulseNatures, pulseNature, value => {
      pulseNature = value;
      pulseNatures.forEach(([key], index) => natureButtons.children[index].setAttribute('aria-pressed', String(key === value)));
      updateList();
    }, 'pulse-chips');
    const briefing = node('a', 'btn', '查看洞察报告 →');
    briefing.href = '#/app/daily';
    const alerts = action('监管预警 →', () => {
      feed.mine = false; feed.column = 'regulatory'; feed.label = '';
      pulseNature = ''; pulseTrack = ''; pulseQuery = ''; renderRoute();
    });
    const moreFilters = node('details', 'pulse-more pulse-filter__more',
      node('summary', '', '更多筛选'),
      node('div', 'pulse-more__filters',
        !mine ? row(action('视域 · ' + (scopeLabel(scope) || (sample ? '江苏动态' : '全部')), openPulseScope)) : null,
        !mine && labelsForDomain.length ? tabs([['', '全部标签'], ...labelsForDomain.map(label => [label, label])],
          label, value => { feed.label = value; pulseTrack = ''; renderRoute(); }, 'pulse-chips') : null,
        natureButtons, trackBar, node('div', 'pulse-filter__links', briefing, alerts)));
    moreFilters.open = pulseFiltersOpen;
    moreFilters.addEventListener('toggle', () => { pulseFiltersOpen = moreFilters.open; });
    function clearFilters() {
      pulseQuery = ''; pulseNature = ''; pulseTrack = ''; pulseScope = {};
      feed.column = ''; feed.label = ''; renderRoute();
    }

    const groups = new Map();
    let shownCount = 0;
    let noResults;
    function filterItems(batch, query) {
      return batch.filter(item => {
        const nature = item.result_nature || (item.card_kind === 'lead' ? 'clue' : '');
        return (!pulseNature || nature === pulseNature) &&
          (!tracks.has(pulseTrack) || item.track === pulseTrack) &&
          (!query || [item.title, item.company_group, item.lead, item.summary].some(value =>
            String(value ?? '').toLowerCase().includes(query)));
      });
    }
    function updateList(added = null) {
      const query = pulseQuery.trim().toLowerCase();
      if (!added) {
        list.replaceChildren();
        groups.clear();
        shownCount = 0;
      }
      const shown = filterItems(added ?? items, query);
      if (shown.length) {
        noResults?.remove();
        appendPulseFeed(list, groups, shown);
        shownCount += shown.length;
      } else if (!shownCount && !noResults?.isConnected) {
        noResults = message(items.length || state.next ? '已加载的资讯中暂无匹配结果。' :
          envelope.message && envelope.message !== 'ok' ? envelope.message : '暂无已发布或生成的资讯。');
        list.append(noResults);
      }
      count.textContent = '已显示 ' + shownCount + ' 条';
      const applied = [
        mine ? '我的资讯' : null, !mine && column ? columns[column] : null, !mine ? scopeLabel(scope) : null,
        !mine ? label : null, pulseNatures.find(([value]) => value && value === pulseNature)?.[1],
        tracks.has(pulseTrack) ? pulseTrack : null, query ? '搜索：' + pulseQuery.trim() : null
      ].filter(Boolean);
      const hasFilters = applied.some(value => value !== '我的资讯');
      const clear = selected.querySelector('button');
      selected.replaceChildren(...applied.map(value => tag(value, 'tag--info')));
      if (hasFilters) selected.append(clear || button('清除筛选', 'pulse-clear', clearFilters));
      if (added) return;
      const featured = mine || hasFilters ? [] : sample ? firstItems
        .filter(item => Number.isInteger(item.rank) && item.rank > 0)
        .sort((a, b) => a.rank - b.rank).slice(0, 4) :
        ['regulatory', 'clinical'].map(key =>
          firstItems.find(item => pulseColumn(item) === key && !item.withdrawn)).filter(Boolean);
      highlights.hidden = featured.length === 0;
      highlights.replaceChildren();
      if (featured.length) {
        const item = featured[0];
        const id = documentId(item);
        const lead = feedCard(item, 'article', false, {
          date: (item.disclosed_date_cst || item.published_at)?.slice(0, 10), variant: 'lead'
        });
        const img = node('img', 'pulse-lead-image');
        img.src = './report-lab-blue.webp'; img.alt = '生物医药研发示意图';
        const caption = node('figcaption', 'prov', '研发示意图 · NIH NCATS / Daniel Soñé');
        lead.prepend(node('figure', 'pulse-lead-figure', img, caption));
        const excerpt = node('div', 'pulse-lead-excerpt');
        lead.append(excerpt);
        const handle = item.cover_media?.handle || item.cover_media_sha256;
        if (!sample && handle && /^[\w-]{1,128}$/.test(handle)) {
          gateway.request('media/' + segment(handle), { signal, binary: true }).then(blob => {
            if (signal.aborted || !lead.isConnected || !blob.type.startsWith('image/')) return;
            const url = URL.createObjectURL(blob);
            img.addEventListener('load', () => {
              img.alt = item.cover_media?.caption || '资讯配图';
              caption.textContent = img.alt;
              URL.revokeObjectURL(url);
            }, { once: true });
            img.addEventListener('error', () => {
              URL.revokeObjectURL(url);
              img.src = './report-lab-blue.webp';
            }, { once: true });
            img.src = url;
          }).catch(() => {});
        }
        if (sample && item.version_id) {
          fixtures.then(data => {
            if (signal.aborted) return;
            const quote = data.provenance?.[item.version_id]?.quoted_excerpt;
            if (quote) excerpt.replaceChildren(node('p', '', quote));
          }).catch(() => {});
        } else if (id) {
          gateway.request('articles/' + segment(id), { signal }).then(({ data }) => {
            if (signal.aborted) return;
            const paragraphs = asList(data?.blocks).filter(block => block.type === 'paragraph' && block.text);
            const summary = item.lead || item.summary;
            excerpt.replaceChildren(...paragraphs.filter(block => block.text !== summary).slice(0, 2)
              .map(block => node('p', '', block.text)));
          }).catch(() => {});
        }
        highlights.append(node('h2', 'pulse-section-title', '重点资讯'), lead);
      }
    }

    let loading = false;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) void loadMore();
    }, { rootMargin: '0px 0px 250px' });
    signal.addEventListener('abort', () => observer.disconnect(), { once: true });
    function readyForMore() {
      if (signal.aborted) return;
      if (!state.next) {
        loadStatus.textContent = items.length ? '已加载全部资讯' : '';
        return;
      }
      loadStatus.textContent = '继续下滑加载更多资讯';
      observer.observe(loader);
    }
    async function loadMore() {
      if (loading || !state.next || signal.aborted) return;
      const next = state.next;
      loading = true;
      observer.disconnect();
      loader.replaceChildren(loadStatus);
      loadStatus.textContent = '正在加载更多资讯…';
      try {
        const response = await requestPage(next);
        signal.throwIfAborted();
        state.requested.add(JSON.stringify(next));
        const following = nextPage(response.data ?? {});
        state.next = following && !state.requested.has(JSON.stringify(following)) ? following : null;
        const added = asList(response.data?.items).filter(item => {
          const id = documentId(item);
          if (!id) return true;
          if (state.ids.has(String(id))) return false;
          state.ids.add(String(id));
          return true;
        });
        items.push(...added);
        const previousTrack = tracks.has(pulseTrack);
        updateTracks(added);
        updateList(previousTrack === tracks.has(pulseTrack) ? added : null);
        readyForMore();
      } catch (error) {
        if (signal.aborted) return;
        loadStatus.textContent = error.message || '暂时无法加载更多资讯。';
        loader.append(action(error.status === 400 && next.cursor ? '重新加载资讯' : '重试',
          error.status === 400 && next.cursor ? renderRoute : loadMore));
      } finally {
        loading = false;
      }
    }
    search.addEventListener('input', () => { pulseQuery = search.value; updateList(); });
    updateTracks(items);
    updateList();
    if (state.next) readyForMore();
    return [node('div', 'pulse-toolbar', mode, node('div', 'pulse-toolbar__actions',
      gateway.connected && gateway.capabilities.generated_content ? primary('定制资讯', composeBrief) : null, tools,
      sample ? text('移动端离线样例', 'prov') : null)),
      node('section', 'pulse-filter', domains, search, moreFilters, selected),
      sampleOutsideScope ? message('离线样例仅覆盖江苏重点监测范围。可清除筛选回到样例范围。') : null,
      pulseAvailability(envelope), node('div', 'pulse-editorial', highlights, timeline)];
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
        pulseScope = scope; pulseTrack = ''; drawer.close(); renderRoute();
      };
      if (form.childElementCount) form.append(row(apply, action('清除筛选', () => useScope({}))));
      form.addEventListener('submit', event => {
        event.preventDefault();
        useScope(Object.fromEntries([...new FormData(form)].filter(([, value]) => value)));
      });
      return [availability(envelope), form.childElementCount ? form : message('网关暂未返回可选视域。')];
    });
  }

  function selectTopic(id) {
    topic = id;
    topicReportCursors = [''];
    renderRoute();
  }

  function topicFollowControl(entry) {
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
        target.querySelector(`[data-follow-topic="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
      } catch (error) {
        control.disabled = false;
        if (control.isConnected) setDrawer('专题关注', message(error.message));
      }
    });
    control.dataset.followTopic = id;
    control.setAttribute('aria-pressed', String(Boolean(followed)));
    return control;
  }

  function topicReportList(reports) {
    return node('section', 'sec topics-section', node('div', 'sec__t', node('h2', '', '专题简报')),
      reports.length ? node('div', 'topic-brief-grid', ...reports.map(item =>
        feedCard(item, item.kind === 'brief' || item.doc_type === 'article' ? 'article' : 'report'))) :
        message('暂无专题简报。'));
  }

  function topicEditorial(entries, official = []) {
    const name = entry => entry.label || entry.title || entry.name;
    const date = entry => (entry.latest_report?.published_at || entry.latest_report?.disclosed_date_cst || '').slice(0, 10);
    const ordered = entries.slice().sort((a, b) => date(b).localeCompare(date(a)));
    const published = ordered.filter(entry => entry.latest_report);
    const lead = published[0];
    const short = (entry, label = name(entry)) => node('li', '',
      button(label, 'workbench-story-link', () => selectTopic(entry.topic_id)),
      text(date(entry), 'prov'));
    const groups = new Map();
    for (const entry of ordered) {
      const column = pulseColumn(entry.latest_report || {}) || entry.column_code || entry.scope?.column;
      const group = entry.source === 'user' ? '个人定制' : articleColumnLabels[column] || '跨领域专题';
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push(entry);
    }
    return [
      lead && topicView === 'all' ? node('div', 'topic-editorial',
        node('section', 'topic-editorial-lead', node('h2', '', '本期推荐专题'),
          button(name(lead), 'topic-card-title workbench-story-link', () => selectTopic(lead.topic_id)),
          text(lead.latest_report.title), text(lead.latest_report.lead || lead.latest_report.summary),
          text(date(lead), 'prov'),
          node('div', 'topic-lead-actions', action('查看简报与证据', () =>
            gateway.connected ? openDocument(documentId(lead.latest_report), 'report') : openSampleSignal(lead.latest_report)))),
        node('section', '', node('h2', '', '最近更新'),
          node('ul', 'topic-editorial-list', ...published.slice(0, 5).map(entry => short(entry, entry.latest_report.title))))) : null,
      official.length ? node('section', 'topic-editorial-group',
        node('h2', '', '官方专题'), node('ul', 'topic-editorial-list', ...official.map(entry => short(entry)))) : null,
      ...[...groups].map(([group, items]) => node('section', 'topic-editorial-group',
        node('h2', '', group),
        node('ul', 'topic-editorial-list', ...items.map((entry, index) => node('li', '',
          button(name(entry), 'topic-card-title workbench-story-link', () => selectTopic(entry.topic_id)),
          text(entry.latest_report?.title || '暂无简报', 'prov'), text(date(entry), 'prov'),
          index === 0 && entry.latest_report ? text(entry.latest_report.lead || entry.latest_report.summary, 'topic-group-summary') : null,
          index === 0 && documentId(entry.latest_report || {}) ? button('查看简报与证据', 'workbench-story-link',
            () => gateway.connected ? openDocument(documentId(entry.latest_report), 'report') : openSampleSignal(entry.latest_report)) : null,
          !gateway.connected ? topicFollowControl(entry) : null))))),
      !entries.length && !official.length ? message(topicView === 'mine' ? '暂无个人专题。' : '暂无可阅读的专题。') : null
    ];
  }

  async function liveTopicContents(signal) {
    const topicId = topic;
    if (topicId) {
      let envelope;
      try {
        envelope = await gateway.request('topics/' + segment(topicId), {
          params: { limit: topicPageSize, cursor: topicReportCursors.at(-1) }, signal
        });
      } catch (error) {
        if (error.status !== 404) throw error;
        return [row(action('← 返回全部专题', () => selectTopic(''))), message('该专题暂不可查看。')];
      }
      const data = envelope.data ?? {};
      const page = data.reports ?? {};
      return [row(action('← 返回全部专题', () => selectTopic(''))),
        node('section', 'sec topics-section',
          node('div', 'sec__t', node('h2', '', data.label || data.title || '专题')),
          row(data.follow_supported !== false ? topicFollowControl({ ...data, topic_id: topicId }) : null,
            gateway.capabilities.generated_content && data.follow_supported === undefined ?
              primary('运行专题', () => submitJob('topics/' + segment(topicId) + '/runs', {})) : null)),
        availability(envelope), topicReportList(asList(page.items)),
        topicReportCursors.length > 1 || page.next_cursor ? row(
          topicReportCursors.length > 1 ? action('上一页', () => { topicReportCursors.pop(); renderRoute(); }) : null,
          page.next_cursor ? action('下一页', () => { topicReportCursors.push(page.next_cursor); renderRoute(); }) : null) : null];
    }

    const offset = topicOffset;
    const envelope = await gateway.request('topics', {
      params: { directory: true, view: topicView, limit: topicPageSize, offset }, signal
    });
    const data = envelope.data ?? {};
    // The backend filters public topics by readable, published reports, and includes personal topics even if empty.
    const entries = asList(data.live_topics);
    if (!entries.length && offset > 0 && !signal.aborted) {
      topicOffset = Math.max(0, offset - topicPageSize);
      return liveTopicContents(signal);
    }
    const pageIds = new Set(entries.map(entry => entry.topic_id));
    const official = offset === 0 && topicView === 'all' ? [data.judgment_banner, ...asList(data.official_topics)]
      .filter(entry => entry?.topic_id && !pageIds.has(entry.topic_id)) : [];
    function pageTo(next) { topicOffset = next; renderRoute(); }
    return [availability(envelope), ...topicEditorial(entries, official),
      offset > 0 || data.next_offset != null ? row(
        offset > 0 ? action('上一页', () => pageTo(Math.max(0, offset - topicPageSize))) : null,
        data.next_offset != null ? action('下一页', () => pageTo(data.next_offset)) : null) : null];

  }

  async function topics(signal) {
    const compose = node('section', 'mcpcta',
      node('div', '', node('h4', '', '自然语言定制专题'), text('填写药物、靶点、企业或研究问题，保存为专题。')),
      primary('定制专题 →', () => gateway.connected && gateway.capabilities.generated_content
        ? composeTopic() : setDrawer('定制专题', message('请连接已开启生成能力的移动网关。', showConnection))));
    const switcher = !topic ? tabs([['all', '全部专题'], ['mine', '我的专题']], topicView, value => {
      topicView = value; topicOffset = 0; selectTopic('');
    }, 'pilltab pilltab--slide') : null;
    if (gateway.connected) return [compose, switcher,
      gateway.capabilities.async_jobs ? row(action('任务记录', openJobs)) : null,
      ...await liveTopicContents(signal)];
    if (!fixtures) return [compose, notConnected()];

    const data = (await fixtures).topics;
    const reports = asList(data.reports);
    const entries = asList(data.live_topics).map(entry => ({
      ...entry, latest_report: reports.find(report => report.topic_id === entry.topic_id)
    }));
    if (topic) {
      const entry = entries.find(item => item.topic_id === topic);
      return [compose, offlineNote(), row(action('← 返回专题目录', () => selectTopic(''))),
        entry ? node('h2', '', entry.label || entry.title) : null,
        entry ? row(topicFollowControl(entry)) : null,
        topicReportList(reports.filter(report => report.topic_id === topic))];
    }
    return [compose, switcher, offlineNote(), ...topicEditorial(topicView === 'mine'
      ? entries.filter(entry => demoTopics.has(entry.topic_id)) : entries)];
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

  function openProvenance(id, sample = false) {
    return drawerLoad('原件溯源', async signal => gateway.connected && !sample
      ? gateway.request('provenance/' + segment(id), { signal })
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
    if (fromPulse) history.replaceState({
      ...history.state, pulseReturn: { id: String(id), highlight: typeof fromPulse === 'string', top: window.scrollY }
    }, '');
    location.hash = '#/app/pulse/' + segment(id);
    history.replaceState({ ...history.state, fromFavorites, fromPulse }, '');
  }

  function openDocument(id, kind) {
    if (kind !== 'report') return openArticle(id);
    return drawerLoad('专题简报',
      signal => gateway.request('reports/' + segment(id), { signal }),
      envelope => documentContents(envelope, id, true));
  }

  async function renderRelatedArticles(output, article, id, sampleItems, signal) {
    const limit = 5;
    const column = pulseColumn(article);
    const topicId = article.topic_id || asList(article.topic_ids).find(Boolean);
    const selected = new Map();
    function addMatches(items, reason) {
      const sorted = [...asList(items)].sort((a, b) =>
        String(b.published_at || b.disclosed_date_cst || '').localeCompare(a.published_at || a.disclosed_date_cst || ''));
      for (const item of sorted) {
        if (selected.size >= limit) break;
        const itemId = documentId(item);
        if (itemId && String(itemId) !== id && !selected.has(String(itemId)) && !item.withdrawn &&
            item.doc_type !== 'report' && !['topic_report', 'report', 'special'].includes(item.kind)) {
          selected.set(String(itemId), { item, reason });
        }
      }
    }
    try {
      if (sampleItems) {
        if (column) addMatches(sampleItems.filter(item => pulseColumn(item) === column), '同领域');
      } else {
        const since = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' })
          .format(Date.now() - 30 * 86400000);
        const requests = [];
        if (topicId) requests.push(['同专题', { topic_id: topicId }]);
        if (column) requests.push(['同领域', { column }]);
        const results = await Promise.allSettled(requests.map(async ([reason, filter]) => ({
          reason, items: (await gateway.request('feed', {
            params: { ...filter, limit: 12, since, kind: 'news' }, signal
          })).data?.items
        })));
        signal.throwIfAborted();
        for (const result of results) {
          if (result.status === 'fulfilled') addMatches(result.value.items, result.value.reason);
        }
        if (!selected.size && results.some(result => result.status === 'rejected' &&
            ![404, 422].includes(result.reason?.status))) {
          output.replaceChildren(message('相关资讯暂时无法加载。',
            () => renderRelatedArticles(output, article, id, sampleItems, signal)));
          return;
        }
      }
      if (signal.aborted) return;
      if (!selected.size) {
        output.replaceChildren(text('暂无同专题或同领域的近期资讯。', 'prov'));
        return;
      }
      output.replaceChildren(node('ul', 'article-related__list', ...[...selected].map(([itemId, { item, reason }]) => {
        const link = node('a', '', item.title);
        link.href = '#/app/pulse/' + segment(itemId);
        const date = (item.published_at || item.disclosed_date_cst)?.slice(0, 10);
        return node('li', '', node('span', 'article-related__meta', [reason, date].filter(Boolean).join(' · ')), link);
      })));
    } catch (error) {
      if (!signal.aborted) output.replaceChildren(message(error.message));
    }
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
    if (fragment && (block.block_id || block.id)) fragment.id = 'block-' + (block.block_id || block.id);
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
  const evidenceSections = report ? [] : asList(documentData.evidence_sections);
  const evidenceSources = sourceRows.length || evidenceSections.length ? node('details', 'evidence-source-list',
    node('summary', '', evidenceSections.length ? '查看证据' : '证据与原件（' + sourceRows.length + '）'),
    ...evidenceSections.map(group => node('section', 'evidence-section',
      node('h4', '', group.title), ...asList(group.lines).map(line => text(line)))),
    ...sourceRows) : null;
  if (evidenceSources) evidenceSources.open = !evidenceSections.length;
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

  const calendarState = { day: '', type: '', gridOpen: false };
  async function calendar(signal) {
    const fixture = fixtures ? (await fixtures).calendar : null;
    return calendarView({ state: calendarState, fixture, gateway, watched,
      storeWatch: () => save('bioradar.calendar.watch', [...watched]), signal,
      node, action, button, tag, text, tabs, message, availability, offlineNote, notConnected, openProvenance,
      reload: async control => {
        await renderRoute();
        if (current !== 'calendar') return;
        const nav = target.querySelector('[data-calendar-nav="' + control + '"]:not(:disabled)');
        (nav || target.querySelector('.calendar-month-title'))?.focus({ preventScroll: true });
      }
    });
  }
  async function radar(signal) {
    const slug = location.hash.split('/')[3];
    const initialView = Math.max(0, radarBoards.findIndex(([id]) => id === slug));
    const { createSituation } = await import('./situation/view.mjs?v=20261214-editorial-ui');
    return [await createSituation(signal, {
      gateway: demo ? null : gateway, refresh: renderRoute, initialView,
      onViewChange(view) {
        if (signal.aborted) return;
        const board = radarBoards[view][0];
        const hash = '#/app/radar/' + board;
        history.replaceState(history.state, '', hash);
        renderedHash = hash;
        markRadarBoard(board);
      }
    })];
  }

  function clearPulseHero() {
    pulseHeroTask?.abort();
    pulseHero = pulseHeroTask = pulseHeroAccount = undefined;
  }

  function pulseAskHero() {
    if (pulseHero && pulseHeroAccount === gateway.accountId) return pulseHero;
    clearPulseHero();
    pulseHeroAccount = gateway.accountId;
    const { signal } = pulseHeroTask = new AbortController();
    const arrow = node('span', '', '→');
    arrow.setAttribute('aria-hidden', 'true');
    const viewRadar = node('a', 'ask-heading-link',
      node('span', 'ask-heading-link-label', '查看全球生物医药态势数据'), arrow);
    viewRadar.href = '#/app/radar';
    const enterArrow = node('span', '', '→');
    enterArrow.setAttribute('aria-hidden', 'true');
    const enterAsk = node('a', 'ask-heading-entry', '问雷达', enterArrow);
    enterAsk.href = askPath;
    const canvas = node('canvas', 'ask-heading-globe');
    canvas.setAttribute('aria-hidden', 'true');
    import('./situation/view.mjs?v=20261214-type')
      .then(({ mountGlobePreview }) => {
        if (!signal.aborted) return mountGlobePreview(canvas, signal, { gateway: demo ? null : gateway });
      })
      .catch(() => { if (!signal.aborted) canvas.hidden = true; });
    pulseHero = node('section', 'view__head ask-heading',
      node('div', 'ask-heading-copy', node('h2', '', enterAsk),
        node('p', 'ask-heading-slogan', '查询药物、试验与监管记录')),
      node('div', 'ask-heading-visual', canvas, viewRadar));
    return pulseHero;
  }

  function ask(signal) {
    let mode = 'query';
    const input = node('input', 'workbench-input'); input.type = 'search'; input.placeholder = '输入问题，查看可核对的事实和线索';
    const answer = node('div');
    const send = node('button', 'ask-send');
    send.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6"/></svg>';
    send.type = 'submit'; send.setAttribute('aria-label', '发送问题');
    const form = node('form', 'askbar', input, send);
    const controls = node('div', 'ask-switch');
    const helpLabel = node('span', 'ask-wave-label');
    const help = node('p', 'ask-mode-help', helpLabel);
    const examples = node('div', 'asksamples');
    const layer = node('div', 'ask-wave-layer');
    layer.setAttribute('aria-hidden', 'true');
    const clear = action('清空问答', () => { input.value = ''; answer.replaceChildren(); });
    const composer = node('section', 'ask-composer', controls, help, form, examples, row(clear), layer);
    const motionPreference = matchMedia('(prefers-reduced-motion: reduce)');
    const activeWaves = new Set();
    function clearWaves() {
      for (const animation of activeWaves) animation.cancel();
      activeWaves.clear();
      layer.replaceChildren();
    }
    signal.addEventListener('abort', clearWaves, { once: true });
    function markWaveLabel(control) {
      control.replaceChildren(node('span', 'ask-wave-label', control.textContent));
      return control;
    }
    markWaveLabel(clear);
    function update() {
      const switcher = tabs([['query', '查数问图'], ['deep', '深度研判']], mode, value => {
        mode = value; answer.replaceChildren(); update(); updateExamples();
      }, 'pilltab pilltab--slide');
      for (const control of switcher.children) markWaveLabel(control);
      controls.replaceChildren(switcher);
    }
    function updateExamples() {
      helpLabel.textContent = mode === 'query' ? '查询对象、事件和指标，查看可追溯的出处。' :
        '按支持证据、反面解释和缺口组织材料，供研究员研判。';
      const questions = mode === 'query' ? ['江苏 ADC 赛道位次如何？', '查询尼莫地平片持有人'] :
        ['评估 GLP-1 与 MASH 的机制证据'];
      examples.replaceChildren(...questions.map(question => markWaveLabel(button(question, 'asksample', () => {
        input.value = question; form.requestSubmit();
      }))));
    }
    function sendWave() {
      if (motionPreference.matches || typeof send.animate !== 'function') return;
      clearWaves();
      const surface = layer.getBoundingClientRect();
      const buttonBounds = send.getBoundingClientRect();
      const x = buttonBounds.left + buttonBounds.width / 2;
      const y = buttonBounds.top + buttonBounds.height / 2;
      const radius = Math.hypot(Math.max(x - surface.left, surface.right - x),
        Math.max(y - surface.top, surface.bottom - y));
      const duration = 880;
      const labels = Array.from(composer.querySelectorAll('.ask-wave-label'),
        label => [label, label.getBoundingClientRect()]);
      const animate = (element, frames, options, remove = false) => {
        const animation = element.animate(frames, options);
        activeWaves.add(animation);
        const finish = () => {
          activeWaves.delete(animation);
          if (remove) element.remove();
        };
        animation.onfinish = animation.oncancel = finish;
      };
      for (const delay of [0, 145]) {
        const ring = node('span', 'ask-wave-ring');
        ring.style.width = 2 * radius + 'px';
        ring.style.left = x - surface.left - radius + 'px';
        ring.style.top = y - surface.top - radius + 'px';
        layer.append(ring);
        animate(ring, [
          { transform: 'scale(.025)', opacity: 0 },
          { opacity: delay ? .55 : 1, offset: .12 },
          { opacity: delay ? .3 : .58, offset: .55 },
          { transform: 'scale(1)', opacity: 0 }
        ], { duration, delay, fill: 'backwards' }, true);
      }
      for (const [label, bounds] of labels) {
        const dx = bounds.left + bounds.width / 2 - x;
        const dy = bounds.top + bounds.height / 2 - y;
        const delay = Math.hypot(dx, dy) / radius * duration;
        animate(label, [
          { transform: 'none', filter: 'none' },
          { transform: `translate(${Math.sign(dx) * 2}px, ${Math.sign(dy) * 3}px) skewX(-7deg) scaleY(1.13)`,
            filter: 'url(#ask-glyph-wave)', offset: .23 },
          { transform: 'translateY(-1px) skewX(4deg) scaleY(.94)', filter: 'url(#ask-glyph-wave)', offset: .56 },
          { transform: 'none', filter: 'none' }
        ], { duration: 330, delay, easing: 'ease-out' });
      }
    }
    update();
    updateExamples();
    if (!fixtures) { input.disabled = send.disabled = true; return [controls, help, form, unavailable()]; }
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const query = input.value.trim();
      if (!query || send.disabled) return;
      sendWave();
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
    return [offlineNote(), composer, answer,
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
    return [createAboutFlow({ node, button, signal, drawer, onReport: openCase })];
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
    if (location.hash === '#/app/ask') history.replaceState(history.state, '', askPath);
    const hash = location.hash;
    if (!showPage(hash)) {
      clearPulseHero();
      return;
    }
    updateAccount();
    const isAsk = hash === askPath;
    const articleRoute = !isAsk && hash.match(/^#\/app\/pulse\/([^/?#]+)$/);
    const radarRoute = hash.match(/^#\/app\/radar\/([^/?#]+)$/);
    const returnedFromAsk = hash === '#/app/pulse' && renderedHash === askPath;
    const pulseReturn = hash === '#/app/pulse' && renderedHash !== hash && !returnedFromAsk
      ? history.state?.pulseReturn : null;
    renderedHash = hash;
    const requested = isAsk ? 'ask' : articleRoute ? 'pulse' : radarRoute ? 'radar' : hash.match(/^#\/app\/([a-z]+)$/)?.[1];
    current = Object.hasOwn(labels, requested) ? requested : 'daily';
    if (hash !== '#/app/pulse') clearPulseHero();
    const task = routeTask = new AbortController();
    find('#view').dataset.page = articleRoute ? 'article' : current;
    find('#daily-view').hidden = current !== 'daily';
    target.hidden = current === 'daily';
    find('#archive').hidden = current !== 'daily';
    document.title = labels[current] + ' · BioRadar';
    const routeLinks = navigation.querySelectorAll('[data-view]');
    moduleLabel.textContent = [...routeLinks].find(link => link.dataset.view === current)?.textContent || labels[current];
    for (const link of routeLinks) {
      if (link.dataset.view === (isAsk ? 'pulse' : current)) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    if (current === 'radar') {
      markRadarBoard(radarBoards.find(([board]) => board === radarRoute?.[1])?.[0] ?? radarBoards[0][0]);
    } else markRadarBoard('');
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
      const relatedBody = node('div', 'article-related__body');
      const related = node('aside', 'card article-related', node('h2', '', '相关资讯'), relatedBody);
      related.hidden = true;
      target.replaceChildren(back, node('div', 'article-layout', body, related));
      window.scrollTo({ top: 0, behavior: 'instant' });
      try {
        const id = decodeURIComponent(articleRoute[1]);
        let content, article, sampleItems;
        if (gateway.connected) {
          const envelope = await gateway.request('articles/' + segment(id), { signal: task.signal });
          task.signal.throwIfAborted();
          article = envelope.data;
          content = documentContents(envelope, id);
        } else {
          const fixture = await fixtures;
          sampleItems = asList(fixture?.pulse?.important_signals);
          article = articleSamples.get(id) ?? sampleItems.find(item => String(documentId(item)) === id);
          content = article ? sampleSignalContents(article, 'h1') : [message('找不到这条资讯。')];
        }
        if (!task.signal.aborted) {
          body.replaceChildren(...content.filter(Boolean));
          const title = body.querySelector('h1');
          if (title) {
            title.tabIndex = -1;
            if (article) {
              const heading = node('header', 'article-reading-title');
              title.replaceWith(heading);
              heading.append(title, bookmark({ ...article, id }, 'article'));
            }
            title.focus({ preventScroll: true });
          }
          if (article) {
            related.hidden = false;
            relatedBody.replaceChildren(node('p', 'prov', '正在查找相关资讯…'));
            void renderRelatedArticles(relatedBody, article, id, sampleItems, task.signal);
          }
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
    const title = current === 'about' || current === 'radar' ? [] : [heading(labels[current], intros[current])];
    if (hash === '#/app/pulse') {
      title[0].classList.add('pulse-title');
      title.push(pulseAskHero());
    }
    if (isAsk) {
      const back = node('a', 'btn article-back', '返回资讯');
      back.href = '#/app/pulse';
      title.unshift(back);
    }
    target.replaceChildren(...title, message('正在加载…'));
    if (current === 'radar' || isAsk || returnedFromAsk) window.scrollTo({ top: 0, behavior: 'instant' });
    try {
      const contents = await views[current](task.signal, Boolean(pulseReturn));
      if (!task.signal.aborted) {
        target.replaceChildren(...title, ...contents.filter(Boolean));
        if (pulseReturn) {
          const selector = `[data-pulse-document="${CSS.escape(pulseReturn.id)}"]`;
          const group = target.querySelector(pulseReturn.highlight ? '.pulse-highlights' : '.pulse-timeline');
          (group?.querySelector(selector) || target.querySelector(selector))?.focus({ preventScroll: true });
          window.scrollTo({ top: pulseReturn.top, behavior: 'instant' });
        }
      }
    } catch (error) {
      updateAccount();
      if (!task.signal.aborted) target.replaceChildren(...title, message(error.message, renderRoute));
    }
  }
  for (const [menu, trigger] of [[accountMenu, connection], [mobileMenu, mobileMenuButton]]) {
    if (typeof menu.showPopover === 'function') {
      menu.addEventListener('beforetoggle', event => {
        if (event.newState === 'open') positionMenu(menu, trigger);
      });
    } else {
      trigger.addEventListener('click', () => {
        const open = menu.classList.contains('workbench-menu--open');
        closeMenus();
        if (!open) {
          positionMenu(menu, trigger);
          menu.classList.add('workbench-menu--open');
        }
      });
    }
    menu.addEventListener('click', event => {
      const action = event.target.closest('[data-account-action]');
      if (event.target.closest('a') || action) closeMenus();
      if (action?.dataset.accountAction === 'details') {
        trigger.focus({ preventScroll: true });
        showConnection();
      }
      if (action?.dataset.accountAction === 'exit') leaveWorkbench();
    });
  }
  window.addEventListener('resize', closeMenus);
  window.addEventListener('scroll', onNavigationScroll, { passive: true });
  document.addEventListener('pointermove', event => {
    if (!appShell.hidden && navigation.inert && !drawer.open && event.pointerType === 'mouse' && event.clientY <= 12) {
      setNavigationCollapsed(false);
    }
  }, { passive: true });
  revealNavigation.addEventListener('click', event => {
    setNavigationCollapsed(false);
    if (event.detail === 0) navigation.querySelector('.workbench-brand').focus({ preventScroll: true });
  });
  document.addEventListener('click', event => {
    if (!navigation.contains(event.target)) closeMenus();
    if (appShell.hidden || !navigation.inert || drawer.open || !window.getSelection()?.isCollapsed) return;
    const surface = event.target;
    if (surface.matches('body, main, div, section, article, aside, header, footer') &&
        !surface.closest('button, a, label, [role="button"], [contenteditable]') &&
        ![...surface.childNodes].some(child => child.nodeType === Node.TEXT_NODE && child.textContent.trim())) {
      setNavigationCollapsed(false);
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeMenus();
  });
  find('#object-search').addEventListener('click', openSearch);
  drawer.addEventListener('close', () => drawerTask?.abort());
  window.addEventListener('hashchange', () => {
    closeMenus();
    setNavigationCollapsed(false);
    if (drawer.open) drawer.close();
    renderRoute();
  });
  renderRoute();
}
