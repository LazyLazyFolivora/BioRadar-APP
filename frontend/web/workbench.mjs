import { calendarView } from './calendar-view.mjs?v=20261220-calendar';
import { createMobileGateway } from './mobile-api.mjs?v=20261218-campus';
import { mountPublicPages } from './public-pages.mjs?v=20261220-public';

const labels = {
  ask: '问雷达', pulse: '资讯', daily: '洞察报告', calendar: '关键日历',
  favorites: '收藏', topics: '专题', radar: '态势总览', about: '关于 BioRadar'
};
const askPath = '#/app/pulse/ask';
const radarBoards = [
  ['class-1', '1类新药'], ['class-2', '2类新药'], ['fda-cder', 'FDA CDER'], ['compound', '复方药物']
];
const columns = {
  '': '全部资讯', frontline: '一线', regulatory: '监管', clinical: '临床',
  research: '科研', pharmacy: '药学', industry: '产业'
};
const articleColumnLabels = { ...columns };
const sourceNames = new Map([
  ['cde_ctr', '药审中心'], ['clinicaltrials', 'ClinicalTrials.gov'],
  ['company_news', '企业公告'], ['fda_drug_safety', 'FDA'], ['hkex_reports', '港交所']
]);
const sourceName = item => sourceNames.get(item.source) || item.source || item.company_group;
const illustrations = ['report-lab-blue.webp', 'news-medicine.webp', 'news-research.webp', 'home-lab.webp'];
const iconPaths = {
  frontline: 'M4 5h12v15H5a2 2 0 0 1-2-2V5h1m12 4h5v9a2 2 0 0 1-2 2h-3M7 9h5M7 13h5M7 17h3',
  regulatory: 'M12 3l8 3v6c0 4-4 7-8 9-4-2-8-5-8-9V6ZM9 12l2 2 4-5',
  clinical: 'M9 3h6v6h6v6h-6v6H9v-6H3V9h6Z',
  research: 'M8 3h8M10 3v7l-6 9q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8',
  pharmacy: 'M4 13 13 4a5 5 0 0 1 7 7l-9 9a5 5 0 0 1-7-7ZM8 9l7 7',
  industry: 'M3 21h18M5 21V5h9v16M14 10h5v11M8 9h3M8 13h3M8 17h3',
  filter: 'M3 5h18l-7 8v6l-4 2v-8Z', add: 'M12 5v14M5 12h14',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  report: 'M5 3h9l5 5v13H5ZM14 3v5h5M9 12h6M9 16h4',
  warning: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v6M12 16v.2',
  chevron: 'm9 6 6 6-6 6'
};

function portalIcon(name) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('class', 'portal-icon');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', iconPaths[name]);
  svg.append(path);
  return svg;
}
const columnEnglish = {
  frontline: 'Frontline', regulatory: 'Regulatory', clinical: 'Clinical',
  research: 'Science', pharmacy: 'Pharmacy', industry: 'Industry'
};
const states = {
  partial_coverage: '覆盖不全', unresolved: '对象没认准', ambiguous: '多个候选'
};
const intros = {
  ask: '',
  calendar: '查看监管期限、临床计划和专利节点，按日期核对原件。',
  topics: '查看已发布的专题简报，跟踪关注的研究进展。',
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
  const { demo, node, button, message, loadingStatus, showDrawer, drawer, drawerBody, drawerFoot,
    linkToSource, configureDaily, startDaily } = ui;
  const find = selector => document.querySelector(selector);
  const target = find('#mobile-view');
  const connection = find('#gateway');
  const accountMenu = find('#account-menu');
  const navigation = find('.workbench-nav');
  if (!demo) navigation.querySelectorAll('[data-view="about"]').forEach(link => link.remove());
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
  let routeTask, drawerTask, current = '', topic = '';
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
  const newsSearch = find('.portal-search input');
  let renderedHash = '';
  const pulseNatures = [['', '全部性质'], ['fact', '事实'], ['clue', '线索']];
  let activityObserver;
  let activityPending = [];
  let activityTimer;
  function flushActivity() {
    activityTimer = undefined;
    if (!activityPending.length) return;
    const events = activityPending.splice(0, 50);
    gateway.request('me/events', { body: { events } }).catch(() => { /* 埋点失败不打断阅读 */ });
  }
  function observeActivity(root) {
    if (!gateway.connected || !('IntersectionObserver' in window)) return;
    if (!activityObserver) {
      activityObserver = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const id = entry.target.dataset.activityId;
          if (!id) continue;
          activityObserver.unobserve(entry.target);
          activityPending.push({ event_id: crypto.randomUUID(), doc_id: id, kind: 'impression' });
          if (!activityTimer) activityTimer = setTimeout(flushActivity, 800);
        }
      }, { threshold: 0.5 });
    }
    root.querySelectorAll('[data-activity-id]').forEach(element => activityObserver.observe(element));
  }
  function loadAppQr() {
    const images = [...document.querySelectorAll('.app-qr')];
    if (!images.length) return;
    gateway.request('app/download-qr', { binary: true, authenticated: false }).then(async blob => {
      if (!blob?.type?.startsWith('image/')) return;
      const url = URL.createObjectURL(blob);
      try {
        images.forEach(img => { img.src = url; });
        await Promise.all(images.map(img => img.decode()));
        images.forEach(img => { img.closest('.sitenav__app, .account-app').hidden = false; });
      } finally {
        URL.revokeObjectURL(url);
      }
    }).catch(() => { /* Keep the download entries hidden without a usable QR code. */ });
  }
  loadAppQr();
  function bindAccountAppCard() {
    const options = [...document.querySelectorAll('.account-app')];
    for (const option of options) {
      const card = option.querySelector('.account-app__card');
      option.addEventListener('mouseenter', () => {
        const menu = option.closest('.workbench-menu');
        const rect = menu.getBoundingClientRect();
        card.style.left = (rect.left - 8) + 'px';
        card.style.top = (rect.top + rect.height / 2) + 'px';
        card.style.transform = 'translate(-100%, -50%)';
        card.classList.add('show');
      });
      option.addEventListener('mouseleave', () => card.classList.remove('show'));
    }
  }
  bindAccountAppCard();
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
    const coverage = payload.coverage_statement === '仅展示已生成的平台内容，未生成不等于没有事件'
      ? undefined : payload.coverage_statement;
    const parts = [states[payload.status], coverage, payload.guardrail_notice,
      payload.mock ? '当前网关返回演示内容。' : ''].filter(Boolean);
    return parts.length ? message(parts.join(' · ')) : null;
  }
  function offlineNote() { return null; }
  function notConnected() {
    return message('连接移动网关后可查看已发布内容。', showConnection);
  }
  function canGenerate() {
    const { generated_content, async_jobs, is_demo } = gateway.capabilities;
    return gateway.connected && generated_content && async_jobs && !is_demo;
  }
  function canAsk() {
    return demo || Boolean(gateway.capabilities.resumable_ask);
  }
  function canResearch() {
    return demo || Boolean(gateway.capabilities.hosted_topics);
  }
  function setDrawer(title, ...contents) {
    drawerTask?.abort();
    drawerTask = new AbortController();
    showDrawer(title, ...contents);
    drawerFoot.append(action('关闭', () => drawer.close()));
    return drawerTask;
  }
  async function drawerLoad(title, loader, render) {
    const task = setDrawer(title, loadingStatus('正在加载…'));
    try {
      const data = await loader(task.signal);
      if (!task.signal.aborted) drawerBody.replaceChildren(...render(data).filter(Boolean));
    } catch (error) {
      updateAccount();
      if (!task.signal.aborted) drawerBody.replaceChildren(message(error.message, () => drawerLoad(title, loader, render)));
    }
  }
  function updateAccount() {
    find('.portal-links').hidden = !canAsk();
    const account = gateway.connected ? gateway.account : demo ? '演示管理员' : '登录账户';
    ui.setDailyAccount(gateway.accountId);
    const status = gateway.campusActive ? '已登录 · 校园统一身份认证' : gateway.connected ? '已登录 · 移动网关' : demo ? '演示模式' : '未登录';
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
      if (gateway.campusActive) {
        await gateway.logoutSchool();
      } else if (gateway.connected && gateway.capabilities.reader_tools) {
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
    const ownedLegacy = sample || (accountId && bookmarks[legacy]?.accountId === accountId);
    return { key, legacy: ownedLegacy ? legacy : key, sample, accountId };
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
    const clue = item.card_kind === 'lead' || ['lead', 'clue'].includes(item.result_nature);
    const title = button(item.title, 'feed__ttl workbench-story-link', open);
    if (pulseCard) {
      const { date, topicName, variant } = pulseCard;
      const column = pulseColumn(item);
      const headingTag = kind === 'report' ? 'h2' : 'h3';
      const dateLabel = date && node('time', '', date);
      if (dateLabel) dateLabel.dateTime = date;
      if (id) title.dataset.pulseDocument = id;
      const tags = [
        tag(topicName, 'tag--column'), tag(articleColumnLabels[column], 'tag--column'),
        tag(item.withdrawn && '已撤回', 'tag--warn'), tag(item.has_correction && '已更正', 'tag--info'),
        tag(clue ? '线索 · 待核' : item.biocheck_status === 'passed' ? '已核验' : '', clue ? 'tag--clue' : '')
      ].filter(Boolean);
      const sources = [
        text(sourceName(item)), dateLabel,
        item.version_id ? button('查看原件', 'pulse-card__evidence',
          () => openProvenance(item.version_id, !gateway.connected)) : null
      ].filter(Boolean);
      const card = node('article', variant ? 'pulse-card pulse-card--' + variant : 'pulse-card',
        node(headingTag, '', title), bookmark(item, kind),
        text(item.lead || item.summary, 'pulse-card__summary'),
        tags.length || sources.length ? node('div', 'pulse-card__meta',
          tags.length ? node('div', 'pulse-card__labels', ...tags) : null,
          sources.length ? node('div', 'pulse-card__source', ...sources) : null) : null);
      if (id) card.dataset.activityId = id;
      return card;
    }
    const info = node('div', 'feed__meta', tag(item.withdrawn && '已撤回', 'tag--warn'),
      tag(item.has_correction && '已更正', 'tag--info'), tag(item.is_demo && '联调样例'),
      tag(clue ? '线索 · 待核' : item.biocheck_status === 'passed' ? '✓ 已核验' : '', clue ? 'tag--clue' : ''),
      tag(articleColumnLabels[item.column_code], 'tag--column'), ...asList(item.tags ?? item.badges).map(value => tag(value)),
      ...entityTags(item.entity_tags));
    if (kind === 'report' && !saved) return node('article', 'card topic-brief',
      node('h3', '', title), text(item.lead || item.summary), info,
      text(item.published_at, 'prov'), bookmark(item, kind), action('阅读简报 →', open));
    const summary = text(item.lead || item.summary, 'feed__pts');
    const attribution = node('div', 'feed__attribution', text(sourceName(item)),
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

  function appendPulseFeed(list, groups, items, signal) {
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
      const card = feedCard(item, 'article', false, {});
      // Limit the timeline to one illustrated story per day.
      if (!entries.childElementCount && (item.cover_media?.handle || item.cover_media_sha256 || item.rank === 1)) {
        card.prepend(newsCover(item, signal, 'home-lab.webp'));
      }
      entries.append(card);
      count.textContent = entries.childElementCount + ' 条';
    }
  }

  function pulseColumn(item) {
    return item.column_code || { reg: 'regulatory', rd: 'research', industry: 'industry', clinical: 'clinical' }[item.category];
  }

  function illustration(src, classes) {
    const image = node('img', classes);
    image.alt = '生物医药研发示意图';
    image.src = './' + src;
    return image;
  }

  // Only validated gateway handles can replace the local editorial illustration.
  function newsCover(item, signal, fallback) {
    const figure = node('figure', 'news-cover');
    figure.append(illustration(fallback, 'news-illustration'));
    if (fallback === 'report-lab-blue.webp') figure.title = '示意图 · NIH NCATS / Daniel Soñé';
    figure.addEventListener('click', () => figure.closest('article')?.querySelector('.workbench-story-link')?.click());
    const handle = item.cover_media?.handle || item.cover_media_sha256;
    if (gateway.connected && handle && /^[\w-]{1,128}$/.test(handle)) {
      gateway.request('media/' + segment(handle), { signal, binary: true }).then(blob => {
        if (signal.aborted || !figure.isConnected || !blob.type.startsWith('image/')) return;
        const img = node('img', 'pulse-lead-image');
        img.alt = item.cover_media?.caption || '资讯配图';
        const url = URL.createObjectURL(blob);
        img.onload = () => {
          URL.revokeObjectURL(url);
          if (signal.aborted) return;
          figure.removeAttribute('title');
          figure.replaceChildren(img);
          if (item.cover_media?.caption) figure.append(node('figcaption', '', item.cover_media.caption));
        };
        img.onerror = () => URL.revokeObjectURL(url);
        img.src = url;
      }).catch(() => { /* Keep the local fallback on a missing or inaccessible cover. */ });
    }
    return figure;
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
        message(mine.length ? '这些专题还没有可阅读的简报。' : '关注专题后，简报会汇集到这里。')];
  }

  async function pulse(signal, restore = false, pageTitle) {
    const morePage = location.hash === '#/app/pulse/column/all';
    if (!gateway.connected && !fixtures) return [notConnected()];
    const mode = tabs([['all', '全部资讯'], ['topics', '我的专题']], pulseMode,
      value => { pulseMode = value; renderRoute(); }, 'pilltab pilltab--slide');
    if (pulseMode === 'topics') return [
      node('div', 'pulse-toolbar', mode), ...await personalTopics(signal),
      location.hash === '#/app/pulse' ? node('aside', 'news-rail', pulseAskHero()) : null
    ];
    const { mine, column, label } = feed;
    const scope = { ...pulseScope };
    const fixture = !gateway.connected && fixtures ? await fixtures : null;
    const sample = fixture?.pulse;
    const sampleOutsideScope = sample && Object.keys(scope).length > 0;
    const feedKey = JSON.stringify([gateway.accountId, mine, column, label, scope]);
    function requestPage({ cursor, page }) {
      if (mine) return gateway.request('articles/mine', { params: { limit: 20, cursor }, signal });
      const personalized = !column && !label && !Object.keys(scope).length;
      const params = personalized ? { limit: 20, ...(cursor ? { cursor } : {}) }
        : { ...scope, page_size: 20, column, label, ...(cursor ? { cursor } : { page }) };
      return gateway.request('feed', { params, signal });
    }
    const nextPage = data => data.next_cursor ? { cursor: data.next_cursor } :
      !mine && data.next_page ? { page: data.next_page } : null;
    let state = restore && pulseFeedState?.key === feedKey ? pulseFeedState : null;
    if (!state) {
      const envelope = sample ? { status: 'normal', data: {
        items: (sampleOutsideScope ? [] : sample.important_signals).filter(item =>
          !column || pulseColumn(item) === column).map(item => ({
            ...item,
            summary: item.summary || fixture.provenance?.[item.version_id]?.quoted_excerpt
          })).sort((a, b) =>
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
    function sectionTitle(zh, en, href) {
      const english = node('span', 'pulse-heading-en', en);
      english.lang = 'en';
      const heading = node('h2', 'pulse-section-title');
      const title = href ? node('a', 'pulse-section-link') : heading;
      title.append(zh, english);
      if (href) {
        title.href = href;
        heading.append(title);
      }
      return heading;
    }
    const listTitle = sectionTitle('近期资讯', 'Latest News');
    const timeline = node('section', 'pulse-timeline',
      node('header', 'pulse-timeline__head', listTitle, count),
      list, loader);
    const recent = node('section', 'pulse-recent');
    const frontline = node('section', 'pulse-frontline');
    const sections = node('div', 'pulse-sections');
    const highlights = node('section', 'pulse-highlights');
    const homeColumns = asList(gateway.capabilities.home_columns);
    const advertised = homeColumns.length ? homeColumns
      .filter(item => Object.hasOwn(columns, item.column_code) && item.column_code)
      .map(item => [item.column_code, columns[item.column_code]]) : Object.entries(columns).slice(1);
    const columnPath = key => '#/app/pulse/column/' + key;
    const categories = node('nav', 'news-categories', ...advertised.map(([key, name]) => {
      const link = node('a', '', portalIcon(key), key === 'frontline' ? '一线情报' : name + '资讯');
      link.href = columnPath(key);
      if (key === column) link.setAttribute('aria-current', 'page');
      return link;
    }));
    categories.setAttribute('aria-label', '资讯分类');
    const shortcuts = node('div', 'news-tracks');
    const categoryBlock = advertised.length ? node('section', 'news-index',
      node('h2', '', '资讯分类'), categories, shortcuts) : null;
    const moreNews = sectionTitle('更多资讯', 'More News', columnPath('all'));
    moreNews.classList.add('pulse-more-news');
    moreNews.firstChild.append(' →');
    const back = node('a', 'pulse-section-link', '← 全部资讯');
    back.href = '#/app/pulse';
    // Keep the recommended feed intact. Fetch extra rows only for short columns.
    const supplements = new Map();
    function buildFrontPage(feature) {
      const pool = firstItems.filter(item => item !== feature && !item.withdrawn);
      const used = new Set(feature ? [String(documentId(feature))] : []);
      const available = item => !item.withdrawn && item.title && documentId(item) &&
        !used.has(String(documentId(item)));
      const headline = item => {
        used.add(String(documentId(item)));
        const link = button(item.title, 'pulse-headline', () =>
          openArticle(documentId(item), sample ? item : null, false, true));
        link.dataset.pulseDocument = documentId(item);
        return link;
      };
      const candidates = pool.filter(item => documentId(item) && item.title);
      const byTime = (a, b) => (Date.parse(b.published_at || b.disclosed_date_cst) || 0)
        - (Date.parse(a.published_at || a.disclosed_date_cst) || 0);
      const latest = feature ? candidates.filter(item => pulseColumn(item) !== 'frontline').sort(byTime).slice(0, 5) : [];
      recent.replaceChildren(sectionTitle('近期资讯', 'Latest News'), ...latest.map((item, index) => {
        used.add(String(documentId(item)));
        const card = feedCard(item, 'article', false, { date: (item.disclosed_date_cst || item.published_at)?.slice(0, 10) });
        card.prepend(newsCover(item, signal, illustrations[index % illustrations.length]));
        return card;
      }));
      recent.hidden = !latest.length;
      function fillColumn(key, container, render) {
        let size = 0;
        function append(rows) {
          for (const item of rows) {
            if (size >= 5) break;
            if (!available(item)) continue;
            container.append(render(item));
            size++;
          }
        }
        append(candidates.filter(item => pulseColumn(item) === key).sort(byTime));
        if (sample || size === 5) return;
        if (!supplements.has(key)) {
          const extra = gateway.request('feed', { params: { column: key, page: 1, page_size: 12 }, signal })
            .then(response => asList(response.data?.items))
            .catch(() => { supplements.delete(key); return []; });
          supplements.set(key, extra);
        }
        const heading = container.firstChild;
        supplements.get(key).then(rows => {
          if (!signal.aborted && container.firstChild === heading) append(rows);
        });
      }
      frontline.hidden = !advertised.some(([key]) => key === 'frontline');
      frontline.replaceChildren(sectionTitle('一线情报', 'Frontline', columnPath('frontline')));
      if (!frontline.hidden) fillColumn('frontline', frontline, item => node('div', 'pulse-frontline-row', headline(item),
          item.card_kind === 'lead' || item.result_nature === 'clue' || item.result_nature === 'lead'
            ? tag('线索 · 待核', 'tag--clue') : null,
          text(sourceName(item), 'prov'),
          text((item.published_at || item.disclosed_date_cst)?.slice(0, 10), 'prov')));
      const picks = advertised.filter(([key]) => key !== 'frontline').map(([key, name]) => {
        const section = node('section', 'pulse-section', sectionTitle(name, columnEnglish[key], columnPath(key)));
        fillColumn(key, section, headline);
        return section;
      });
      sections.replaceChildren(...picks);
    }
    const labelsForDomain = asList(homeColumns.find(item => item.column_code === column)?.labels);
    const trackBar = node('div', 'pulse-track-filter');
    const tracks = new Set();
    function updateTracks(added) {
      const previous = tracks.size;
      for (const { track } of added) if (track && track !== '—') tracks.add(track);
      if (tracks.size === previous) return;
      const options = [['', '全部赛道'], ...Array.from(tracks, value => [value, value])];
      const popular = options.slice(1, 7);
      function chooseTrack(value) {
        pulseTrack = value;
        for (const [group, entries] of [[trackBar, options], [shortcuts, popular]]) {
          group.querySelectorAll('button').forEach((control, index) =>
            control.setAttribute('aria-pressed', String(entries[index][0] === value)));
        }
        updateList();
      }
      trackBar.replaceChildren(node('div', 'chiprow', node('span', 'cl', '赛道'),
        tabs(options, pulseTrack, chooseTrack, 'pulse-chips')));
      shortcuts.replaceChildren(tabs(popular, pulseTrack,
        value => chooseTrack(value === pulseTrack ? '' : value), 'pulse-chips'));
    }
    const selected = node('div', 'pulse-active');
    const natureButtons = tabs(pulseNatures, pulseNature, value => {
      pulseNature = value;
      pulseNatures.forEach(([key], index) => natureButtons.children[index].setAttribute('aria-pressed', String(key === value)));
      updateList();
    }, 'pulse-chips');
    const briefing = node('a', 'btn', '查看洞察报告 →');
    briefing.href = '#/app/daily';
    const moreFilters = node('details', 'pulse-more pulse-filter__more',
      node('summary', '', portalIcon('filter'), '更多筛选'),
      node('div', 'pulse-more__filters',
        sample && !mine ? row(action('视域 · ' + (scopeLabel(scope) || '江苏动态'), openPulseScope)) : null,
        !mine && labelsForDomain.length ? tabs([['', '全部标签'], ...labelsForDomain.map(label => [label, label])],
          label, value => { feed.label = value; pulseTrack = ''; renderRoute(); }, 'pulse-chips') : null,
        natureButtons, trackBar, node('div', 'pulse-filter__links', briefing)));
    for (const menu of [moreFilters, tools].filter(Boolean)) {
      menu.name = 'news-tools';
      menu.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
          menu.open = false;
          menu.querySelector('summary').focus();
        }
      });
      menu.addEventListener('click', event => {
        if (event.target.closest('button,a')) menu.open = false;
      });
      document.addEventListener('click', event => {
        if (menu.open && !menu.contains(event.target)) menu.open = false;
      }, { signal });
    }
    function clearFilters() {
      pulseQuery = ''; pulseNature = ''; pulseTrack = ''; pulseScope = {};
      feed.label = '';
      if (column) location.hash = '#/app/pulse';
      else renderRoute();
    }

    const groups = new Map();
    let shownCount = 0;
    let noResults;
    function filterItems(batch, query) {
      return batch.filter(item => {
        const rawNature = item.result_nature || item.card_kind;
        const nature = rawNature === 'lead' ? 'clue' : rawNature;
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
      const front = !morePage && !mine && !column && !label && !Object.keys(scope).length &&
        !pulseNature && !tracks.has(pulseTrack) && !query;
      // /feed 已按推荐顺序返回，只有离线样例需要按 rank 还原顺序。
      const recommended = sample && front ? [...firstItems].sort((a, b) =>
        (a.rank > 0 ? a.rank : Infinity) - (b.rank > 0 ? b.rank : Infinity)) : firstItems;
      const featured = front && recommended.find(item => !item.withdrawn && documentId(item) && item.title &&
        pulseColumn(item) !== 'frontline' && item.card_kind !== 'lead' && !['lead', 'clue'].includes(item.result_nature));
      moreNews.hidden = !front;
      timeline.hidden = front;
      if (front) observer.disconnect();
      else if (!added && !loading && state.next) readyForMore();
      if (!added) {
        recent.hidden = sections.hidden = frontline.hidden = true;
        if (front) {
          buildFrontPage(featured);
          sections.hidden = !advertised.length;
        }
        const heading = morePage && !mine ? sectionTitle('更多资讯', 'More News') : !mine && column
          ? sectionTitle(column === 'frontline' ? '一线情报' : columns[column] + '资讯', columnEnglish[column])
          : sectionTitle('近期资讯', 'Latest News');
        listTitle.replaceChildren(...heading.childNodes);
      }
      const shown = front ? [] : filterItems(added ?? items, query);
      if (shown.length) {
        noResults?.remove();
        appendPulseFeed(list, groups, shown, signal);
        shownCount += shown.length;
      } else if (!front && !shownCount && !noResults?.isConnected) {
        noResults = message(items.length || state.next ? '已加载的资讯中暂无匹配结果。' :
          envelope.message && envelope.message !== 'ok' ? envelope.message : '暂无已发布或生成的资讯。');
        list.append(noResults);
      }
      count.textContent = '已显示 ' + shownCount + ' 条';
      const applied = [
        mine ? '我的资讯' : null, !mine ? scopeLabel(scope) : null,
        !mine ? label : null, pulseNatures.find(([value]) => value && value === pulseNature)?.[1],
        tracks.has(pulseTrack) ? pulseTrack : null, query ? '搜索：' + pulseQuery.trim() : null
      ].filter(Boolean);
      const hasFilters = applied.some(value => value !== '我的资讯');
      const clear = selected.querySelector('button');
      selected.replaceChildren(...applied.map(value => tag(value, 'tag--info')));
      if (hasFilters) selected.append(clear || button('清除筛选', 'pulse-clear', clearFilters));
      if (added) return;
      highlights.hidden = !featured;
      pageTitle.textContent = featured ? '重点资讯' : mine ? '我的资讯' : '资讯';
      highlights.replaceChildren();
      if (featured) {
        const item = featured;
        const id = documentId(item);
        const lead = feedCard(item, 'article', false, {
          date: (item.disclosed_date_cst || item.published_at)?.slice(0, 10), variant: 'lead'
        });
        lead.prepend(newsCover(item, signal, 'home-lab.webp'));
        const excerpt = node('div', 'pulse-lead-excerpt');
        lead.append(node('details', 'news-excerpt', node('summary', '', '正文摘录'), excerpt));
        if (sample) {
          const quote = fixture.provenance?.[item.version_id]?.quoted_excerpt;
          if (quote && quote !== item.summary) excerpt.append(node('p', '', quote));
        } else if (id) {
          gateway.request('articles/' + segment(id), { signal }).then(({ data }) => {
            if (signal.aborted) return;
            const paragraphs = asList(data?.blocks).filter(block => block.type === 'paragraph' && block.text);
            const summary = item.lead || item.summary;
            excerpt.replaceChildren(...paragraphs.filter(block => block.text !== summary).slice(0, 2)
              .map(block => node('p', '', block.text)));
          }).catch(() => {});
        }
        highlights.append(lead);
      }
    }

    let loading = false;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) void loadMore();
    }, { rootMargin: '0px 0px 250px' });
    signal.addEventListener('abort', () => observer.disconnect(), { once: true });
    function readyForMore() {
      if (signal.aborted || timeline.hidden) return;
      if (!state.next) {
        loadStatus.textContent = items.length ? '已加载全部资讯' : '';
        return;
      }
      loadStatus.textContent = '继续下滑加载更多资讯';
      observer.observe(loader);
    }
    async function loadMore() {
      if (timeline.hidden || loading || !state.next || signal.aborted) return;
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
    pulseQuery = newsSearch.value;
    newsSearch.addEventListener('input', () => { pulseQuery = newsSearch.value; updateList(); }, { signal });
    updateTracks(items);
    updateList();
    const customize = canGenerate() ? primary('定制资讯', composeBrief) : null;
    customize?.prepend(portalIcon('add'));
    return [node('div', 'pulse-toolbar', mode, node('div', 'pulse-toolbar__actions',
      sample ? text('移动端离线样例', 'prov') : null, moreFilters, tools, customize)),
      selected,
      column || morePage ? back : null,
      sampleOutsideScope ? message('离线样例仅覆盖江苏重点监测范围。可清除筛选回到样例范围。') : null,
      pulseAvailability(envelope), node('div', 'pulse-editorial', highlights, recent), moreNews, timeline,
      node('aside', 'news-rail', categoryBlock, frontline,
        location.hash === '#/app/pulse' ? pulseAskHero() : null, sections)];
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
          illustration('news-research.webp', 'topic-photo'),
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
            canGenerate() && data.follow_supported === undefined ?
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
    const hosted = canResearch();
    const switcher = !topic ? tabs([['all', '全部专题'], ['mine', '我的专题'],
      ...(hosted ? [['research', '研究任务']] : [])], topicView, value => {
      topicView = value; topicOffset = 0; selectTopic('');
    }, 'pilltab') : null;
    if (topicView === 'research' && hosted) {
      const list = node('div', 'research-list', loadingStatus('正在读取研究任务…'));
      researchTasks(signal).then(contents => {
        if (!signal.aborted) list.replaceChildren(...contents.filter(Boolean));
      }).catch(error => {
        if (!signal.aborted) list.replaceChildren(message(error.message, renderRoute));
      });
      return [node('div', 'portal-content research-workspace', switcher, list)];
    }
    const compose = canGenerate() ? node('section', 'mcpcta',
      node('div', '', node('h4', '', '自然语言定制专题'), text('填写药物、靶点、企业或研究问题，保存为专题。')),
      primary('定制专题 →', composeTopic)) : null;
    const researchCta = hosted ? node('section', 'mcpcta',
      node('div', '', node('h4', '', '深度调研'), text('提出持续跟踪的研究命题，生成带引文与证据核查索引的决策参考·专报。')),
      primary('发起深度调研 →', () => gateway.connected ? researchComposer() : demo
        ? (topicView = 'research', selectTopic(''))
        : setDrawer('深度调研', message('请先连接移动网关。', showConnection)))) : null;
    if (gateway.connected) {
      return [compose, researchCta, switcher,
        gateway.capabilities.async_jobs ? row(action('任务记录', openJobs)) : null,
        ...await liveTopicContents(signal)];
    }
    if (!fixtures) return [compose, researchCta, notConnected()];

    const data = (await fixtures).topics;
    const reports = asList(data.reports);
    const entries = asList(data.live_topics).map(entry => ({
      ...entry, latest_report: reports.find(report => report.topic_id === entry.topic_id)
    }));
    if (topic) {
      const entry = entries.find(item => item.topic_id === topic);
      return [compose, researchCta, offlineNote(), row(action('← 返回专题目录', () => selectTopic(''))),
        entry ? node('h2', '', entry.label || entry.title) : null,
        entry ? row(topicFollowControl(entry)) : null,
        topicReportList(reports.filter(report => report.topic_id === topic))];
    }
    return [compose, researchCta, switcher, offlineNote(), ...topicEditorial(topicView === 'mine'
      ? entries.filter(entry => demoTopics.has(entry.topic_id)) : entries)];
  }

  function renderRadarBrief(result, title = '决策参考 · 专报') {
    const date = String(result.as_of_date || result.as_of || '').slice(0, 10);
    const card = node('article', 'radar-brief');
    const bar = node('header', 'brief-bar', '决策参考 · 专报');
    if (date) bar.append(node('span', '', '截至 ' + date));
    const root = node('div', 'brief-body');
    card.append(bar, root);
    const appendix = node('details', 'brief-appendix');
    appendix.append(node('summary', '', '内部附录 · 数据口径、查询范围与证据核查索引'));
    const refs = Array.isArray(result.citations) ? result.citations : [];
    const anchors = new Map();
    const onlineMap = new Map((Array.isArray(result.internet_context) ? result.internet_context : [])
      .map(item => [item.id, item]));
    function briefLink(url, label) {
      try {
        const u = new URL(url);
        if (['http:', 'https:'].includes(u.protocol) && !u.username && !u.password) {
          const a = node('a', '', label);
          a.href = u.href; a.target = '_blank'; a.rel = 'noopener noreferrer';
          return a;
        }
      } catch { /* 来源不可用 */ }
      return node('span', '', label);
    }
    const refsList = node('div');
    refs.forEach((ref, index) => {
      const code = String(ref.ref_id || ref.id || ref.citation_id || index + 1).replace(/[\[\]]/g, '');
      const item = node('p', '', '[' + code + '] ');
      const online = onlineMap.get(code);
      const label = online?.title || ref.label || ref.title || ref.version_id || '查看原文';
      if (ref.version_id) {
        item.append(button(label, 'askcite', () => openProvenance(ref.version_id, false)));
      } else {
        item.append(briefLink(online?.url || ref.source_url || ref.url, label));
      }
      const excerpt = online?.quote || ref.excerpt;
      if (ref.record_id) item.append(node('small', '', ref.record_id));
      if (typeof excerpt === 'string' && !/^[\s]*[\[{]/.test(excerpt)) item.append(node('small', '', excerpt));
      anchors.set(code, item);
      refsList.append(item);
    });
    function briefRich(container, value) {
      const pattern = /(\[[A-Z]+\d+(?:\.\d+)*\]|【联网】|（推断[^）]*）|（据媒体）|（继承自起始卡）|https?:\/\/[^\s）。，、<>")]+|\bP[012]\b)/g;
      for (const part of String(value).split(pattern)) {
        if (!part) continue;
        if (/^\[[A-Z]+\d+(?:\.\d+)*\]$/.test(part)) {
          container.append(button(part, part.startsWith('[W') ? 'cite-web' : 'cite-source', () => {
            appendix.open = true;
            (anchors.get(part.slice(1, -1)) || appendix).scrollIntoView({ block: 'center' });
          }));
        } else if (/^https?:/.test(part)) {
          container.append(briefLink(part, part));
        } else if (/^(【联网】|（推断|（据媒体|（继承|P[012]$)/.test(part)) {
          container.append(node('span', 'mark ' + (/^P\d$/.test(part) ? part : ''), part));
        } else {
          container.append(part);
        }
      }
    }
    function briefTable(rows, header) {
      const wrap = node('div', 'table-scroll');
      const table = node('table');
      for (const row of [header, ...rows]) {
        if (!Array.isArray(row)) continue;
        const tr = node('tr');
        for (const cell of row) {
          const td = node(row === header ? 'th' : 'td');
          briefRich(td, cell?.text ?? cell);
          tr.append(td);
        }
        table.append(tr);
      }
      wrap.append(table);
      return wrap;
    }
    function briefChart(c) {
      const labels = c.labels || c.x, data = c.series;
      const kind = c.chart_type || c.type;
      if (!['bar', 'grouped_bar', 'funnel'].includes(kind) || !Array.isArray(labels) || !Array.isArray(data)) return null;
      const sets = data.every(v => typeof v === 'number') ? [{ values: data }] : data;
      const max = Math.max(1, ...sets.flatMap(s => s.values || s.data || []).map(Math.abs));
      if (!Number.isFinite(max)) return null;
      const figure = node('figure');
      figure.append(node('figcaption', '', c.title || '数据对比'));
      labels.forEach((label, i) => {
        figure.append(node('strong', '', label));
        sets.forEach((s, j) => {
          const val = (s.values || s.data || [])[i];
          if (!Number.isFinite(val)) return;
          const h = c.highlight_zone;
          const hot = [h].flat().some(v => v === i || v === label || (i >= v?.start && i <= v?.end));
          const line = node('div', '', 'series');
          const bar = node('i');
          bar.style.width = (Math.abs(val) * 100 / max) + '%';
          bar.style.background = hot ? '#b91c1c' : j % 2 ? '#0f766e' : '#1e3a5f';
          if (kind === 'funnel') bar.style.margin = 'auto';
          const track = node('div');
          track.append(bar);
          line.append(track, node('span', '', [s.name, val, c.unit].filter(x => x != null).join(' ')));
          figure.append(line);
        });
      });
      if (c.source) {
        const small = node('small');
        figure.append(small);
        briefRich(small, c.source);
      }
      return figure;
    }
    root.append(node('h2', '', result.title || title || '决策参考 · 专报'));
    if (result.subtitle) root.append(node('small', '', result.subtitle));
    function briefSummary(value) {
      const box = node('blockquote');
      box.append(node('strong', 'brief-label', '核心提要'));
      const div = node('div');
      briefRich(div, String(value).replace(/^【核心提要】/, '').trim());
      box.append(div);
      root.append(box);
      return box;
    }
    if (result.summary) briefSummary(result.summary);
    let section = root;
    function briefMarkdown(value) {
      const lines = String(value).split('\n');
      for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim().replace(/^#+\s*/, '').replace(/\*\*/g, '');
        if (!line) continue;
        if (line.startsWith('【内部附录') || line.startsWith('内部附录')) section = appendix;
        if (/^```chart-json/.test(line)) {
          const data = [];
          while (++i < lines.length && !lines[i].trim().startsWith('```')) data.push(lines[i]);
          try {
            const chart = briefChart(JSON.parse(data.join('\n')));
            if (chart) { section.append(chart); continue; }
          } catch { /* 图表解析失败回退为文本 */ }
          section.append(node('pre', '', data.join('\n')));
          continue;
        }
        if (line.startsWith('|') && lines[i + 1]?.match(/^\s*\|[\s:|-]+\|/)) {
          const cells = s => s.trim().slice(1, -1).split('|').map(x => x.trim());
          const rows = [];
          i++;
          while (lines[i + 1]?.trim().startsWith('|')) rows.push(cells(lines[++i]));
          section.append(briefTable(rows, cells(line)));
          continue;
        }
        if (line.startsWith('【核心提要】')) briefSummary(line);
        else {
          const paragraph = node(/^#/.test(lines[i]) ? 'h3' : 'p');
          briefRich(paragraph, line);
          section.append(paragraph);
        }
      }
    }
    const blocks = result.answer_blocks?.length ? result.answer_blocks : result.blocks;
    let previous = '';
    if (Array.isArray(blocks) && blocks.length) {
      for (const b of blocks) {
        if (!b) continue;
        const text = typeof b === 'string' ? b : b.text || b.content || b.title || '';
        const heading = b.heading || '';
        if (/^【?(内部附录|证据附录)/.test(heading || text)) section = appendix;
        const isSummary = heading === '核心提要';
        if (heading && heading !== previous && !isSummary) section.append(node('h3', '', heading));
        previous = heading;
        let target = section;
        if (b.type === 'table' && Array.isArray(b.rows)) section.append(briefTable(b.rows, b.headers || b.columns));
        else if (['chart', 'chart-json', 'bar', 'grouped_bar', 'funnel'].includes(b.type)) {
          const c = b.chart || b.data || b;
          section.append(briefChart(c) || node('pre', '', JSON.stringify(c)));
        } else if (isSummary && text) target = briefSummary(text);
        else if (text) briefMarkdown(text);
        const ids = b.cites || b.citation_ids;
        if (Array.isArray(ids)) {
          const rowEl = node('div', 'brief-cites');
          for (const id of new Set(ids)) {
            const token = '[' + String(id).replace(/[\[\]]/g, '') + ']';
            if (!String(text).includes(token)) briefRich(rowEl, token);
          }
          if (rowEl.childNodes.length) target.append(rowEl);
        }
      }
    } else briefMarkdown(result.markdown || result.report_markdown || result.body || result.content || '');
    if (result.coverage_statement) appendix.append(node('p', '', result.coverage_statement));
    appendix.append(refsList);
    root.append(appendix);
    return card;
  }

  function researchComposer() {
    const query = node('textarea', 'workbench-input');
    query.rows = 5; query.maxLength = 4000; query.required = true;
    query.placeholder = '例如：持续跟踪 ADC 新药的临床进展，每月汇总一次';
    const period = node('select', 'workbench-input');
    period.append(new Option('仅生成一次专报', 'once'), new Option('每天刷新', 'daily'),
      new Option('每周刷新', 'weekly'), new Option('每月刷新', 'monthly'));
    period.value = 'weekly';
    const status = node('p', 'prov', '提交后系统会检索资料生成决策参考·专报，完成后可在研究任务中阅读。');
    const submit = node('button', 'btn btn--accent', '提交调研'); submit.type = 'submit';
    const form = node('form', '', node('label', 'field', '研究命题', query),
      node('label', 'field', '更新周期', period), submit, status);
    setDrawer('深度调研', form);
    let attempt;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const value = query.value.trim();
      if (submit.disabled || value.length < 2) { status.textContent = '请填写至少两个字的研究命题。'; return; }
      const body = { query: value, mode: period.value === 'once' ? 'once' : 'track' };
      if (body.mode === 'track') body.period = period.value;
      const fingerprint = JSON.stringify(body);
      if (!attempt || attempt.fingerprint !== fingerprint) attempt = { fingerprint, key: crypto.randomUUID() };
      submit.disabled = true; status.textContent = '正在提交调研…';
      try {
        const response = await gateway.request('custom-topics', { body: { ...body, request_id: attempt.key } });
        if (!response.data?.job_id) throw new Error('未收到调研任务编号，请重试提交。');
        drawer.close();
        topicView = 'research';
        selectTopic('');
      } catch (error) { submit.disabled = false; status.textContent = error.message; }
    });
  }

  function openResearchReport(id) {
    location.hash = '#/app/topics/research/' + segment(id);
  }

  async function researchTasks(signal) {
    const sample = !gateway.connected;
    const envelope = sample ? null : await gateway.request('custom-topics', { signal });
    const data = sample ? (await fixtures).research ?? {} : envelope.data ?? {};
    const topics = sample ? asList(data.topics) : asList(data.items).filter(item => item.visibility === 'private');
    const jobs = sample ? asList(data.jobs) : [];
    for (const id of new Set(asList(data.job_ids).map(String))) {
      try {
        const res = await gateway.request('custom-topics/jobs/' + segment(id), { signal });
        if (res.data) jobs.push(res.data);
      } catch (error) {
        if (error.status !== 404) throw error;
      }
    }
    const doneIds = new Set(topics.map(item => item.topic_id)
      .concat(jobs.map(job => job.topic_id).filter(Boolean)));
    const pending = jobs.filter(job => !doneIds.has(job.job_id) && !doneIds.has('app-' + job.job_id));
    const running = pending.filter(job => ['queued', 'running'].includes(job.status));
    const failed = pending.filter(job => job.status === 'failed');
    const once = pending.filter(job => job.status === 'succeeded' && job.result && !job.topic_id);
    const statusLabels = { queued: '排队中', running: '生成中', failed: '生成失败' };

    function taskRow(title, description, icon, controls, state) {
      const item = node('li', 'research-row',
        node('span', 'research-symbol', portalIcon(icon)),
        node('div', 'research-copy', node('h3', '', title),
          description && description !== title ? text(description) : null),
        controls);
      item.dataset.state = state;
      return item;
    }
    function jobRow(job) {
      const title = String(job.result?.title || job.title || job.question || '').replace(/^[·\s]+/, '') || '研究任务';
      const status = node('span', 'research-status', statusLabels[job.status]);
      const controls = node('div', 'research-actions', status);
      const failed = job.status === 'failed';
      const item = taskRow(title, job.message, failed ? 'warning' : 'clock', controls, job.status);
      if (!sample && !failed) {
        const cancel = button('取消任务', 'research-cancel', async () => {
          cancel.disabled = true;
          cancel.textContent = '取消中…';
          error.hidden = true;
          try {
            await gateway.request('custom-topics/jobs/' + segment(job.job_id) + '/cancel', { body: {} });
            if (!signal.aborted) await renderRoute();
          } catch (problem) {
            if (signal.aborted) return;
            error.textContent = problem.message || '取消失败，请重试。';
            error.hidden = false;
            cancel.disabled = false;
            cancel.textContent = '取消任务';
          }
        });
        cancel.setAttribute('aria-label', '取消任务 · ' + title);
        const error = node('p', 'research-error');
        error.setAttribute('role', 'alert');
        error.hidden = true;
        controls.append(cancel);
        item.querySelector('.research-copy').append(error);
      }
      return item;
    }
    function reportRow(item, id) {
      const title = item.title || item.label || '研究专报';
      const read = button('阅读专报', 'research-read', () => openResearchReport(id));
      read.append(portalIcon('chevron'));
      read.setAttribute('aria-label', '阅读专报 · ' + title);
      return taskRow(title, item.prompt || item.description, 'report', read, 'ready');
    }
    function group(label, entries) {
      return entries.length ? node('section', 'research-group',
        node('h2', '', label, node('span', 'research-count', String(entries.length))),
        node('ul', '', ...entries)) : null;
    }
    const groups = [
      group('进行中', running.map(jobRow)),
      group('生成失败', failed.map(jobRow)),
      group('一次性专报', once.map(job => reportRow(job.result, job.job_id))),
      group('周期跟踪专报', topics.map(item => reportRow(item, item.topic_id)))
    ].filter(Boolean);
    return [sample ? text('演示样例') : availability(envelope),
      ...groups, !groups.length && node('div', 'research-empty', portalIcon('report'),
        node('h2', '', '暂无研究任务'), text('发起深度调研后，任务进度和专报会显示在这里。'))];
  }

  function sampleSignalContents(item, headingTag = 'h4') {
    const publication = text([sourceName(item), item.disclosed_date_cst, item.late_arrival_note].filter(Boolean).join(' · '), 'prov article-publication');
    return [node(headingTag, 'evidence-title', item.title),
      publication,
      text(item.summary || item.template_title), text(item.guardrail_note, 'prov'),
      item.object_id || item.version_id ? node('div', 'evidence-links',
        item.object_id ? action('查看对象档案', () => openObject(item.object_id)) : null,
        item.version_id ? action('查看原件', () => openProvenance(item.version_id, true)) : null) : null];
  }

  function openSampleSignal(item) {
    setDrawer('证据卷宗', ...sampleSignalContents(item));
  }

  function openProvenance(id, sample = false, proof = null) {
    return drawerLoad('原件溯源', async signal => gateway.connected && !sample
      ? (proof ? gateway.request('provenance/hosted', { signal, body: { version_id: id, proof } })
        : gateway.request('provenance/' + segment(id), { signal }))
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
        content.replaceChildren(loadingStatus('正在读取图片…'));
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
        output.closest('.article-related').hidden = true;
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

  const readingText = value => String(value ?? '').replace(/\s+/g, ' ').trim();

  function articleTitle(value) {
    const parts = String(value ?? '').split(/((?:预计)?\d{4}-\d{2}-\d{2})/);
    return node('h1', 'evidence-title', ...parts.map((part, index) =>
      index % 2 ? node('span', 'article-date', part) : part));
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
    item.nature === 'clue' ? tag('线索 · 待核', 'tag--clue') : null,
    item.text, ...footnotes(item.citation_ids));
  const sourceRows = sources.map((source, index) => {
    const version = source.version_id || source.evidence_version_id;
    const card = node('section', 'card evidence-section',
      node('h4', '', '[' + (index + 1) + '] ' + (source.label || source.source_name || '参考来源')),
      text(source.support_note, 'prov'),
      node('div', 'source-actions',
        ...asList(source.reader_sources).map(ref => linkToSource(ref.title || ref.name || '原始来源', ref.url)),
        version ? action('查看版本存证', () => openProvenance(version)) : null));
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
    else if (block.type === 'judgment_box') fragment = renderJudgment(documentData.judgment, report ? null : documentData.title);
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
  const evidenceSources = sourceRows.length ? node('details', 'evidence-source-list',
    node('summary', '', '证据与原件（' + sourceRows.length + '）'), ...sourceRows) : null;
  if (evidenceSources) evidenceSources.open = true;
  const fullText = contents.some(Boolean) ? node(report ? 'details' : 'section', report ? 'evidence-source-list' : 'article-body',
    report ? node('summary', '', '完整正文') : null,
    asList(documentData.toc).length ? row(...documentData.toc.map(item => action(item.text,
      () => document.getElementById('block-' + item.block_id)?.scrollIntoView({ block: 'nearest' })))) : null,
    ...contents) : null;
  if (report && fullText && !sourceRows.length) fullText.open = true;
  const lead = documentData.lead || documentData.summary;
  const redundantLead = !report && contents.some(Boolean) && readingText(documentData.title).startsWith(readingText(lead));
  const source = sourceName(documentData);
  const tags = entityTags(documentData.entity_tags);
  return [availability(envelope), documentData.withdrawn && message('本文已撤回。'),
    report ? node('h4', 'evidence-title', documentData.title) : articleTitle(documentData.title),
    text([source === 'platform' ? '平台资讯' : source, documentData.published_at].filter(Boolean).join(' · '), 'prov article-publication'),
    redundantLead ? null : text(lead, 'evidence-lead'),
    tags.length ? row(...tags) : null, ...changes,
    fullText, evidenceSources,
    documentData.own_publication?.status === 'published' ? withdrawControl(documentData) : null,
    detailFeedback(documentData.doc_id || documentData.id || id, documentData.feedback,
      sources.filter(source => source.card_id?.startsWith('crd_')))];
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
      return [availability(envelope), ...items.map(item => renderJudgment(item)),
        !items.length && message('暂无已形成的研判。'),
        row(page > 1 ? action('上一页', () => openJudgments(page - 1)) : null,
          data.next_page ? action('下一页', () => openJudgments(data.next_page)) : null)];
    });
  }
  function renderJudgment(judgment, articleTitle = null) {
    if (!judgment) return null;
    const labels = { open: '待跟踪', tracking: '跟踪中', confirmed: '已有确认', refuted: '已证伪',
      expired: '已到期', corrected: '已更正', corroborated: '已有旁证', retracted: '已撤回',
      closed: '已结案', decayed: '已到期' };
    const notes = (title, entries) => asList(entries).length ?
      node('section', 'evidence-section', node('h4', '', title),
        node('ul', '', ...entries.map(entry => node('li', '', entry)))) : null;
    const article = articleTitle != null;
    const status = tag((judgment.alert_level === 'worth_watching_hint' ? '值得跟' : '研究判断') +
      ' · ' + (labels[judgment.state] || '状态待确认'));
    const review = judgment.review_by && '复看日期 ' + judgment.review_by;
    return node(article ? 'section' : 'aside', article ? 'article-judgment' : 'callout',
      article ? node('header', 'judgment-meta', status, review ? node('span', '', review) : null) : status,
      article && readingText(judgment.claim) === readingText(articleTitle) ? null : text(judgment.claim),
      text(judgment.why_flagged),
      notes('其他可能解释', judgment.alternatives), notes('撤回条件', judgment.falsifiers),
      article ? null : text(review, 'prov'),
      ...asList(judgment.state_history).map(entry =>
        text([entry.at, labels[entry.state] || '状态更新', entry.note].filter(Boolean).join(' · '), 'prov')));
  }
  function withdrawControl(documentData) {
    const status = node('p', 'prov', '');
    const control = action('撤回这篇快讯', async () => {
      if (control.disabled || !window.confirm('确定撤回这篇已发布的快讯吗？撤回后读者将看到已撤回标记。')) return;
      control.disabled = true;
      try {
        await gateway.request('articles/' + segment(documentData.doc_id || documentData.id) + '/withdraw',
          { body: { expected_revision: documentData.own_publication.revision } });
        status.textContent = '已撤回，列表刷新后可见。';
        control.textContent = '已撤回';
      } catch (error) { status.textContent = error.message; control.disabled = false; }
    });
    return node('section', 'evidence-section', node('h4', '', '发布状态'),
      tag('已发布 · 公开稿版本 ' + documentData.own_publication.revision, 'tag--info'), control, status);
  }
  function detailFeedback(id, previous, wrongCards = []) {
    const status = node('p', 'prov', '');
    let selected = typeof previous === 'string' ? previous : previous?.mark;
    const group = row();
    const picker = node('div', 'ask-feedback-cards');
    async function save(mark, cardId) {
      for (const item of group.children) item.disabled = true;
      try {
        await gateway.request('docs/' + segment(id) + '/feedback',
          { body: cardId ? { mark, card_id: cardId } : { mark } });
        selected = mark;
        for (const item of group.children) item.setAttribute('aria-pressed', String(item.dataset.mark === mark));
        status.textContent = cardId ? '已提交核查。' : '已保存反馈。';
        picker.replaceChildren();
      } catch (error) { status.textContent = error.message; }
      finally { for (const item of group.children) item.disabled = false; }
    }
    for (const [value, label] of [['useful', '有用'], ['useless', '没用'], ['known', '已知'], ['wrong', '有误']]) {
      const control = action(label, async () => {
        if (value === 'wrong') {
          if (!wrongCards.length) { status.textContent = '当前快讯没有可报错的原卡。'; return; }
          picker.replaceChildren(node('h5', '', '选择需要核查的原卡'),
            ...wrongCards.map(card => action(card.label || card.source_name || '原卡 [' + card.citation_no + ']',
              () => save('wrong', card.card_id))));
          return;
        }
        const mark = selected === value ? null : value;
        await save(mark);
      });
      control.dataset.mark = value;
      control.setAttribute('aria-pressed', String(selected === value));
      group.append(control);
    }
    return node('section', 'evidence-section', node('h4', '', '反馈'), group, picker, status);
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
    const live = gateway.connected;
    if (!live && !fixtures) { setDrawer('对象检索', notConnected()); return; }
    const query = node('input', 'workbench-input');
    query.type = 'search';
    query.placeholder = live ? '输入对象名称' : '输入对象名称或别名';
    query.setAttribute('aria-label', '对象名称');
    query.maxLength = 64;
    const results = node('div', 'qfindlist');
    const submit = node('button', 'btn btn--accent', '检索'); submit.type = 'submit';
    const form = node('form', 'qfind', query, submit);
    const task = setDrawer('对象检索', form, results);
    let search;
    task.signal.addEventListener('abort', () => search?.abort(), { once: true });
    query.addEventListener('input', () => {
      search?.abort();
      results.replaceChildren();
    });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const value = query.value.trim();
      if (!value) return;
      search?.abort();
      search = new AbortController();
      const { signal } = search;
      results.replaceChildren(loadingStatus('正在检索…'));
      try {
        const envelope = live
          ? await gateway.request('objects/search', { params: { q: value, limit: 20 }, signal })
          : { data: { items: (await fixtures).catalog.filter(item =>
            [item.name, ...asList(item.aliases)].some(part => String(part ?? '').toLowerCase().includes(value.toLowerCase()))) } };
        if (signal.aborted) return;
        const hits = asList(envelope.data?.items).filter(item => live ? item?.tag_id : item?.object_id);
        results.replaceChildren(...[!live && offlineNote(), availability(envelope), ...hits.map(item =>
          button(item.name || item.tag_id || item.object_id, 'qfindhit',
            () => live ? openTagPage(item.tag_id) : openObject(item.object_id))),
        !hits.length && message('当前范围内未命中对象。')].filter(Boolean));
      } catch (error) {
        if (!signal.aborted) results.replaceChildren(message(error.status === 404
          ? '当前移动网关未提供对象检索接口。' : error.message, () => form.requestSubmit()));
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
    const { createSituation } = await import('./situation/view.mjs?v=20261219-portal');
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

  const sendArrow = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>';

  function pulseAskHero() {
    if (pulseHero && pulseHeroAccount === gateway.accountId) return pulseHero;
    clearPulseHero();
    pulseHeroAccount = gateway.accountId;
    const { signal } = pulseHeroTask = new AbortController();
    const arrow = node('span', 'ask-send');
    arrow.innerHTML = sendArrow;
    const viewRadar = node('a', 'ask-heading-link', '查看态势数据', arrow);
    viewRadar.href = '#/app/radar';
    const canvas = node('canvas', 'ask-heading-globe');
    canvas.setAttribute('aria-hidden', 'true');
    import('./situation/view.mjs?v=20261219-portal')
      .then(({ mountGlobePreview }) => {
        if (!signal.aborted) return mountGlobePreview(canvas, signal, { gateway: demo ? null : gateway });
      })
      .catch(() => { if (!signal.aborted) canvas.hidden = true; });
    pulseHero = node('div', 'ask-heading-visual', canvas, viewRadar);
    return pulseHero;
  }

  function ask(signal) {
    let mode = 'query';
    const input = node('textarea', 'workbench-input'); input.rows = 4;
    const autoResize = () => { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; };
    input.addEventListener('input', autoResize);
    const answer = node('div');
    const send = node('button', 'ask-send');
    send.innerHTML = sendArrow;
    send.type = 'submit'; send.setAttribute('aria-label', '发送问题');
    const controls = node('div', 'ask-switch');
    const bottomBar = node('div', 'askbar__bottom', controls);
    const sample = demo && !gateway.connected;
    const form = node('form', 'askbar', node('div', 'askbar__combo', input, sample ? bottomBar : null), send);
    const examples = node('div', 'asksamples');
    // Fade Up on Scroll：示例问题进入视口时从下方 24px 淡入上移到原位（0.6s），离开视口复位、滚动回来再播放
    const askFadeObserver = 'IntersectionObserver' in window
      ? new IntersectionObserver(entries => {
          for (const entry of entries) {
            entry.target.classList.toggle('is-visible', entry.isIntersecting);
          }
        }, { threshold: 0.2 })
      : null;
    const layer = node('div', 'ask-wave-layer');
    layer.setAttribute('aria-hidden', 'true');
    signal.addEventListener('abort', () => askFadeObserver?.disconnect(), { once: true });
    const clear = node('button', 'btn ask-tool');
    clear.type = 'button';
    clear.setAttribute('aria-label', '清空问答');
    clear.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m10 5v6m-4-6v6"/></svg>';
    clear.addEventListener('click', () => { input.value = ''; answer.replaceChildren(); });
    const historyButton = node('button', 'btn ask-tool');
    historyButton.type = 'button';
    historyButton.setAttribute('aria-label', '历史问答');
    historyButton.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';
    historyButton.addEventListener('click', openAskHistory);
    const composer = node('section', 'ask-composer', form, examples, row(clear, historyButton), layer);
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
    function update() {
      const switcher = tabs([['query', '常规问询'], ['deep', '深度研判']], mode, value => {
        mode = value; answer.replaceChildren(); update(); updateExamples();
      }, 'pilltab pilltab--slide');
      for (const control of switcher.children) markWaveLabel(control);
      controls.replaceChildren(switcher);
    }
    function updateExamples() {
      input.placeholder = mode === 'query' ? '查询对象、事件和指标，查看可追溯的出处。' :
        '按支持证据、反面解释和缺口组织材料，供研究员研判。';
      const questions = mode === 'query'
        ? ['江苏在 ADC 与小核酸赛道和上海、北京相比位次如何？', '查询尼莫地平片持有人（MAH）与生产企业']
        : ['评估 GLP-1 靶点在代谢性肝病中的机制证据强度'];
      if (askFadeObserver) {
        for (const sample of examples.querySelectorAll('.asksample')) askFadeObserver.unobserve(sample);
      }
      examples.replaceChildren(...questions.map(question => markWaveLabel(button(question, 'asksample', () => {
        input.value = question; form.requestSubmit();
      }))));
      // 等元素挂载到 DOM 后再 observe，否则 IntersectionObserver 拿不到 layout box、无法重播
      requestAnimationFrame(() => {
        if (signal.aborted) return;
        for (const sample of examples.querySelectorAll('.asksample')) {
          if (askFadeObserver) askFadeObserver.observe(sample);
          else sample.classList.add('is-visible');
        }
      });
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
    if (sample) update();
    updateExamples();
    function renderAnswer(query, envelope) {
      const result = envelope.data ?? {};
      const references = new Map(asList(result.citations).map(citation => [citation.id, citation]));
      const cite = ref => ref?.version_id ? button(ref.label || '依据', 'askcite',
        () => openProvenance(ref.version_id, !gateway.connected)) : null;
      const group = (title, entries) => asList(entries).length ? node('section', 'asksect',
        node('h4', '', title), ...entries.map(item => node('div', 'askline', node('div', 'askline__tx', askMarkdown(item.text),
          ...asList(item.citation_ids).map(id => references.get(id)).filter(Boolean).map(cite))))) : null;
      answer.replaceChildren(...[availability(envelope),
        node('article', 'askans', text(query, 'askans__q'), group('已提供的事实', result.facts), group('待核线索', result.clues),
          ...asList(result.followups).map(question => action(question, () => { input.value = question; form.requestSubmit(); })),
          !asList(result.facts).length && !asList(result.clues).length && message('当前覆盖范围内未返回可展示的回答。'))].filter(Boolean));
    }
    if (!gateway.connected && !fixtures) return [notConnected()];
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const query = input.value.trim();
      if (!query || send.disabled) return;
      const task = routeTask; const requestedMode = mode;
      let streamTask;
      send.disabled = true; answer.replaceChildren(loadingStatus('正在读取证据…'));
      try {
        if (gateway.connected) {
          const requestId = crypto.randomUUID();
          streamTask = new AbortController();
          const progress = loadingStatus('问雷达正在思考…');
          const stop = action('停止', async () => {
            if (stop.disabled) return;
            stop.disabled = true;
            try { await gateway.request('ask/runs/' + segment(requestId) + '/stop', { body: {} }); } catch { /* 停止失败不阻断 */ }
            streamTask.abort();
          });
          answer.replaceChildren(progress, row(stop));
          let deltaText = '';
          await gateway.stream('ask', {
            body: { query, request_id: requestId },
            signal: streamTask.signal,
            timeout: 170000,
            onFrame: frame => {
              if (task.signal.aborted || mode !== requestedMode) return;
              if (frame.kind === 'progress') progress.replaceChildren(frame.text);
              else if (frame.kind === 'delta') {
                progress.classList.remove('loading-status');
                deltaText += frame.text;
                progress.replaceChildren(deltaText);
              }
              else if (frame.kind === 'result') renderAnswer(query, frame.body);
              else if (frame.kind === 'error') answer.replaceChildren(message(frame.message));
            }
          });
          if (!streamTask.signal.aborted && answer.contains(stop)) {
            answer.replaceChildren(message('问雷达未返回完整结果，请稍后重试。'));
          }
        } else {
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
          renderAnswer(query, envelope);
        }
      } catch (error) {
        if (!task.signal.aborted && !streamTask?.signal.aborted)
          answer.replaceChildren(message(error.status === 404 ? '当前移动网关未提供问雷达接口。' : error.message));
      } finally { send.disabled = false; }
    });
    return [gateway.connected ? null : offlineNote(),
      node('p', 'ask-slogan', '事实和待核线索分开展示，可逐条查证。'),
      composer, answer];
  }
  function askMarkdown(value) {
    const root = node('div', 'ask-md');
    if (typeof window.markdownit !== 'function') { root.append(text(value)); return root; }
    const parser = window.markdownit({ html: false, breaks: true, maxNesting: 32 });
    root.innerHTML = parser.render(String(value ?? ''));
    for (const link of root.querySelectorAll('a')) {
      try {
        const url = new URL(link.getAttribute('href') || '', location.href);
        if (!['http:', 'https:'].includes(url.protocol)) {
          link.removeAttribute('href');
          link.setAttribute('aria-disabled', 'true');
        } else {
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
        }
      } catch { link.removeAttribute('href'); }
    }
    return root;
  }
  function askCitations(envelope) {
    return new Map(asList(envelope.data?.citations).map(citation => [citation.id, citation]));
  }
  function askGroups(envelope, sample) {
    const result = envelope.data ?? {};
    const references = askCitations(envelope);
    const cite = ref => ref?.version_id ? button(ref.label || '依据', 'askcite',
      () => openProvenance(ref.version_id, sample)) : null;
    const group = (title, entries) => asList(entries).length ? node('section', 'asksect',
      node('h4', '', title), ...entries.map(item => node('div', 'askline', node('div', 'askline__tx', askMarkdown(item.text),
        ...asList(item.citation_ids).map(id => references.get(id)).filter(Boolean).map(cite))))) : null;
    return [group('已提供的事实', result.facts), group('待核线索', result.clues),
      ...asList(result.followups).map(question => text('可追问 · ' + question, 'prov')),
      !asList(result.facts).length && !asList(result.clues).length && message('当前覆盖范围内未返回可展示的回答。')];
  }
  function openAskHistory() {
    return drawerLoad('历史问答', signal => gateway.request('ask/history', { signal }), envelope => {
      const items = asList(envelope.data?.items);
      return [row(action('刷新', () => openAskHistory())),
        ...items.map(item => node('div', 'card evidence-section',
          node('h4', '', item.question || '问答记录'), text(item.updated_at, 'prov'),
          item.can_follow ? tag('可追问', 'tag--info') : null,
          row(action('查看', () => openAskThread(item.conversation_id)),
            action('删除', async () => {
              try {
                await gateway.request('ask/history/' + segment(item.conversation_id) + '/delete', { body: {} });
                openAskHistory();
              } catch (error) { drawerBody.append(message(error.message)); }
            })))),
        !items.length && message('暂无历史问答。')];
    });
  }
  function openAskThread(identity) {
    return drawerLoad('问答详情', signal => gateway.request('ask/history/' + segment(identity), { signal }), envelope => {
      const data = envelope.data ?? {};
      return [availability(envelope),
        ...asList(data.turns).map(turn => node('article', 'askans', text(turn.question, 'askans__q'),
          ...askGroups({ data: turn.answer ?? {}, status: envelope.status }, false),
          text(turn.created_at, 'prov'))),
        !asList(data.turns).length && message('暂无对话记录。')];
    });
  }
  async function about(signal) {
    const { createAboutFlow, mechanismExample } = await import('./about-flow.mjs?v=20261214-about');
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
      item.sample === sample && (sample || (accountId && item.accountId === accountId)));
    const daily = ui.getDailyFavorites();
    const count = text('共 ' + (stored.length + daily.length) + ' 条 · 收藏保存在当前浏览器', 'prov');
    if (!stored.length && !daily.length) {
      const entry = node('a', 'btn', '浏览资讯');
      entry.href = '#/app/pulse';
      return [count, node('div', 'favorite-empty', message('暂无收藏。'), entry)];
    }
    const savedCard = item => {
      const card = feedCard({ title: item.title, ...item.preview, id: item.id }, item.kind, true);
      const photo = item.kind === 'report' ? 'news-research.webp' :
        pulseColumn(item.preview || {}) === 'industry' ? 'home-lab.webp' : 'news-medicine.webp';
      card.prepend(illustration(photo, 'favorite-photo'));
      return card;
    };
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
        illustration('news-research.webp', 'favorite-photo'),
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
    let hash = location.hash;
    if (!showPage(hash)) {
      clearPulseHero();
      return;
    }
    updateAccount();
    if ((!demo && hash === '#/app/about') || (hash === askPath && !canAsk())) {
      hash = '#/app/pulse';
    } else if (hash.startsWith('#/app/topics/research/') && !canResearch()) {
      hash = '#/app/topics';
    }
    if (hash !== location.hash) history.replaceState(history.state, '', hash);
    const isAsk = hash === askPath;
    const articleRoute = !isAsk && hash.match(/^#\/app\/pulse\/([^/?#]+)$/);
    const radarRoute = hash.match(/^#\/app\/radar\/([^/?#]+)$/);
    const researchRoute = hash.match(/^#\/app\/topics\/research\/([^/?#]+)$/);
    const returnedFromAsk = hash === '#/app/pulse' && renderedHash === askPath;
    const sectionKey = hash.match(/^#\/app\/pulse\/column\/([a-z]+)$/)?.[1];
    const section = Object.hasOwn(columns, sectionKey) ? sectionKey : '';
    const isFeed = hash === '#/app/pulse' || !!section || sectionKey === 'all';
    if (isFeed && renderedHash !== hash && (sectionKey === 'all' || renderedHash === '#/app/pulse/column/all')) {
      window.scrollTo({ top: 0, behavior: 'instant' });
    }
    if (isFeed && section !== feed.column) {
      feed = { mine: false, column: section, label: '' };
      pulseMode = 'all';
      pulseTrack = pulseNature = pulseQuery = '';
      pulseScope = {};
      window.scrollTo({ top: 0, behavior: 'instant' });
    }
    newsSearch.value = isFeed && pulseMode === 'all' ? pulseQuery : '';
    const pulseReturn = isFeed && renderedHash !== hash && !returnedFromAsk
      ? history.state?.pulseReturn : null;
    renderedHash = hash;
    const requested = isAsk ? 'ask' : articleRoute || isFeed ? 'pulse' : researchRoute ? 'topics' : radarRoute ? 'radar' : hash.match(/^#\/app\/([a-z]+)$/)?.[1];
    current = Object.hasOwn(labels, requested) ? requested : 'pulse';
    if (hash !== '#/app/pulse') clearPulseHero();
    const task = routeTask = new AbortController();
    find('#view').dataset.page = articleRoute || researchRoute ? 'article' : current;
    find('#daily-view').hidden = current !== 'daily';
    target.hidden = current === 'daily';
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
      const body = node('article', 'article-reading', loadingStatus('正在加载资讯…'));
      const relatedBody = node('div', 'article-related__body');
      const related = node('aside', 'article-related', node('h2', '', '相关资讯'), relatedBody);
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
          if (gateway.connected) {
            const owner = gateway.accountId;
            let started = document.hidden ? null : performance.now();
            const finishDwell = () => {
              if (started === null) return;
              const ms = Math.min(3600000, Math.round(performance.now() - started));
              started = null;
              if (ms >= 1000 && gateway.accountId === owner) {
                activityPending.push({ event_id: crypto.randomUUID(), doc_id: id, kind: 'dwell', dwell_ms: ms });
                if (!activityTimer) activityTimer = setTimeout(flushActivity, 800);
              }
            };
            document.addEventListener('visibilitychange', () => {
              if (document.hidden) finishDwell(); else started = performance.now();
            }, { signal: task.signal });
            task.signal.addEventListener('abort', finishDwell, { once: true });
          }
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
    if (researchRoute) {
      document.title = '研究专报 · BioRadar';
      const back = node('a', 'btn article-back', '返回研究任务');
      back.href = '#/app/topics';
      const body = node('article', 'card article-reading', loadingStatus('正在加载专报…'));
      target.replaceChildren(back, body);
      window.scrollTo({ top: 0, behavior: 'instant' });
      try {
        const raw = decodeURIComponent(researchRoute[1]);
        const once = /^\d+$/.test(raw);
        let data, envelope = null;
        if (gateway.connected) {
          const path = (once ? 'custom-topics/jobs/' : 'custom-topics/') + segment(raw);
          envelope = await gateway.request(path, { signal: task.signal });
          task.signal.throwIfAborted();
          data = envelope.data ?? {};
        } else {
          data = (await fixtures)?.research?.brief ?? {};
        }
        const briefData = gateway.connected ? data.result : data;
        const blocks = briefData && (briefData.title || briefData.summary || briefData.answer_blocks)
          ? [renderRadarBrief(briefData, data.title || '决策参考 · 专报')] : [];
        if (!task.signal.aborted) {
          body.replaceChildren(...[
            envelope ? availability(envelope) : null,
            data.trigger?.period && text('跟踪周期 · ' +
              ({ daily: '每天刷新', weekly: '每周刷新', monthly: '每月刷新' })[data.trigger.period], 'prov'),
            data.next_run_at && text('下次更新 · ' + String(data.next_run_at).slice(0, 10), 'prov'),
            data.last_update_error && message(data.last_update_error),
            ...blocks,
            !blocks.length && message(data.visibility === 'public'
              ? '当前关联主卡，暂未发布专报正文。' : '暂时没有可阅读的结果。')
          ].filter(Boolean));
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
      startDaily(task.signal);
      return;
    }
    const title = current === 'about' || current === 'radar' ? [] : [heading(labels[current], intros[current])];
    if (current === 'topics' && topicView === 'research' && canResearch()) {
      const header = heading(labels.topics, '查看调研进度，阅读已生成的专报。');
      header.classList.add('research-head');
      if (gateway.connected) {
        const launch = primary('发起深度调研', researchComposer);
        launch.prepend(portalIcon('add'));
        header.append(launch);
      }
      title[0] = header;
    }
    if (hash === '#/app/pulse') {
      title[0].classList.add('pulse-title');
    }
    if (isAsk) {
      const back = node('a', 'btn article-back', '返回资讯');
      back.href = '#/app/pulse';
      title.unshift(back);
    }
    target.replaceChildren(...title, loadingStatus('正在加载…'));
    if (current === 'radar' || isAsk || returnedFromAsk) window.scrollTo({ top: 0, behavior: 'instant' });
    try {
      const contents = current === 'pulse'
        ? await pulse(task.signal, Boolean(pulseReturn), title[0].querySelector('h1'))
        : await views[current](task.signal);
      if (!task.signal.aborted) {
        const side = contents.filter(el => el?.matches?.('.news-rail, .mcpcta'));
        const main = [...title, ...contents.filter(el => el && !side.includes(el))];
        if (side.length) {
          const rail = current === 'topics' ? node('aside', 'topic-rail', ...side) : side[0];
          target.replaceChildren(node('div', 'portal-columns', node('div', 'portal-content', ...main), rail));
        } else {
          target.replaceChildren(...main);
        }
        observeActivity(target);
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
  find('.portal-search').addEventListener('submit', event => {
    event.preventDefault();
    const value = newsSearch.value.trim();
    if (!target.hidden && target.querySelector('.pulse-filter__more')) {
      if (newsSearch.value !== pulseQuery) newsSearch.dispatchEvent(new Event('input'));
    } else if (value) {
      feed = { mine: false, column: '', label: '' };
      pulseMode = 'all';
      pulseTrack = pulseNature = '';
      pulseQuery = value;
      if (location.hash === '#/app/pulse') renderRoute();
      else location.hash = '#/app/pulse';
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  });
  drawer.addEventListener('close', () => drawerTask?.abort());
  window.addEventListener('hashchange', () => {
    closeMenus();
    setNavigationCollapsed(false);
    if (drawer.open) drawer.close();
    renderRoute();
  });
  renderRoute();
}
