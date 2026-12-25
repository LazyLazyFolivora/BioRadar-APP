'use strict';

const $ = id => document.getElementById(id);
const list = value => Array.isArray(value) ? value : [];
const fallbackScope = { space_code: '320000', park_name: '全省', pool_id: 'js_focus_43', group_mode: 'group' };
const demoMonth = '2026-12';
const state = {
  tab: 'pulse',
  scope: { ...fallbackScope, ...mobileApi.readLocal('scope', {}) },
  draft: null,
  scopeOptions: null,
  pulseCategory: 'all',
  pulseTrack: 'all',
  topic: '',
  topicView: 'recommended',
  mode: 'structured_ontology',
  conversation: null,
  chatTurn: 0,
  month: demoMonth,
  calendarType: 'all',
  calendarDay: 'all',
  calendarEntries: [],
  calendarNotice: null,
  recipe: null,
  serials: new Map()
};
const presetText = {
  sirna: '盯住江苏和上海在做小核酸的企业，汇总 CDE 受理、III 期进展和 FDA 警告信，附管线原图。',
  tcm: '关注江苏中药品种保护与经典名方的监管及临床进展。',
  crl: '跟踪江苏药企出海的 FDA 拒批与合规问题。'
};
const sampleQuestions = {
  js_rank: '江苏在 ADC 与小核酸赛道和上海、北京相比位次如何？',
  mech_glp1: '评估 GLP-1 靶点在代谢性肝病中的机制证据强度',
  l3_nimo: '查询尼莫地平片持有人（MAH）与生产企业'
};
const levels = {
  human_verified: '人工核验', licensed_db: '授权数据', official_structured: '官方结构化',
  public_kg: '公开底图', model_or_media_clue: '模型或媒体线索'
};
const checkStatuses = { passed: 'BioCheck 已核', pending: '待核验', flagged: '有差异提醒' };
const relations = { TARGET: '靶点', SPONSOR: '申办方', MEMBER_OF: '所属集团',
  PEER_CLUE: '同靶点线索', MAH: '上市许可持有人', MANUFACTURER: '生产企业',
  BLOCKER: '阻断', INHIBITOR: '抑制', SAME_FACTORY_CLUE: '同厂线索' };

function node(tag, className, ...children) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) element.append(child);
  }
  return element;
}
function button(text, action, css = 'text-button') {
  const element = node('button', css, text);
  element.type = 'button';
  element.addEventListener('click', action);
  return element;
}
function lineIcon(path) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const stroke = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  stroke.setAttribute('d', path);
  svg.append(stroke);
  return svg;
}
function pill(text, tone = 'gray') { return node('span', 'pill pill-' + tone, text); }
function checkBadge(value) { return checkStatuses[value] ? pill(checkStatuses[value], value === 'passed' ? 'fact' : 'gray') : null; }
function nature(value) {
  return value === 'fact' ? pill('确定事实', 'fact')
    : value === 'clue' ? pill('可能相关 · 线索', 'clue') : null;
}
function notice(text, tone = '', action) {
  return node('div', 'notice' + (tone ? ' ' + tone : ''), text, action && button('重试', action),
    String(text).includes('我的 → 配置') && button('前往配置', () => { closeContentPanel(); switchTab('profile'); openSettings(); }));
}
function message(error) { return error.message || '操作失败，请重试。'; }
function selectButton(element) {
  if (!element) return;
  for (const candidate of element.parentElement.querySelectorAll('button')) {
    candidate.classList.toggle('active', candidate === element);
    candidate.setAttribute('aria-pressed', String(candidate === element));
  }
}
function openLayer(id) {
  const layer = $(id);
  layer.inert = false;
  layer.classList.add('open');
  layer.setAttribute('aria-hidden', 'false');
}
function closeLayer(id) {
  const layer = $(id);
  if (layer.contains(document.activeElement)) document.activeElement.blur();
  layer.inert = true;
  layer.classList.remove('open');
  layer.setAttribute('aria-hidden', 'true');
}
// A removed list must stop observing and ignore any response still in flight.
customElements.define('list-tail', class extends HTMLElement {
  connectedCallback() {
    if (!this.load || this.observer) return;
    if (!window.IntersectionObserver) {
      this.replaceChildren(button('加载更多', this.load));
      return;
    }
    let root = this.parentElement;
    while (root && !/auto|scroll/.test(getComputedStyle(root).overflowY)) root = root.parentElement;
    this.observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) this.load();
    }, {root, rootMargin:'0px 0px 180px 0px'});
    this.observer.observe(this);
  }
  disconnectedCallback() {
    this.observer?.disconnect();
    this.observer = null;
  }
});

function listTail(next, fetchPage, render, active = () => true) {
  if (next == null || next === '') return null;
  const tail = node('list-tail', '', '继续下滑加载更多');
  tail.setAttribute('role', 'status');
  const visited = new Set();
  let busy = false, emptyPages = 0;
  tail.load = async () => {
    if (busy || !tail.isConnected || !active()) return;
    busy = true;
    tail.observer?.unobserve(tail);
    tail.textContent = '正在加载…';
    try {
      const page = await fetchPage(next);
      if (!tail.isConnected || !active()) return;
      const rows = list(page.items).flatMap(item => render(item)).filter(Boolean);
      tail.before(...rows);
      visited.add(next);
      next = page.next;
      if (next == null || next === '' || visited.has(next) || (!page.items.length && !page.filtered)) {
        tail.textContent = '已全部加载';
        return;
      }
      busy = false;
      // A changing cursor can still yield only hidden or duplicate rows.
      emptyPages = rows.length ? 0 : emptyPages + 1;
      if (tail.observer && emptyPages < 2) {
        tail.textContent = '继续下滑加载更多';
        tail.observer.observe(tail);
      } else tail.replaceChildren(button('加载更多', tail.load));
    } catch {
      busy = false;
      tail.replaceChildren(button('加载失败，点击重试', tail.load));
    }
  };
  return tail;
}

function pageTail(serial, path, params, next, render, key = 'page', channel = 'content') {
  const signal = readSignal(channel);
  return listTail(next, async value => {
    const {data} = await mobileApi.request(path, {signal, params:{...params, [key]:value}});
    const page = key === 'cursor' ? data.reports : data;
    return {items:page.items, next:page['next_' + key]};
  }, render, () => current(channel, serial));
}

// Only reads belong to a screen. Mutations may need to finish after navigation.
const readControllers = new Map();
function readSignal(channel = 'content') {
  if (!readControllers.has(channel)) readControllers.set(channel, new AbortController());
  return readControllers.get(channel).signal;
}
function nextSerial(channel) {
  const value = (state.serials.get(channel) || 0) + 1;
  state.serials.set(channel, value);
  readControllers.get(channel)?.abort();
  readControllers.delete(channel);
  return value;
}
function current(channel, serial) { return state.serials.get(channel) === serial; }
function overlapStatus(envelope, unknown = '暂未在本体库认准该对象。') {
  if (['partial_coverage', 'summary_unavailable'].includes(envelope.status)) return notice(envelope.coverage_statement || '部分来源尚未覆盖。', 'coverage');
  if (envelope.status === 'unresolved') return notice(unknown);
  if (envelope.status === 'ambiguous') return notice('有多个候选，请选择。');
  if (envelope.status !== 'normal') return notice('当前数据状态暂不可用。', 'coverage');
  return null;
}
function statusHasDetails(envelope) { return ['normal', 'partial_coverage'].includes(envelope.status); }
function fallbackEmpty(envelope, label = '暂无数据。') { return envelope.status === 'normal' ? notice(label) : null; }

function selectNavTab(tab) {
  if (state.tab !== tab) return switchTab(tab);
  $('appBody').scrollTop = 0;
}
function switchTab(tab, board) {
  if (!$('tab-' + tab)) return;
  if (state.tab === 'pulse' && tab !== 'pulse') stopGeneratedFeed();
  if (state.tab === 'calendar' && tab !== 'calendar') stopCalendar();
  if (state.tab === 'topics' && tab !== 'topics') {
    nextSerial('topics');
  }
  closeScopePanel();
  if (tab === 'pulse' && state.tab !== 'pulse') selectFeedColumn();
  state.tab = tab;
  const slot = $('tab-' + tab).querySelector('[data-header-slot]');
  if (slot) slot.append($('headerActions'));
  $('profileSettingsEntry').hidden = tab !== 'profile';
  $('headerTasks').hidden = tab === 'pulse' || tab === 'profile';
  for (const item of document.querySelectorAll('.tab-view')) item.classList.toggle('active', item.id === 'tab-' + tab);
  for (const item of document.querySelectorAll('.nav-item')) {
    const selected = item.id === 'nav-' + tab;
    item.classList.toggle('active', selected);
    if (selected) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  }
  $('pulseTickerBar').style.display = tab === 'pulse' ? 'flex' : 'none';
  $('aiInputDock').style.display = tab === 'ask' ? 'flex' : 'none';
  $('appBody').scrollTop = 0;
  if (tab === 'ask') void resumeAsk();
  if (tab === 'pulse') {
    renderPulse();
    if (showFacultyOnReturn) {
      showFacultyOnReturn = false;
      $('homeSituation').querySelector('.situation-dot[data-board="faculty"]')?.click();
    }
  }
  if (tab === 'topics') renderReports();
  if (tab === 'radar') renderRadar(board);
  if (tab === 'calendar') loadCalendar();
  if (tab === 'profile') renderProfile();
}

function drawAvatar(target, pixels) {
  target.replaceChildren();
  if (!pixels) return;
  const canvas = node('canvas');
  canvas.width = canvas.height = 128;
  const bytes = Uint8ClampedArray.from(atob(pixels), c => c.charCodeAt(0));
  canvas.getContext('2d').putImageData(new ImageData(bytes, 128, 128), 0, 0);
  target.append(canvas);
}

function avatarControls(serial) {
  const preview = node('div','profile-avatar');
  drawAvatar(preview, mobileApi.readLocal(profileKey('avatar'), ''));
  if (!mobileApi.readerTools) return preview;
  const picker = node('input');
  picker.type = 'file';
  picker.accept = 'image/*';
  picker.hidden = true;
  const choose = button('更换头像', () => picker.click());
  const remove = button('恢复默认', () => upload(null));
  async function upload(file) {
    let pixels = '';
    choose.disabled = remove.disabled = true;
    try {
      if (file) {
        if (!file.type.startsWith('image/') || file.size > 10 * 1024 * 1024) throw Error('请选择 10 MB 以内的图片');
        const image = await createImageBitmap(file, {resizeWidth:512, resizeQuality:'high'});
        try {
          const size = Math.min(image.width, image.height);
          const canvas = node('canvas');
          canvas.width = canvas.height = 128;
          const context = canvas.getContext('2d');
          context.drawImage(image, (image.width-size)/2, (image.height-size)/2, size, size, 0, 0, 128, 128);
          const bytes = context.getImageData(0,0,128,128).data;
          let binary = '';
          for (let i=0;i<bytes.length;i+=4096) binary += String.fromCharCode(...bytes.subarray(i,i+4096));
          pixels = btoa(binary);
        } finally { image.close(); }
      }
      if (!current('content', serial)) return;
      await mobileApi.request('/me/avatar', {body:{pixels}});
      if (!current('content', serial)) return;
      mobileApi.writeLocal(profileKey('avatar'), pixels);
      drawAvatar(preview, pixels);
      renderProfile();
      toast('头像已更新');
    } catch (error) { toast(message(error)); }
    finally { choose.disabled = remove.disabled = false; picker.value = ''; }
  }
  picker.onchange = () => { if (picker.files[0]) upload(picker.files[0]); };
  return node('div','avatar-controls',preview,picker,choose,remove);
}

function openTextFeedback(docId = null) {
  readerRoute('feedback:' + docId, () => openTextFeedback(docId));
  const serial = openContentPanel('意见反馈');
  const input = node('textarea','form-field');
  input.maxLength = 1500;
  input.rows = 7;
  input.placeholder = '请描述问题或建议，请勿填写密码等敏感信息';
  input.setAttribute('aria-label','意见或建议');
  const send = button('提交反馈', async () => {
    if (!input.value.trim()) return toast('请填写反馈内容');
    send.disabled = true;
    try {
      await mobileApi.request('/me/feedback',{body:{message:input.value.trim(),doc_id:docId}});
      if (current('content',serial)) { backContentPanel(); toast('反馈已提交'); }
    } catch (error) { toast(message(error)); send.disabled = false; }
  },'primary-btn');
  $('contentBody').append(node('section','card',node('h3','',docId?'文章反馈':'意见或建议'),input,send));
}

let profileRevision = 0;
const MAX_PROFILE_AFFILIATIONS = 20;
const MAX_AFFILIATION_LENGTH = 80;

function researchPreferences() {
  const hint = mobileApi.readLocal(profileKey('researchHint'), '');
  return {user_affiliations:profileAffiliations(), ...(hint ? {user_profile:hint} : {})};
}

function profileAffiliations() {
  return list(mobileApi.readLocal(profileKey('affiliations'), []))
    .map(value => String(value ?? '').trim().replace(/\s+/g, ' '))
    .filter(Boolean).slice(0, MAX_PROFILE_AFFILIATIONS);
}

function parseProfileAffiliations(value) {
  const result = [], seen = new Set();
  for (const line of String(value || '').split(/\r?\n/)) {
    const name = line.trim().replace(/\s+/g, ' ');
    if (!name) continue;
    if (name.length > MAX_AFFILIATION_LENGTH) throw new Error('单个机构名称不能超过 80 个字符。');
    const key = name.toLocaleLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(name);
    if (result.length > MAX_PROFILE_AFFILIATIONS) throw new Error('所属机构最多填写 20 个。');
  }
  return result;
}

async function syncReaderProfile(body) {
  const revision = ++profileRevision;
  const id = mobileApi.accountId;
  const {data} = await mobileApi.request('/me/profile', {body});
  if (revision !== profileRevision || id !== mobileApi.accountId) return;
  if (!body && mobileApi.readerTools) mobileApi.writeLocal(profileKey('avatar'), data.avatar || '');
  mobileApi.writeLocal(profileKey('name'), data.nickname);
  mobileApi.writeLocal(profileKey('searches'), data.searches);
  if (Array.isArray(data.affiliations)) mobileApi.writeLocal(profileKey('affiliations'), data.affiliations);
  else if (body?.affiliations) mobileApi.writeLocal(profileKey('affiliations'), body.affiliations);
  renderProfile();
}

function renderProfile() {
  $('feedbackEntry').hidden = !mobileApi.readerTools;
  drawAvatar(document.querySelector('#tab-profile .profile-avatar'), mobileApi.readerTools && mobileApi.readLocal(profileKey('avatar'), ''));
  $('myLikes').hidden = !mobileApi.readerActions;
  $('appVersionLabel').textContent = window.AndroidMobile?.versionName ? '当前版本 ' + AndroidMobile.versionName() : '安卓客户端版本更新';
  $('profileName').textContent = mobileApi.connected ? mobileApi.readLocal(profileKey('name'), '') || mobileApi.account || '当前账号' : mobileApi.demo ? '演示体验' : '未登录';
  $('profileStatus').textContent = mobileApi.connected ? '个人账号' : mobileApi.demo ? '当前内容为演示样例' : '前往配置登录后查看个人内容';
  const affiliations = profileAffiliations();
  const summary = $('profileAffiliationsSummary');
  summary.hidden = !affiliations.length;
  summary.textContent = affiliations.join(' · ');
  setupHomeSituation();
}

function profileKey(name) {
  return 'profile.' + (mobileApi.accountId || (mobileApi.demo ? 'demo' : 'guest')) + '.' + name;
}

function openProfileEditor() {
  if (!mobileApi.connected) { openSettings(); return; }
  const serial = openContentPanel('编辑资料');
  const input = node('input', 'form-field');
  input.id = 'profileDisplayName';
  input.maxLength = 30;
  input.value = mobileApi.readLocal(profileKey('name'), '');
  input.placeholder = mobileApi.account || '当前账号';
  const label = node('label', 'form-label', '显示昵称');
  label.htmlFor = input.id;
  const affiliationsInput = node('textarea', 'form-field');
  affiliationsInput.id = 'profileAffiliations';
  affiliationsInput.rows = 3;
  affiliationsInput.maxLength = 1000;
  affiliationsInput.placeholder = '每行一个机构，例如：\n中国药科大学\nXX医药有限公司';
  affiliationsInput.value = profileAffiliations().join('\n');
  const affiliationsLabel = node('label', 'form-label', '所属机构（选填）');
  affiliationsLabel.htmlFor = affiliationsInput.id;
  const hint = node('textarea','form-field');
  hint.id = 'profileResearchHint';
  hint.rows = 2;
  hint.maxLength = 200;
  hint.placeholder = '例如，优先关注临床证据和研究局限';
  hint.value = mobileApi.readLocal(profileKey('researchHint'), '');
  const hintLabel = node('label','form-label','研究偏好（选填）');
  hintLabel.htmlFor = hint.id;
  $('contentBody').replaceChildren(node('section', 'card profile-editor',
    avatarControls(serial), node('strong','', $('profileName').textContent), node('small','','个人账号')), label, input, node('p', 'inline-status', mobileApi.readerActions ? '昵称随账号同步。' : '昵称仅保存在本机。'),
    affiliationsLabel, affiliationsInput, node('p','inline-status','可填写高校、任职单位或兼职公司多个机构，每行一个；仅用于理解你的阅读背景。'),
    hintLabel, hint, node('p','inline-status','最多 200 字，保存在本机，提问和定制专题时随请求发送。'),
    button('保存', async event => {
      let affiliations;
      try { affiliations = parseProfileAffiliations(affiliationsInput.value); }
      catch (error) { toast(message(error)); affiliationsInput.focus(); return; }
      const nickname = input.value.trim();
      const save = event.currentTarget;
      save.disabled = true;
      try {
        mobileApi.writeLocal(profileKey('name'), nickname);
        mobileApi.writeLocal(profileKey('affiliations'), affiliations);
        if (mobileApi.readerActions) await syncReaderProfile({nickname, affiliations});
        if (!current('content', serial)) return;
        mobileApi.writeLocal(profileKey('researchHint'), hint.value.trim());
        renderProfile();
        showFacultyOnReturn = facultyEntryNames.has(nickname);
        closeContentPanel(); toast('已保存');
      } catch (error) { toast(message(error)); }
      finally { save.disabled = false; }
    }, 'primary-btn'));
}

function openAccountSecurity() {
  if (!mobileApi.connected) return openSettings();
  const serial = openContentPanel('账号与安全');
  $('contentBody').append(node('section', 'card account-details',
    node('strong', '', mobileApi.account), node('p', '', mobileApi.campusActive ? '校园账号' : '个人账号')),
    button('退出登录', async event => {
      if (mobileApi.campusActive) return logoutCampus();
      event.currentTarget.disabled = true;
      const account = mobileApi.accountId;
      if (mobileApi.readerTools) {
        try { await mobileApi.request('/me/logout', {body:{}}); }
        catch (_) { toast('本机已退出，服务端会话注销未确认'); }
      }
      if (account !== mobileApi.accountId) return;
      mobileApi.disconnect();
      refreshConnection('profile');
    }, 'primary-btn'));
  if (!mobileApi.readerTools) return;
  const devices = node('section','card device-list',notice('加载登录设备…'));
  $('contentBody').append(devices);
  async function refresh() {
    try {
      const {data} = await mobileApi.request('/me/devices');
      if (!current('content', serial)) return;
      devices.replaceChildren(node('h3','','登录设备'), ...data.items.map(item => {
        const revoke = button('下线', async () => {
          if (revoke.dataset.confirm !== 'yes') {
            revoke.dataset.confirm = 'yes'; revoke.textContent = '确认下线'; return;
          }
          revoke.disabled = true;
          try {
            await mobileApi.request('/me/devices/' + encodeURIComponent(item.id) + '/revoke', {body:{}});
            if (current('content',serial)) await refresh();
          } catch (error) { toast(message(error)); revoke.disabled = false; }
        });
        return node('div','device-row',node('div','',node('strong','',item.current?'当前设备':'其他设备'),
          node('p','inline-status','登录于 ' + readerTime(item.created_at))), !item.current && revoke);
      }));
    } catch (error) { devices.replaceChildren(notice(message(error), '', refresh)); }
  }
  refresh();
}

// Match the displayed nickname even when the login response predates a profile edit.
const facultyEntryNames = new Set(['郝海平', '孙春萌', '钱海']);
function showFacultyEntry() {
  if (!mobileApi.connected) return false;
  const nickname = mobileApi.readLocal(profileKey('name'), null);
  if (nickname == null && mobileApi.facultyAccess) return true;
  const displayName = String(nickname || '').trim() || String(mobileApi.account || '').trim();
  return facultyEntryNames.has(displayName);
}

let situationTimer, showFacultyOnReturn = false;
function setupHomeSituation() {
  const root = $('homeSituation');
  const facultyVisible = showFacultyEntry();
  if (root.dataset.facultyVisible === String(facultyVisible)) return;
  root.dataset.facultyVisible = String(facultyVisible);
  clearInterval(situationTimer);
  const topics = [
    ['cn1', '中国创新药获批', '创新版图 · 研发动态'],
    ['cn2', '中国2类药品获批', '改良创新 · 获批动态'],
    ['combo', '复方药物全景', '成分组合 · 研发全景'],
    ['fda', 'FDA新药审评', '审评进展 · 全球视野']
  ];
  if (facultyVisible) topics.push(['faculty', '教师教学科研全景', '教学工作量 · 成果与经费']);
  const track = node('div', 'situation-track', ...topics.map(([id, title, description], index) => {
    const faculty = id === 'faculty';
    const card = button('', faculty ? openFaculty : () => switchTab('radar', id), 'situation-banner');
    const photo = node('span', 'situation-photo');
    if (faculty) photo.classList.add('faculty-art');
    else photo.style.backgroundImage = `url(home-situation-${index + 1}.webp)`;
    photo.setAttribute('aria-hidden', 'true');
    card.append(photo, node('span', 'situation-banner-copy', node('strong', '', index ? title : '中国创新药'),
      node('span', '', description), node('b', '', '查看全景 →')));
    return card;
  }));
  let index = 0, lastTouch = 0;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  function move(position) {
    track.scrollTo({ left: track.children[position].offsetLeft - track.children[0].offsetLeft,
      behavior: reduced.matches ? 'instant' : 'smooth' });
  }
  const dots = topics.map(([id, title], position) => {
    const control = button('', () => { lastTouch = Date.now(); move(position); }, 'situation-dot');
    control.dataset.board = id;
    control.setAttribute('aria-label', title);
    control.setAttribute('aria-pressed', String(position === 0));
    return control;
  });
  root.replaceChildren(track, node('div', 'situation-dots', ...dots));
  track.addEventListener('scroll', () => {
    const width = track.children[1].offsetLeft - track.children[0].offsetLeft;
    if (!width) return;
    index = Math.max(0, Math.min(topics.length - 1, Math.round(track.scrollLeft / width)));
    dots.forEach((dot, position) => dot.setAttribute('aria-pressed', String(position === index)));
  }, { passive: true });
  track.addEventListener('touchstart', () => { lastTouch = Date.now(); }, { passive: true });
  situationTimer = setInterval(() => {
    if (state.tab === 'pulse' && !document.hidden && !reduced.matches && !root.contains(document.activeElement)
        && !document.querySelector('.overlay-page.open') && Date.now() - lastTouch > 6500) move((index + 1) % topics.length);
  }, 6500);
}

let pulseRefreshing = false;
async function refreshPulse() {
  if (pulseRefreshing || state.tab !== 'pulse') return;
  pulseRefreshing = true;
  const status = $('pullRefreshStatus');
  $('pulseRefresh').disabled = true;
  status.hidden = false;
  status.textContent = '正在刷新…';
  try { await renderPulse(); }
  finally { pulseRefreshing = false; $('pulseRefresh').disabled = false; status.hidden = true; }
}

function setupPullRefresh() {
  const scroll = $('appBody'), status = $('pullRefreshStatus');
  let origin, distance = 0;
  scroll.addEventListener('touchstart', event => {
    origin = state.tab === 'pulse' && !pulseRefreshing && scroll.scrollTop <= 0 && event.touches.length === 1
      ? { x: event.touches[0].clientX, y: event.touches[0].clientY } : null;
    distance = 0;
  }, { passive: true });
  scroll.addEventListener('touchmove', event => {
    if (!origin || event.touches.length !== 1) return;
    const point = event.touches[0], dy = point.clientY - origin.y;
    if (Math.abs(point.clientX - origin.x) > Math.abs(dy) || dy < 0) { origin = null; distance = 0; status.hidden = true; return; }
    if (scroll.scrollTop > 0 || dy < 12) return;
    if (event.cancelable) event.preventDefault();
    distance = dy;
    status.hidden = false;
    status.textContent = dy >= 58 ? '松开立即刷新' : '下拉刷新';
  }, { passive: false });
  const finish = event => {
    if (event.type === 'touchend' && origin && distance >= 58) void refreshPulse();
    else if (!pulseRefreshing) status.hidden = true;
    origin = null; distance = 0;
  };
  scroll.addEventListener('touchend', finish, { passive: true });
  scroll.addEventListener('touchcancel', finish, { passive: true });
}

function openTaskEntry() {
  if (mobileApi.canGenerate) return openContentJobs();
  openContentPanel('任务记录');
  $('contentBody').replaceChildren(notice(mobileApi.demo ? '演示模式不执行生成任务。请在我的 → 配置中连接服务器。' : '请在我的 → 配置中登录后查看任务。'));
}

function openNotificationEntry() {
  if (mobileApi.connected && mobileApi.contentBackend) return openNotifications();
  openContentPanel('通知');
  $('contentBody').replaceChildren(notice(mobileApi.demo ? '演示模式没有个人通知。请在我的 → 配置中连接服务器。' : '请在我的 → 配置中登录后查看通知。'));
}

function openUsageGuide() {
  openContentPanel('使用说明');
  const sections = [
    ['快讯和专题怎么选？', '快讯：阅读平台整理的近期动态，快速了解发生了什么。', '专题：保存一组研究问题，比较和解释多条资料，同一专题可以积累多篇报告。'],
    ['阅读推荐专题', '进入专题 → 推荐专题，点击标题或“阅读专题”，直接打开已经生成的报告，无需订阅或再生成。'],
    ['定制专题', '点击“＋ 定制专题”，填写想研究的问题，再点“提交生成”。名称、补充要求和资料时间范围都可以不填。', '提交后自动进入“我的专题”。同一张卡片显示排队或生成状态；完成后点击“阅读专题”。失败时需求会保留，可点击“重试生成”。'],
    ['浏览快讯', '快讯由平台统一发布。默认展示所有栏目，点击栏目可以筛选，再点一次取消筛选。按主题浏览时可关注主题，接收新文章提醒。'],
    ['专题定时生成', '专题的计划在“历史报告与设置”中管理。关闭计划后，已提交的任务会继续处理。'],
    ['公开推荐与个人阅读', '自己的专题生成后即可阅读。“公开状态”表示该报告是否进入平台推荐。', '普通账号的内容经管理员审核后公开。发布白名单内的账号按已配置的内容类型自动审核。'],
    ['进度和完成通知', '主页面右上角的清单图标是任务记录，铃铛是通知。铃铛红点表示有未读消息。', '提交成功后可以先浏览，任务会在后台继续。生成完成后在 App 内提醒，点击通知可查看结果。', '关闭 App 后不会发送手机通知栏推送；重新登录同一账号仍可查看未读通知。任务失败原因请到任务记录查看。'],
    ['阅读与导出', '阅读文章时可查看参考来源。专题报告出现导出按钮时，导出文件保存在手机的下载目录。'],
    ['资料不足怎么办？', '先检查任务记录中的原因，核对对象名称和日期范围，必要时缩小问题或扩大查询日期。没有查到不代表没有发生。'],
    ['账号与数据说明', '我的 → 配置：切换校园账号或 BioRadar 账号。', '我的 → 数据说明：查看当前来源及覆盖范围。']
  ];
  $('contentBody').replaceChildren(...sections.map(([title, ...paragraphs]) => node('section', 'card usage-section',
    node('h3', '', title), ...paragraphs.map(text => node('p', '', text)))));
}

function renderScopeLabel() {
  const labels = { GLOBAL: '全球视野', CN: '全国格局', '320000': '江苏动态', YRD: '长三角对标',
    GBA: '粤港澳', BTH: '京津冀' };
  const space = list(state.scopeOptions?.space_scopes).find(item => item.code === state.scope.space_code)?.label
    || labels[state.scope.space_code] || '战略视域';
  $('scopeLabel').textContent = space;
  const park = state.scope.space_code === '320000' && state.scope.park_name !== '全省' ? state.scope.park_name + ' · ' : '';
  $('digestScopeTag').textContent = space + ' · ' + park + (state.scope.group_mode === 'group' ? '集团口径' : '单法人口径');
}
async function toggleScopePanel() {
  if ($('scopeBackdrop').classList.contains('open')) return closeScopePanel();
  state.draft = { ...state.scope };
  openLayer('scopeBackdrop');
  $('scopeArrow').textContent = '▴';
  const target = $('spacePills');
  target.replaceChildren(notice('加载视域选项…'));
  $('parkPills').replaceChildren();
  $('poolPills').replaceChildren();
  const serial = nextSerial('scope');
  try {
    const response = await mobileApi.request('/scope/options');
    if (!state.draft || !current('scope', serial)) return;
    state.scopeOptions = response.data;
    renderScopeOptions();
  } catch (error) {
    if (current('scope', serial)) target.replaceChildren(notice(message(error), '', () => {
      closeScopePanel();
      toggleScopePanel();
    }));
  }
}
function closeScopePanel() {
  closeLayer('scopeBackdrop');
  $('scopeArrow').textContent = '▾';
  state.draft = null;
  nextSerial('scope');
}
function renderScopeOptions() {
  if (!state.draft) return;
  const { space_scopes, jiangsu_sub_parks, monitoring_pools } = state.scopeOptions || {};
  const choose = (key, val) => {
    state.draft[key] = val;
    if (key === 'space_code' && val !== '320000') state.draft.park_name = '全省';
    renderScopeOptions();
  };
  $('spacePills').replaceChildren(...list(space_scopes).map(item => button(item.label,
    () => choose('space_code', item.code), 'scope-pill' + (item.code === state.draft.space_code ? ' active' : ''))));
  $('parkPills').replaceChildren(...list(jiangsu_sub_parks).map(name => {
    const item = button(name, () => choose('park_name', name), 'scope-pill' + (name === state.draft.park_name ? ' teal-active' : ''));
    item.disabled = state.draft.space_code !== '320000';
    return item;
  }));
  $('poolPills').replaceChildren(...list(monitoring_pools).map(pool => {
    const item = button('', () => choose('pool_id', pool.pool_id),
      'scope-pool-card' + (pool.pool_id === state.draft.pool_id ? ' active' : ''));
    item.append(node('div', 'scope-pool-name', pool.label), node('div', 'scope-pool-sub', pool.subtitle));
    return item;
  }));
  selectButton($(state.draft.group_mode === 'group' ? 'groupOnBtn' : 'groupOffBtn'));
}
function setGroupMode(label) {
  if (!state.draft) return;
  state.draft.group_mode = label === '集团口径' ? 'group' : 'legal_entity';
  renderScopeOptions();
}
function resetScope() { state.draft = { ...fallbackScope }; renderScopeOptions(); }
function applyScope() {
  if (!state.draft) return;
  try { mobileApi.writeLocal('scope', state.draft); }
  catch (error) { toast(message(error)); }
  state.scope = { ...state.draft };
  closeScopePanel();
  renderScopeLabel();
  renderPulse();
}

function topicStrip(id, topics) {
  const items = list(topics).map((topic, index) => {
    const item = button('', () => selectTopic(topic.topic_id), 'quick-item');
    item.append(node('div', 'quick-icon' + (index % 2 ? ' teal' : ''), topic.icon || '✦'),
      node('span', 'quick-label', topic.label));
    item.setAttribute('aria-label', topic.label || '专题');
    return item;
  });
  const add = button('', () => openMcpBuilder(), 'quick-item');
  add.append(node('div', 'quick-icon dashed', '+'), node('span', 'quick-label', '定制专题'));
  $(id).replaceChildren(...items, add);
}
function filterPulse(category, element) {
  if (mobileApi.contentBackend) { selectFeedColumn(); }
  state.pulseCategory = category;
  selectButton(element);
  renderPulse();
}
function filterTopic(track, element) {
  state.pulseTrack = track;
  selectButton(element);
  renderPulse();
}
function showAlerts() {
  if (state.tab !== 'pulse') switchTab('pulse');
  const element = $('pulseSubTabs').querySelectorAll('button')[2];
  filterPulse('reg', element);
}
function signalRow(signal) {
  const open = signal.object_id ? () => openObjectPage(signal.object_id) : () => openProvenance(signal.version_id);
  const title = button(signal.title, open, 'signal-text text-button signal-title-link');
  const factMeta = node('div', 'signal-meta', nature(signal.result_nature), checkBadge(signal.biocheck_status),
    signal.source_tier && pill(levels[signal.source_tier] || signal.source_tier),
    signal.version_id && button('看原件 ›', () => openProvenance(signal.version_id)));
  const clues = list(signal.cross_domain_clues).map(item => node('div', 'signal-ripple', '可能相关 · ' + (item.summary || '待核对')));
  const row = node('article', 'signal-row',
    node('div', Number(signal.rank) <= 3 ? 'signal-num top3' : 'signal-num', String(signal.rank || '').padStart(2, '0')),
    node('div', 'signal-content', title, factMeta,
      node('div', 'inline-status', [signal.company_group, signal.disclosed_date_cst, signal.late_arrival_note].filter(Boolean).join(' · ')), clues));
  row.addEventListener('click', event => { if (!event.target.closest('button, a')) open(); });
  return row;
}
async function renderPulse() {
  if (mobileApi.contentBackend) return renderGeneratedFeed();
  const serial = nextSerial('pulse');
  const target = $('pulseSignalList');
  target.replaceChildren(notice('加载快讯…'));
  $('pulseTickerBar').replaceChildren();
  topicStrip('homeQuickTopics', []);
  try {
    const pageSize = 20;
    const filters = {...state.scope, category:state.pulseCategory, track:state.pulseTrack, page_size:pageSize};
    const response = await mobileApi.request('/pulse', {params:{...filters, page:1}});
    if (!current('pulse', serial)) return;
    const data = response.data || {};
    const signals = list(data.important_signals);
    topicStrip('homeQuickTopics', data.pinned_topics);
    target.replaceChildren(...[overlapStatus(response), ...signals.map(signalRow),
      !signals.length && fallbackEmpty(response, '该筛选下暂无重要事件。')].filter(Boolean));
    if (Number(response.total) > pageSize) {
      target.append(listTail(2, async page => {
        const result = await mobileApi.request('/pulse', {params:{...filters, page}});
        return {items:result.data.important_signals, next:page * pageSize < result.total ? page + 1 : null};
      }, signalRow, () => current('pulse', serial)));
    }
    const ticker = [['本月新受理', 'monthly_new_acceptances', 'radar'], ['出海动态', 'overseas_moves', 'topics'],
      ['监管预警', 'regulatory_alerts', 'pulse']];
    $('pulseTickerBar').replaceChildren(...ticker.map(([label, key, tab]) => button(
      label + ' ' + (data.telemetry_bar?.[key] ?? '—'), tab === 'pulse' ? showAlerts : () => switchTab(tab),
      'ticker-item text-button')));
  } catch (error) {
    if (current('pulse', serial)) target.replaceChildren(notice(message(error), '', renderPulse));
  }
}

function selectTopic(id) {
  state.topic = id;
  switchTab('topics');
}

function reportCard(report) {
  const detail = node('div', 'report-left', node('div', 'report-title', report.title),
    node('div', 'report-desc', report.lead || report.summary),
    node('div', 'report-foot', list(report.badges).map(label => pill(label, 'teal')), !mobileApi.contentBackend && checkBadge(report.biocheck_status),
      node('span', '', readerTime(report.published_at))));
  const handle = report.cover_media?.handle || report.cover_media_sha256;
  const thumb = handle && Object.assign(node('article-cover', 'report-thumb'), {handle,caption:'研报配图'});
  const card = node('article', 'card report-card', detail, thumb);
  if (report.content_available || report.doc_type === 'report' || report.kind === 'topic_report') {
    detail.append(button('阅读正文', () => openGeneratedArticle(report.doc_id || report.id || report.report_id, true)));
  }
  if (report.version_id) {
    detail.append(button('查看引用原件 ›', () => openProvenance(report.version_id)));
  }
  return card;
}
function renderReports() {
  return mobileApi.contentBackend ? renderReaderTopics() : legacyRenderReports();
}
async function legacyRenderReports() {
  const serial = nextSerial('topics');
  const target = $('reportList');
  target.replaceChildren(notice('加载专题…'));
  const topicId = state.topic;
  const limit = 8;
  try {
    const response = await mobileApi.request('/topics', {
      params: { ...state.scope, ...(topicId ? { topic_id: topicId } : {}) }
    });
    if (!current('topics', serial)) return;
    const data = response.data || {};
    const topics = list(data.live_topics);
    if (!topicId) {
      const paged = Object.prototype.hasOwnProperty.call(data, 'next_offset');
      const entries = paged ? topics : topics.slice(0, limit);
      const next = paged ? data.next_offset : topics.length > limit ? limit : null;
      const recommended = paged ? data.recommended_report : list(data.reports)[0];
      const suggested = !recommended && entries.find(topic => topic.source === 'platform');
      const topicRow = topic => button(topic.label, () => selectTopic(topic.topic_id), 'topic-directory-item');
      target.replaceChildren(...[
        recommended && node('section', 'topic-recommendation', node('h2', '', '推荐阅读'), reportCard(recommended)),
        suggested && node('section', 'topic-recommendation', node('h2', '', '推荐专题'),
          button(suggested.label, () => selectTopic(suggested.topic_id), 'topic-directory-item'),
          notice('首篇报告发布后可在此阅读。')),
        node('h2', 'topic-directory-heading', '全部专题'),
        overlapStatus(response),
        ...entries.map(topicRow),
        !entries.length && fallbackEmpty(response, '暂无专题。'),
        listTail(next, async offset => {
          if (!paged) return {items:topics.slice(offset,offset+limit), next:offset+limit < topics.length ? offset+limit : null};
          const {data} = await mobileApi.request('/topics',{params:{...state.scope,offset,limit}});
          return {items:data.live_topics,next:data.next_offset};
        }, topicRow, () => current('topics',serial))
      ].filter(Boolean));
      return;
    }
    const selected = topics.find(topic => topic.topic_id === topicId);
    const reports = list(data.reports);
    target.replaceChildren(...[
      node('div', 'form-row content-actions', button('← 全部专题', () => selectTopic(''))),
      node('h2', 'topic-directory-heading', selected?.label || '专题'),
      overlapStatus(response),
      selected?.source === 'user' && node('p', 'inline-status', topicScheduleLabel(selected.schedule)),
      selected?.origin_topic_id && button('查看来源主题的已有内容', () => openLibraryTopic(selected.origin_topic_id)),
      ...reports.map(reportCard),
      !reports.length && fallbackEmpty(response, '该专题暂无可阅读的报告。')
    ].filter(Boolean));
  } catch (error) {
    if (current('topics', serial)) target.replaceChildren(notice(message(error), '', renderReports));
  }
}

function openMcpBuilder(prompt) {
  closeScopePanel();
  resetRecipe();
  $('mcpPromptInput').value = prompt || presetText.sirna;
  openLayer('mcpBuilderOverlay');
}
function closeMcpBuilder() { closeLayer('mcpBuilderOverlay'); resetRecipe(); }
let recipeReads = null;
function resetRecipe() {
  recipeReads?.abort();
  recipeReads = null;
  nextSerial('recipe');
  state.recipe = null;
  $('topicName').value = '';
  $('topicCreateStatus').textContent = '';
  $('mcpRecipeBox').replaceChildren();
  $('mcpPreviewText').textContent = '请先生成配方预览。';
  $('createTopicButton').disabled = true;
  $('compileButton').disabled = false;
  $('compileButton').classList.remove('is-working');
  $('mcpPreviewText').classList.remove('is-working');
}
function loadMcpPreset(key, element) {
  resetRecipe();
  $('mcpPromptInput').value = presetText[key];
  selectButton(element);
}
async function compileTopic() {
  const prompt = $('mcpPromptInput').value.trim();
  if (!prompt) { $('topicCreateStatus').textContent = '请先输入专题需求。'; return; }
  resetRecipe();
  recipeReads = new AbortController();
  const {signal} = recipeReads;
  $('compileButton').disabled = true;
  $('compileButton').classList.add('is-working');
  $('mcpPreviewText').classList.add('is-working');
  $('mcpPreviewText').textContent = '正在生成预览…';
  try {
    const response = await mobileApi.request('/topics/mcp-compile', { body: { prompt }, signal });
    const recipe = response.data?.job_id
      ? (await waitForContentJob(response.data.job_id, signal, text => { $('mcpPreviewText').textContent = text; }))?.result
      : response.data;
    if (signal.aborted) return;
    if (!recipe?.recipe_id) throw new Error(response.message || '没有生成有效的配方。');
    renderRecipePreview(recipe, prompt, response);
  } catch (error) {
    if (!signal.aborted) $('mcpPreviewText').textContent = message(error);
  } finally {
    if (!signal.aborted) {
      recipeReads = null;
      $('compileButton').disabled = false;
      $('compileButton').classList.remove('is-working');
      $('mcpPreviewText').classList.remove('is-working');
    }
  }
}
function renderRecipePreview(recipe, prompt, response) {
  state.recipe = {id:recipe.recipe_id, prompt};
  $('topicName').value = recipe.suggested_topic_name || '';
  const tools = mobileApi.contentBackend ? list(recipe.recipe?.questions).map(question =>
    node('div', 'recipe-item', question)) : list(recipe.mcp_tools).map(tool =>
    node('div', 'recipe-item', node('span', 'recipe-tag', tool.slot), node('span', '', tool.readable || tool.tool)));
  $('mcpRecipeBox').replaceChildren(...tools);
  const preview = recipe.dry_run_preview || {};
  $('mcpPreviewText').textContent = preview.status === 'normal'
    ? (preview.matched_cards != null ? '已找到相关资料，可以保存专题并开始撰写。'
      : '匹配动态 ' + (preview.matched_events_90d ?? '—') + ' 条，原图 ' + (preview.matched_media_charts ?? '—') + ' 张。')
    : mobileApi.contentBackend ? '已形成研究提纲，部分问题的资料仍需补充。'
      : preview.coverage_statement || response.coverage_statement || '试跑结果暂不可用。';
  $('createTopicButton').disabled = !statusHasDetails(response);
}

async function commitNewTopic() {
  const label = $('topicName').value.trim();
  if (!state.recipe || state.recipe.prompt !== $('mcpPromptInput').value.trim()) {
    $('topicCreateStatus').textContent = '请为当前输入重新生成配方。'; return;
  }
  if (!label) { $('topicCreateStatus').textContent = '请输入专题名称。'; return; }
  const serial = nextSerial('recipe');
  $('createTopicButton').disabled = true;
  $('topicCreateStatus').textContent = '正在保存…';
  try {
    const response = await mobileApi.request('/topics/mcp-create', { body: {
      recipe_id: state.recipe.id, topic_name: label, pin_to_home: $('pinTopic').checked
    } });
    if (!current('recipe', serial)) return;
    if (!response.data?.topic?.topic_id) throw new Error(response.message || '服务未返回已保存的专题。');
    closeMcpBuilder();
    selectTopic(response.data.topic.topic_id);
    toast('专题已保存');
  } catch (error) {
    if (current('recipe', serial)) {
      $('topicCreateStatus').textContent = message(error);
      $('createTopicButton').disabled = false;
    }
  }
}

function cardSection(title, items, tag) {
  return node('section', 'card sec-card', node('div', 'sec-head',
    node('span', 'sec-title', title), tag && node('span', 'sec-tag', tag)), items);
}
function renderRadar(board) {
  return BioDashboard.mount($('radarDashboard'), board);
}

function localMonth() {
  const now = new Date();
  return now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0');
}
function showToday() {
  const date = new Date();
  state.month = localMonth();
  state.calendarDay = state.month + '-' + String(date.getDate()).padStart(2, '0');
  loadCalendar();
}
function moveMonth(delta) {
  const [year, month] = state.month.split('-').map(Number);
  const date = new Date(year, month - 1 + delta, 1);
  state.month = date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0');
  state.calendarDay = 'all';
  loadCalendar();
}
const calendarFilter = choiceButton('筛选日历', [
  ['all','本月全部'], ['trial','临床节点'], ['patent','美专利到期'],
  ['reg','审评节点'], ['tcm','中药保护'], ['js','江苏动态']
], state.calendarType);
calendarFilter.id = 'calendarFilter';
calendarFilter.onchange = () => filterCal(calendarFilter.value);
$('calendarFilterSlot').replaceWith(calendarFilter);

function filterCal(category) {
  state.calendarType = category;
  state.calendarDay = 'all';
  loadCalendar();
}
let calendarController;
function stopCalendar() {
  calendarController?.abort();
  calendarController = null;
  clearTimeout(originalScrollTimer);
  inspectingOriginals = false;
  visibleOriginals.clear();
  state.calendarEntries = [];
  state.calendarNotice = null;
  calendarOriginals.clear();
  $('calList').replaceChildren();
}
async function loadCalendar() {
  stopCalendar();
  calendarController = new AbortController();
  const {signal} = calendarController;
  const month = state.month;
  $('calendarMonth').textContent = month.replace('-', '年') + '月';
  $('weekStrip').replaceChildren();
  const target = $('calList');
  target.replaceChildren(notice('加载日历…'));
  try {
    const category = state.calendarType;
    const response = await mobileApi.request('/calendar', { signal, params: {
      ...state.scope, month, type: category, include_follows: mobileApi.calendarFollows,
      space_code: category === 'js' ? '320000' : state.scope.space_code
    } });
    if (signal.aborted) return;
    state.calendarNotice = response;
    const earliest = response.data?.earliest_month;
    $('calendarPrevious').disabled = Boolean(earliest && month <= earliest);
    state.calendarEntries = list(response.data?.milestones).filter(item => typeof item.date === 'string'
      && item.date.startsWith(month + '-'));
    renderCalendar();
  } catch (error) {
    if (!signal.aborted) target.replaceChildren(notice(message(error), '', loadCalendar));
  }
}
function renderCalendar() {
  const entries = state.calendarEntries;
  const [year, month] = state.month.split('-').map(Number);
  const first = (new Date(year, month - 1, 1).getDay() + 6) % 7;
  const count = new Date(year, month, 0).getDate();
  const dates = new Set(entries.filter(entry => entry.date_precision !== 'estimated_month').map(entry => entry.date));
  const grid = $('weekStrip');
  grid.replaceChildren(...Array.from('一二三四五六日', label => node('span', 'day-wk', label)));
  for (let i = 0; i < first; i++) grid.append(node('span'));
  for (let day = 1; day <= count; day++) {
    const date = state.month + '-' + String(day).padStart(2, '0');
    const active = state.calendarDay === date;
    const cell = button(String(day), () => {
      state.calendarDay = active ? 'all' : date;
      renderCalendar();
    }, 'day-cell' + (active ? ' active' : ''));
    cell.setAttribute('aria-label', date + (dates.has(date) ? ' 有事件' : ''));
    cell.setAttribute('aria-pressed', String(active));
    if (dates.has(date)) cell.append(node('span', 'day-dot has'));
    grid.append(cell);
  }
  const filtered = entries.filter(item => state.calendarDay === 'all' || (item.date === state.calendarDay && item.date_precision !== 'estimated_month'));
  const response = state.calendarNotice;
  const warning = overlapStatus(response);
  const date = state.calendarDay;
  const dayLabel = date === 'all' ? '本月全部' : date + '（周' + '日一二三四五六'[new Date(date + 'T12:00:00').getDay()] + '）';
  $('calList').replaceChildren(...[warning && node('details','calendar-warning',
    node('summary','','仅展示本次已取回的部分节点，点击查看详情。'), warning),
    node('div','cal-heading', date === 'all' ? node('strong','',dayLabel) :
      button(dayLabel, () => { state.calendarDay = 'all'; renderCalendar(); }),
      node('span','', '共 ' + filtered.length + ' 个节点')),
    ...filtered.slice(0, 30).map(milestoneCard),
    !filtered.length && fallbackEmpty(response, '当前日期范围没有匹配的节点。')].filter(Boolean));
  if (filtered.length > 30) {
    $('calList').append(listTail(30, offset => ({
      items:filtered.slice(offset, offset+30), next:offset+30 < filtered.length ? offset+30 : null
    }), milestoneCard));
  }
}
// The upstream inspection API accepts at most five versions. Share the current
// month's results between visible rows and their detail views.
const calendarOriginals = new Map();
const visibleOriginals = new Set();
let inspectingOriginals = false;
let originalScrollTimer;
const originalObserver = new IntersectionObserver(changes => {
  for (const {target, isIntersecting} of changes) {
    if (isIntersecting && target.isConnected) {
      target.render();
      visibleOriginals.add(target);
    } else visibleOriginals.delete(target);
  }
  clearTimeout(originalScrollTimer);
  originalScrollTimer = setTimeout(inspectCalendarOriginals, 120);
}, {rootMargin:'120px'});

async function inspectCalendarOriginals() {
  if (!calendarController || inspectingOriginals || !mobileApi.connected || !state.calendarEntries.length) return;
  const {signal} = calendarController;
  const ids = new Set();
  for (const slot of visibleOriginals) {
    if (!calendarOriginals.has(slot.version)) ids.add(slot.version);
    if (ids.size === 5) break;
  }
  if (!ids.size) return;
  inspectingOriginals = true;
  try {
    const {data} = await mobileApi.request('/calendar/originals', {
      signal, body:{month:state.month, version_ids:[...ids]}
    });
    if (signal.aborted) return;
    for (const id of ids) {
      const record = list(data?.items).find(row => row.version_id === id);
      calendarOriginals.set(id, record || (list(data?.missing).includes(id) ? null : 'retry'));
    }
  } catch {
    if (!signal.aborted) {
      for (const id of ids) calendarOriginals.set(id, 'retry');
    }
  } finally {
    if (!signal.aborted) {
      inspectingOriginals = false;
      for (const slot of visibleOriginals) slot.render();
      inspectCalendarOriginals();
    }
  }
}

customElements.define('calendar-original', class extends HTMLElement {
  connectedCallback() {
    this.render();
    originalObserver.observe(this);
  }
  disconnectedCallback() {
    originalObserver.unobserve(this);
    visibleOriginals.delete(this);
  }
  render() {
    const original = calendarOriginals.get(this.version);
    if (this.last === original) return;
    this.last = original;
    this.replaceChildren();
    if (original === 'retry') {
      this.append(button('重试原件', () => {
        calendarOriginals.delete(this.version);
        this.render();
        inspectCalendarOriginals();
      }));
    } else if (original) {
      this.append(button(this.label, () => openProvenance(this.version, null, original)));
    }
  }
});

function calendarOriginal(item, label) {
  if (!item.version_id) return null;
  if (!mobileApi.connected) return button(label, () => openProvenance(item.version_id));
  return Object.assign(node('calendar-original'), {version:item.version_id, label});
}

function milestoneCard(item) {
  const key = profileKey('milestones');
  const local = () => list(mobileApi.readLocal(key, []));
  let reminder = mobileApi.calendarFollows ? item.is_reminded : local().includes(item.milestone_id);
  const watch = button('', async () => {
    const account = mobileApi.accountId;
    watch.disabled = true;
    try {
      if (mobileApi.calendarFollows) {
        const {data} = await mobileApi.request('/calendar/follow', {body:{
          month:state.month, milestone_id:item.milestone_id, enabled:!reminder
        }});
        if (account !== mobileApi.accountId) return;
        reminder = item.is_reminded = data.is_reminded;
        if (item.date_precision === 'exact') {
          window.AndroidMobile?.setCalendarAlert?.(item.milestone_id, item.date, reminder);
        }
      } else {
        const ids = local().filter(id => id !== item.milestone_id);
        mobileApi.writeLocal(key, reminder ? ids : [...ids, item.milestone_id]);
        reminder = !reminder;
      }
      if (state.calendarEntries.includes(item)) {
        if (watch.isConnected) updateWatch();
        else renderCalendar();
        toast((mobileApi.calendarFollows ? '' : '本机') + (reminder ? '已关注' : '已取消关注'));
      }
    } catch (error) {
      if (watch.isConnected) toast(message(error));
    }
    finally { watch.disabled = false; }
  }, 'remind-btn');
  function updateWatch() {
    watch.textContent = reminder ? '✓ 已关注' : '关注此节点';
    watch.classList.toggle('on', Boolean(reminder));
    watch.setAttribute('aria-pressed', String(Boolean(reminder)));
  }
  updateWatch();
  const displayDate = item.date_precision === 'estimated_month' ? item.date.slice(0, 7) + '（预计月份）' : item.date;
  return node('article', 'card cal-card', node('div', 'cal-top',
    pill(item.badge_label || '关键节点', item.type === 'patent' ? 'indigo' : 'teal'), watch),
    button(item.title, () => {
      openContentPanel('日历事件');
      $('contentBody').append(node('article', 'card event-detail', pill(item.badge_label || '关键节点'),
        node('h2', '', item.title), node('p', '', displayDate), node('p','',item.org_name),
        item.description && node('p', '', item.description),
        item.date_precision === 'exact' && window.AndroidMobile?.addCalendarEvent &&
          button('添加日历提醒', () => AndroidMobile.addCalendarEvent(item.title, item.date), 'primary-btn'),
        calendarOriginal(item, '查看原件')));
    }, 'cal-title'),
    node('div', 'cal-meta', node('span', '', [displayDate, item.org_name].filter(Boolean).join(' · ')),
      calendarOriginal(item, '原件 ›')));
}

function setAiMode(mode) {
  state.mode = mode === 'deep' ? 'deep_synthesis' : 'structured_ontology';
  selectButton($(mode === 'deep' ? 'modeDeep' : 'modeQuery'));
  const hint = $('aiModeHint');
  if (hint) hint.textContent = mode === 'deep' ? '围绕一个问题综合证据与线索' : '查询对象、事件和可核对的计数';
}
function thinkingDots() {
  const dots = node('span', 'thinking-dots', node('i'), node('i'), node('i'));
  dots.setAttribute('aria-hidden', 'true');
  return dots;
}

function pendingAnswer(stop) {
  const preview = node('div', 'ask-preview');
  const status = node('span', 'ask-status');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-label', '正在生成回答');
  const cancel = button('停止', stop, 'text-button ask-stop');
  cancel.setAttribute('aria-label', '停止问答');
  const output = node('div', '', preview, node('div', 'ask-progress', thinkingDots(), status, cancel));
  return {output, preview, status};
}

function renderAnswer(output,query,response) {
    output.classList.add('bubble-ai', 'ask-answer');
    const answer=response.data || {};
    const citations = new Map(list(answer.citations).map(item => [item.id || item.citation_id, item]));
    const citationButton = (id, label) => {
      const citation = citations.get(id);
      return citation?.version_id ? button(label || citation.label || '查看原件', () => openProvenance(citation.version_id, citation.provenance_proof), 'cite-btn') : null;
    };
    const passages = values => node('ul', 'ai-list', list(values).map(part =>
      node('li', '', askMarkdown(part.text), list(part.citation_ids).map(id => citationButton(id)))));
    const blocks = list(answer.answer_blocks).length ? hostedResultBlocks(answer) : [];
    const facts = blocks.length ? [] : list(answer.facts);
    const clues = blocks.length ? [] : list(answer.clues);
    const coverage = answer.coverage_statement || response.coverage_statement;
    output.replaceChildren(...[overlapStatus(response), answer.routed_engine && node('div', 'ai-trust-head',
      answer.routed_engine, checkBadge(answer.biocheck_status)),
      facts.length && nature('fact'), facts.length && passages(facts),
      clues.length && nature('clue'), clues.length && passages(clues),
      ...blocks,
      coverage && response.status === 'normal' && notice(coverage, 'coverage'),
      !facts.length && !clues.length && !blocks.length && fallbackEmpty(response, '暂未找到可展示的结论。'),
      !blocks.length && list(answer.citations).length && askSources(answer.citations, n => {
        const item = answer.citations[n-1];
        return citationButton(item.id || item.citation_id) || socialSource(item.source_url || item.url || item.label) || node('span');
      }),
      (facts.length || clues.length || blocks.length) && button('把此问题转为活专题', () =>
        mobileApi.hostedTopics ? openHostedTopicComposer(query) : openMcpBuilder(query))
    ].filter(Boolean));
}

async function openAskHistory(offset=0) {
  const serial=openContentPanel('问答历史');
  const panel=$('contentBody');
  panel.append(notice('加载问答记录…'));
  try {
    const {data}=await mobileApi.request('/ask/history',{signal:readSignal(),params:{offset,limit:20}});
    if (!current('content',serial)) return;
    const historyRow = item => node('div','article-section',
        button(item.question,()=>restoreAsk(item.conversation_id)),
        node('div','article-meta',readerTime(item.updated_at),item.can_follow?' · 可追问':' · 仅可查阅'),
        button('删除',async()=>{
          if (!confirm('删除这段对话的全部问答？')) return;
          try {
            await mobileApi.request('/ask/history/'+encodeURIComponent(item.conversation_id)+'/delete',{body:{}});
            if (!current('content',serial)) return;
            if (state.conversation===item.conversation_id) resetChat();
            openAskHistory(data.items.length===1?Math.max(0,offset-20):offset);
          } catch(error) {toast(message(error));}
        }));
    panel.replaceChildren(node('section','card', data.items.map(historyRow),
      !data.items.length && notice('还没有问答记录。'),
      data.has_more && listTail(offset+20, async offset => {
        const {data} = await mobileApi.request('/ask/history',{signal:readSignal(),params:{offset,limit:20}});
        return {items:data.items, next:data.has_more ? offset+20 : null};
      }, historyRow, () => current('content', serial))));
  } catch(error) {if(current('content',serial))panel.replaceChildren(notice(message(error)));}
}

async function restoreAsk(id,before=null,automatic=false) {
  const account=mobileApi.accountId,turn=state.chatTurn,serial=state.serials.get('content');
  try {
    const {data}=await mobileApi.request('/ask/history/'+encodeURIComponent(id),{params:before?{before}:{}});
    if (turn!==state.chatTurn || account!==mobileApi.accountId || (!automatic && !before && !current('content',serial))) return;
    const feed=$('chatFeed');
    if (!before) {
      if (!automatic) closeContentPanel();
      resetChat();
      feed.replaceChildren();
      $('recommendBox').style.display='none';
      state.conversation=data.can_follow?id:null;
    } else feed.querySelector('.earlier-turns')?.remove();
    const nodes=[];
    if (data.before) nodes.push(button('查看更早问答', async event => {
      const more = event.currentTarget;
      if (more.disabled) return;
      more.disabled = true;
      try { await restoreAsk(id, data.before); }
      finally { more.disabled = false; }
    }, 'text-button earlier-turns'));
    for(const pair of data.turns) {
      const output=node('div','bubble-ai');
      renderAnswer(output,pair.question,{data:pair.answer,status:'normal'});
      nodes.push(node('div','bubble-user',pair.question),output);
    }
    feed.prepend(...nodes);
    if(!before) {
      if(!data.can_follow)feed.append(notice('这段对话已无法接续，请重新提问。'));
      feed.scrollTop=feed.scrollHeight;
    }
  } catch(error){
    if (automatic && turn===state.chatTurn && account===mobileApi.accountId) {
      restoreLatestAsk = true;
      if (state.tab==='ask') resumeTimer = setTimeout(resumeAsk,5000);
    } else if (!automatic) toast(message(error));
  }
}

let activeAsk, trackedAsk, restoreLatestAsk = false, resumeTimer, latestAskTurn;

function detachAsk() {
  clearTimeout(resumeTimer);
  trackedAsk = null;
  activeAsk?.abort();
  activeAsk = null;
}

function noteCompletedAsk(id) {
  const key = 'lastAskResult:'+mobileApi.serverOrigin+':'+mobileApi.accountId;
  if (mobileApi.readLocal(key,'') === id) return;
  if (state.tab !== 'ask') toast('问答已完成，打开「问雷达」查看。');
  try { mobileApi.writeLocal(key,id); } catch (_) { /* The history is on the server. */ }
}

function finishTracked(run, answer, note) {
  if (trackedAsk !== run || state.chatTurn !== run.turn) return;
  detachAsk();
  state.chatTurn++;
  document.querySelector('.ai-send-btn').disabled = false;
  if (answer) {
    noteCompletedAsk(run.id);
    state.conversation = answer.can_follow ? answer.conversation_id : null;
    renderAnswer(run.output, run.question, {data:answer,status:'normal'});
  } else {
    run.output.replaceChildren(notice(note));
  }
}

async function stopTracked(run) {
  if (!run || run.stopping) return;
  run.stopping = true;
  try {
    const {data} = await mobileApi.request('/ask/runs/'+run.id+'/stop',{body:{}});
    if (trackedAsk !== run) return;
    if (data.status === 'cancelled') finishTracked(run, null, '问答已停止。');
    else void resumeAsk();
  } catch (error) {
    if (trackedAsk === run) toast('未能确认停止，请稍后重试。');
  } finally { run.stopping = false; }
}

async function resumeAsk() {
  // A connected stream already supplies progress. Poll only after it disconnects.
  if (activeAsk || document.hidden || !mobileApi.resumableAsk || mobileApi.demo) return;
  const turn = state.chatTurn, account = mobileApi.accountId;
  let run = trackedAsk;
  if (!run && (!restoreLatestAsk || latestAskTurn === turn)) return;
  if (run?.checking) return;
  if (run) run.checking = true;
  else latestAskTurn = turn;
  clearTimeout(resumeTimer);
  try {
    const {data} = await mobileApi.request('/ask/runs/' + (run?.id || 'latest'));
    if (turn !== state.chatTurn || account !== mobileApi.accountId || trackedAsk !== run) return;
    const item = run ? data : data.run;
    if (!run) {
      if (!restoreLatestAsk) return;
      restoreLatestAsk = false;
      if (!item || item.status === 'cancelled') return;
      if (item.status === 'succeeded') {
        noteCompletedAsk(item.request_id);
        return restoreAsk(item.conversation_id, null, true);
      }
      const pending = pendingAnswer(()=>stopTracked(run));
      const {output} = pending;
      $('chatFeed').replaceChildren(node('div','bubble-user',item.question),output);
      $('recommendBox').style.display = 'none';
      document.querySelector('.ai-send-btn').disabled = true;
      run = trackedAsk = {id:item.request_id, turn, ...pending, question:item.question};
      state.conversation = item.conversation_id || null;
    }
    if (item.status === 'succeeded') return finishTracked(run,item.answer);
    if (item.status === 'cancelled') return finishTracked(run,null,'问答已停止。');
    if (item.status === 'failed') {
      if (item.error === 410) state.conversation = null;
      return finishTracked(run,null,item.message || '问答未完成，请重新提问。');
    }
    run.misses = 0;
    if (item.preview && item.preview !== run.lastPreview) {
      run.lastPreview = item.preview;
      run.preview.replaceChildren(askMarkdown(item.preview));
    }
    run.status.textContent = run.preview.hasChildNodes() ? '' : '正在生成，离开页面后仍会继续。';
  } catch (error) {
    if (turn !== state.chatTurn || trackedAsk !== run) return;
    if (!run) {
      if (state.tab === 'ask') resumeTimer = setTimeout(resumeAsk,5000);
      return;
    }
    if (error.httpStatus === 404 && (run.misses = (run.misses || 0) + 1) >= 3) {
      return finishTracked(run,null,'未找到已提交的问答，请重新提问。');
    }
    run.status.textContent = '正在等待网络恢复，稍后自动查询结果…';
  } finally {
    if (latestAskTurn === turn) latestAskTurn = undefined;
    if (run) run.checking = false;
    if (run && trackedAsk === run && state.chatTurn === turn) resumeTimer = setTimeout(resumeAsk,2500);
  }
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) void resumeAsk(); });
window.addEventListener('online', resumeAsk);
window.addEventListener('pageshow', resumeAsk);

function resetChat() {
  detachAsk();
  restoreLatestAsk = false;
  state.conversation = null;
  state.chatTurn++;
  $('recommendBox').style.display = '';
  $('chatFeed').replaceChildren(node('div', 'ai-greeting', node('strong','','您好！'), node('h2', '', '有什么我能帮您的吗？'),
    Object.assign(node('p', '', '输入问题，查看事实、线索与引用原件。'), {id:'aiModeHint'})));
  document.querySelector('.ai-send-btn').disabled = false;
}
function runDemoAsk(key) {
  if (mobileApi.demo && key === 'mech_glp1') return evaluateMechanism(sampleQuestions[key]);
  return askRadar(sampleQuestions[key]);
}
async function evaluateMechanism(question) {
  const turn = ++state.chatTurn;
  const feed = $('chatFeed');
  state.conversation = null;
  $('recommendBox').style.display = 'none';
  const send = document.querySelector('.ai-send-btn');
  send.disabled = true;
  const panel = node('div', 'bubble-ai', notice('正在加载机制证据…'));
  feed.replaceChildren(node('div', 'bubble-user', question), panel);
  try {
    const response = await mobileApi.request('/mech/evaluate', { body: {
      target: 'GLP1R', disease: 'MASH', species: 'human'
    } });
    if (turn !== state.chatTurn) return;
    const evaluation = response.data || {};
    const notes = list(evaluation.material_notes).map(note => notice(note, 'coverage'));
    const references = list(evaluation.references).map(ref => node('li', '',
      [ref.title, ref.pmid && 'PMID ' + ref.pmid].filter(Boolean).join(' · ')));
    panel.replaceChildren(...[
      overlapStatus(response), node('strong', '', '机制证据评估'),
      response.coverage_statement && notice(response.coverage_statement),
      kv('证据等级', evaluation.evidence_grade), ...notes,
      references.length && node('ul', 'ai-list', references)
    ].filter(Boolean));
  } catch (error) {
    if (turn === state.chatTurn) panel.replaceChildren(notice(message(error), '', () => evaluateMechanism(question)));
  } finally {
    if (turn === state.chatTurn) send.disabled = false;
  }
}
function sendCustomAsk() {
  const input = $('aiInput');
  const query = input.value.trim();
  if (!query || document.querySelector('.ai-send-btn').disabled) return;
  input.value = '';
  return askRadar(query);
}
async function askRadar(query) {
  if (!query) return;
  if (!mobileApi.demo && state.mode === 'deep_synthesis') {
    if (!mobileApi.hostedTopics) { $('aiInput').value=query; toast('托管调研尚未开通'); return; }
    openHostedTopicComposer(query, true);
    return;
  }
  if (state.mode === 'deep_synthesis' && query.length > 5950) { $('aiInput').value = query; toast('深度研判问题请控制在 5950 字以内'); return; }
  if (trackedAsk) return;
  restoreLatestAsk = false;
  activeAsk?.abort();
  const controller = new AbortController();
  activeAsk = controller;
  const turn = ++state.chatTurn;
  const feed = $('chatFeed');
  if (feed.querySelector('.ai-greeting')) feed.replaceChildren();
  $('recommendBox').style.display = 'none';
  const send = document.querySelector('.ai-send-btn');
  send.disabled = true;
  const requestId = !mobileApi.demo && mobileApi.resumableAsk ? requestUuid() : null;
  const pending = pendingAnswer(() => requestId ? stopTracked(trackedAsk) : controller.abort());
  const {output, preview, status} = pending;
  if (requestId) trackedAsk = {id:requestId, turn, question:query, ...pending};
  feed.append(node('div', 'bubble-user', query), output);
  output.scrollIntoView({ block: 'nearest' });
  try {
    const body = mobileApi.demo ? {
      query, mode: state.mode, conversation_id: state.conversation, space_code: state.scope.space_code
    } : {query, ...researchPreferences()};
    if (requestId) body.request_id = requestId;
    if (!mobileApi.demo && state.conversation) body.conversation_id = state.conversation;
    let draft = '', scheduled = false;
    const response = await mobileApi.request('/ask', {body, signal: controller.signal, onFrame(frame) {
      if (turn !== state.chatTurn || controller.signal.aborted) return;
      if (frame.kind==='delta') draft += frame.text;
      if (!draft) status.textContent = frame.text;
      else if (!scheduled) {
        scheduled = true;
        setTimeout(() => {
          scheduled = false;
          if (preview.isConnected && !controller.signal.aborted) {
            status.textContent = '';
            preview.replaceChildren(askMarkdown(draft));
          }
        }, 100);
      }
    }});
    if (turn !== state.chatTurn) return;
    if (requestId) { trackedAsk = null; clearTimeout(resumeTimer); noteCompletedAsk(requestId); }
    const answer = response.data || {};
    state.conversation = answer.can_follow === false ? null : answer.conversation_id || null;
    renderAnswer(output, query, response);
  } catch (error) {
    if (activeAsk === controller) activeAsk = null;
    if (turn === state.chatTurn && requestId && trackedAsk?.id === requestId) {
      if (!error.httpStatus || error.httpStatus >= 500) {
        status.textContent = '连接中断，正在查询服务端进度…';
        void resumeAsk();
        return;
      }
      trackedAsk = null;
      if (error.httpStatus === 409) {
        restoreLatestAsk = true;
        void resumeAsk();
      }
    }
    if (turn === state.chatTurn && error.httpStatus === 410) state.conversation = null;
    if (turn === state.chatTurn) output.replaceChildren(controller.signal.aborted
      ? notice('问答已停止。') : notice(message(error), '', () => askRadar(query)));
  } finally {
    if (activeAsk === controller) activeAsk = null;
    if (turn === state.chatTurn && !trackedAsk) send.disabled = false;
  }
}
window.addEventListener('pagehide', () => clearTimeout(resumeTimer));

function openSearch() {
  openLayer('searchOverlay');
  if (!$('searchResults').hasChildNodes()) {
    selectButton($('searchScopes').querySelector('[data-scope="cards"]'));
    renderSearchLanding();
  }
}

let suggestionsStart = 0;
let discovery;
async function loadDiscovery() {
  discovery = null;
  const account = mobileApi.accountId;
  if (!mobileApi.readerActions) return;
  try {
    const response = await mobileApi.request('/discovery');
    if (account !== mobileApi.accountId) return;
    discovery = response.data;
    if ($('searchResults').querySelector('.search-landing')) renderSearchLanding();
    if (generatedFeed.recent.length) renderPulseHighlights(generatedFeed.recent);
  } catch (_) { /* The feed and local suggestions remain usable without ranking. */ }
}
function renderSearchLanding() {
  const defaults = ['中国创新药获批', '双抗研发进展', '2类药品申报', '复方制剂', '细胞治疗', '优先审评', 'GLP-1', 'ADC', 'FDA审评', 'NMPA受理', 'PD-1', '药品注册'];
  const terms = [...new Set([...list(discovery?.terms), ...defaults])].slice(0,12);
  const recent = list(mobileApi.readLocal(profileKey('searches'), []));
  const search = value => { $('searchInput').value = value; submitSearch(null); };
  const choices = (values, style) => node('div', 'search-suggestions ' + style, ...values.map(value => button(value, () => search(value))));
  const suggestions = terms.slice(suggestionsStart, suggestionsStart + 6);
  const recentArticles = discovery?.items.length ? discovery.items : list(generatedFeed.recent).slice(0, 5);
  const clear = button('清空', async () => {
    try {
      if (mobileApi.readerActions) await syncReaderProfile({clear_searches:true});
      else mobileApi.writeLocal(profileKey('searches'), []);
      if (clear.isConnected) renderSearchLanding();
    }
    catch (error) { toast(message(error)); }
  });
  clear.prepend(lineIcon('M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7'));
  const shuffle = button('换一批', () => {
    suggestionsStart = (suggestionsStart + 6) % terms.length;
    renderSearchLanding();
  });
  shuffle.prepend(lineIcon('M20 11a8 8 0 1 0 0 3m-5-3h5V6'));
  $('searchScopes').hidden = true;
  $('searchResults').replaceChildren(
    node('section', 'card search-landing', node('div', 'search-landing-heading', node('strong', '', '搜索历史'),
      recent.length > 0 && clear), recent.length ? choices(recent, 'search-history-chips') : node('p', 'inline-status', '暂无搜索历史')),
    node('section', 'card search-landing', node('div', 'search-landing-heading', node('strong', '', '猜你想搜'),
      shuffle), choices(suggestions, 'search-suggestion-grid')),
    recentArticles.length ? node('section', 'card search-landing search-recent', node('div', 'search-landing-heading', node('strong', '', discovery?.items.length ? '近七天热门资讯' : '近期资讯')),
      ...recentArticles.map((item, index) => generatedArticleCard(item, {searchPosition: index + 1}))) : '');
}

let submittedSearch = '';
function closeSearch() {
  submittedSearch = '';
  nextSerial('search');
  $('searchInput').value = '';
  $('searchResults').replaceChildren();
  closeLayer('searchOverlay');
}

function searchEntry(item) {
  const heading = item.kind === 'brief' || item.kind === 'topic_report'
    ? button(item.title, () => openGeneratedArticle(item.id, item.kind === 'topic_report'), 'content-title')
    : node('strong', 'content-title', item.title);
  const meta = [item.source_id, item.published_at && String(item.published_at).slice(0, 10)].filter(Boolean).join(' · ');
  const link = item.source_url && node('a', 'text-button', '查看原件 ↗');
  if (link) link.href = item.source_url;
  return node('article', 'card search-entry', heading, item.summary && node('p', '', item.summary),
    meta && node('div', 'inline-status', meta), link);
}

function submitSearch(event, scope = $('searchScopes').querySelector('.active')?.dataset.scope || 'cards') {
  event?.preventDefault();
  const q = $('searchInput').value.trim();
  const control = $('searchScopes').querySelector('[data-scope="' + scope + '"]');
  if (event?.currentTarget === control && control?.classList.contains('active') && submittedSearch === q) return;
  selectButton(control);
  if (!q) { submittedSearch = ''; nextSerial('search'); renderSearchLanding(); return; }
  $('searchScopes').hidden = !mobileApi.contentBackend;
  try {
    const recent = list(mobileApi.readLocal(profileKey('searches'), []));
    mobileApi.writeLocal(profileKey('searches'), [q, ...recent.filter(term => term !== q)].slice(0, 8));
  } catch (_) { /* Search still works when local storage is unavailable. */ }
  if (mobileApi.readerActions && submittedSearch !== q) syncReaderProfile({search:q}).catch(() => {
    if (submittedSearch === q) submittedSearch = '';
    toast('搜索历史未同步');
  });
  submittedSearch = q;
  $('searchInput').blur();
  const serial = nextSerial('search');
  const target = $('searchResults');
  const objects = node('section', 'search-section');
  const local = node('section', 'search-section');
  const remote = node('section', 'search-section');
  const ask = button('带着这个关键词去问雷达', () => {
    closeSearch();
    switchTab('ask');
    $('aiInput').value = q;
    $('aiInput').focus();
  }, 'text-button search-ask');
  const contentBackend = mobileApi.contentBackend;
  target.replaceChildren(...(contentBackend ? [objects, local, remote, ask] : [objects]));
  const active = () => current('search', serial);
  async function loadObjects() {
    objects.replaceChildren(notice('正在搜索对象…'));
    try {
      const response = await mobileApi.request('/objects/search', {signal:readSignal('search'), params: {...state.scope, q, limit: 5}});
      if (!active()) return;
      const rows = list(response.data?.items || response.data?.candidates).map(item => {
        const detail = button(item.name || item.object_id, () => {
          if (item.tag_id) return openTagPage(item.tag_id);
          return openObjectPage(item.object_id);
        }, 'card result-button');
        detail.append(node('div', 'inline-status', [item.object_layer, ...list(item.aliases)].filter(Boolean).join(' · ')));
        return detail;
      });
      objects.replaceChildren(...(rows.length ? [node('h2', '', '直达对象'), ...rows]
        : contentBackend ? [] : [overlapStatus(response) || notice('没有匹配的对象。')]));
    } catch (error) {
      if (active()) objects.replaceChildren(
        notice(contentBackend ? '对象直达暂不可用。' : message(error), '', loadObjects));
    }
  }
  if (scope === 'cards' || !contentBackend) void loadObjects();
  if (!contentBackend) return;

  const localCards = new Set();
  const remoteEntries = new Map();
  const remoteTitle = scope === 'archive' ? '历史原件' : '上游卡片';
  const remoteBody = node('div');
  remote.append(node('h2', '', remoteTitle), remoteBody);

  async function fetchRemote(offset) {
    const {data} = await mobileApi.request('/search', {signal:readSignal('search'), params:{q, scope, offset, limit:20}});
    const items = list(data.items).filter(item => !remoteEntries.has(item.id));
    return {items, next: data.has_more && items.length ? offset + 20 : null};
  }
  function remoteEntry(item) {
    if (remoteEntries.has(item.id)) return null;
    const entry = localCards.has(item.id) ? null : searchEntry(item);
    remoteEntries.set(item.id, entry);
    return entry;
  }
  function showRemoteEmpty() {
    if (!remoteBody.hasChildNodes()) remoteBody.append(notice('没有更多匹配结果。'));
  }
  async function loadRemote() {
    remoteBody.replaceChildren(notice('正在搜索' + remoteTitle + '…'));
    try {
      const {items, next} = await fetchRemote(0);
      if (!active()) return;
      const tail = listTail(next, fetchRemote, remoteEntry, active);
      remoteBody.replaceChildren(...[...items.map(remoteEntry), tail].filter(Boolean));
      showRemoteEmpty();
    } catch {
      if (active()) remoteBody.replaceChildren(notice('上游搜索暂不可用。', '', loadRemote));
    }
  }
  async function loadLocal() {
    local.replaceChildren(node('h2', '', '应用内内容'), notice('正在搜索应用内内容…'));
    try {
      const {data} = await mobileApi.request('/search', {signal:readSignal('search'), params:{q, scope:'local', limit:20}});
      if (!active()) return;
      const items = list(data.items);
      local.replaceChildren(node('h2', '', '应用内内容'), ...(items.length ? items.map(searchEntry) : [notice('应用内没有匹配内容。')]));
      // Keep the existing pagination observer and any in-flight page request.
      for (const item of items) {
        if (item.kind !== 'card') continue;
        localCards.add(item.id);
        remoteEntries.get(item.id)?.remove();
      }
      showRemoteEmpty();
    } catch {
      if (active()) local.replaceChildren(notice('应用内搜索暂不可用。', '', loadLocal));
    }
  }
  if (scope !== 'archive') void loadLocal();
  return loadRemote();
}
async function openObjectPage(id) {
  if (!id) return;
  const serial = nextSerial('object');
  const target = $('objPageBody');
  $('objPageTitle').textContent = '对象档案';
  openLayer('objectOverlay');
  target.replaceChildren(notice('加载对象档案…'));
  try {
    const response = await mobileApi.request('/objects/' + encodeURIComponent(id), {signal:readSignal('object'), params:state.scope});
    if (!current('object', serial)) return;
    const data = response.data;
    if (response.status === 'ambiguous') {
      target.replaceChildren(notice('有多个对象候选。'), ...list(data?.items || data?.candidates).map(item =>
        button(item.name || item.object_id, () => openObjectPage(item.object_id), 'card result-button')));
    } else if (!statusHasDetails(response) || data?.header?.object_id !== id) {
      target.replaceChildren(notice('暂未找到与该编号相符的对象档案。'));
    } else {
      renderObjectLayer(data, data.header.object_layer === 'L3' ? 'L3' : 'L1', overlapStatus(response));
    }
  } catch (error) {
    if (current('object', serial)) target.replaceChildren(notice(message(error), '', () => openObjectPage(id)));
  }
}
function closeObjectPage() {
  nextSerial('object');
  closeLayer('objectOverlay');
  $('objPageBody').replaceChildren();
  $('objPageTitle').textContent = '对象档案';
}
function kv(key, value) {
  return value == null || value === '' ? null
    : node('div', 'kv-row', node('span', 'kv-k', key), node('span', 'kv-v', value));
}
function objectGraph(graph) {
  if (!graph) return null;
  const rows = [
    ...list(graph.fact_edges).filter(edge => edge.result_nature !== 'clue').map(edge => [edge, false]),
    ...list(graph.clue_edges).map(edge => [edge, true])
  ];
  if (!rows.length) return null;
  return node('section', 'card object-section', node('h3', '', '一跳关系'),
    node('div', 'graph-center', typeof graph.center_node === 'string' ? graph.center_node : graph.center_node?.label || '当前对象'),
    rows.map(([edge, clue]) => node('div', 'graph-edge' + (clue ? ' clue' : ''),
      node('span', 'graph-line'), node('div', '', node('strong', '', edge.target?.label || edge.target),
        node('div', 'inline-status', relations[edge.relation] || edge.relation || (clue ? '待核线索' : '事实'))))));
}
function renderObjectLayer(data, layer, coverage = null) {
  $('objPageTitle').textContent = data.header.name_cn || data.header.name_en || '对象档案';
  const tabs = node('div', 'layer-tabs', [['L1', '成分'], ['L2', '在研'], ['L3', '产品']].map(([key, name]) => {
    const tab = button(key + ' ' + name, () => renderObjectLayer(data, key, coverage), 'layer-tab' + (key === layer ? ' active' : ''));
    tab.setAttribute('aria-pressed', String(key === layer));
    return tab;
  }));
  const head = node('div', 'card object-section', node('h2', '', $('objPageTitle').textContent),
    node('div', 'inline-status', [data.header.name_en, data.header.modality].filter(Boolean).join(' · ')), tabs);
  let section;
  if (layer === 'L1') {
    const ingredient = data.layer1_ingredient || {};
    const details = [...list(ingredient.targets).map(target => kv(target.alias || '靶点',
      [target.symbol, relations[target.action] || target.action].filter(Boolean).join(' · '))),
      kv('通路', list(ingredient.pathways).join('、')),
      kv('公开底图收录', list(ingredient.kg_indications).join('、')),
      kv('底图来源', data.header.backbone_source)].filter(Boolean);
    section = node('section', 'card object-section', node('h3', '', '成分档案'),
      details.length ? details : notice('暂无可展示的成分条目。'),
      ingredient.kg_indications_note && node('div', 'inline-status', ingredient.kg_indications_note));
  } else if (layer === 'L2') {
    const trials = list(data.layer2_pipelines);
    section = trials.length ? trials.map(trial => node('section', 'card object-section', node('h3', '', trial.reg_no),
      kv('分期与状态', [trial.phase, trial.status].filter(Boolean).join(' · ')), kv('适应症', trial.indication),
      kv('申办方', trial.sponsor), kv('所属集团', trial.company_group),
      trial.version_id && button('查看试验原件 ›', () => openProvenance(trial.version_id))))
      : notice('暂无可展示的在研记录。');
  } else {
    const products = list(data.layer3_products);
    section = products.length ? products.map(product => node('section', 'card object-section',
      node('h3', '', product.product_name), kv('批准文号', product.approval_no), kv('剂型', product.dosage_form),
      kv('上市许可持有人（MAH）', product.mah), kv('生产企业', product.manufacturer),
      product.rld && pill('参比制剂', 'navy'),
      product.version_id && button('查看产品原件 ›', () => openProvenance(product.version_id))))
      : notice('暂无可展示的产品记录。');
  }
  $('objPageBody').replaceChildren(...[head, coverage, ...[section].flat(), objectGraph(data.one_hop_graph)].filter(Boolean));
}

async function loadMedia(target, key, title, { hideOnError = false, chartProof = null, signal } = {}) {
  function unavailable() {
    if (hideOnError) (target.closest('figure') || target).remove();
    else target.replaceChildren(node('div', 'inline-status', '原图暂不可用。'));
  }
  try {
    const link = !chartProof && mobileApi.linkedImageUrl(key);
    const src = link || (chartProof
      ? await mobileApi.request(key,{params:{proof:chartProof}, signal})
      : await mobileApi.request('/media/' + encodeURIComponent(key), {signal}));
    if (signal?.aborted) return;
    if (!link && (typeof src !== 'string' || !src.startsWith('data:image/'))) return unavailable();
    const image = node('img', 'source-image');
    image.decoding = 'async';
    image.alt = title;
    signal?.addEventListener('abort', () => image.removeAttribute('src'), {once:true});
    image.src = src;
    await image.decode();
    if (!signal?.aborted) target.replaceChildren(image);
  } catch { if (!signal?.aborted) unavailable(); }
}
async function openProvenance(id, proof, calendarRecord) {
  if (!id) return;
  const serial = nextSerial('provenance');
  const target = $('provSheetContent');
  const heading = node('div', 'sheet-head', node('strong', '', '原件溯源'), button('关闭', closeProvenance));
  openLayer('provBackdrop');
  target.replaceChildren(heading, notice('加载原件信息…'));
  try {
    const response = calendarRecord ? {status:'normal', data:calendarRecord}
      : proof ? await mobileApi.request('/provenance/hosted', {signal:readSignal('provenance'), body:{version_id:id, proof}})
      : await mobileApi.request('/provenance/' + encodeURIComponent(id), {signal:readSignal('provenance')});
    if (!current('provenance', serial)) return;
    const data = response.data;
    if (!statusHasDetails(response) || data?.version_id !== id) {
      target.replaceChildren(heading, notice('该版本的原件暂不可用。'));
      return;
    }
    const details = node('section', 'provenance-content', overlapStatus(response),
      node('div', 'form-row', checkBadge(data.biocheck_status),
        data.source_tier && pill(levels[data.source_tier] || data.source_tier, 'navy')),
      kv('来源', data.source_name), kv('发布日期', data.disclosed_date), kv('补录说明', data.late_arrival_note),
      kv('资料说明', data.support_note),
      ...list(data.key_facts).map(fact => node('p', 'content-paragraph', fact.text)),
      (data.quoted_excerpt || data.excerpt) && node('blockquote', 'provenance-excerpt',
        calendarRecord ? askMarkdown(data.quoted_excerpt) : data.quoted_excerpt || data.excerpt));
    if (data.original_url && mobileApi.connected) {
      try {
        const url = new URL(data.original_url);
        if (['https:', 'http:'].includes(url.protocol)) {
          const link = node('a', 'text-button', '打开来源原页 ↗');
          link.href = url.href;
          details.append(link);
        }
      } catch { /* A version may provide a quote without a public link. */ }
    }
    for (const media of list(data.related_media)) {
      if (!media.media_sha256) continue;
      const mediaBox = Object.assign(node('article-cover'), {
        handle:media.media_sha256, caption:media.caption || '来源配图', showError:true
      });
      details.append(node('figure', 'evidence-figure', mediaBox,
        node('figcaption', 'inline-status', media.caption || (media.page_no ? '第 ' + media.page_no + ' 页' : '来源配图'))));
    }
    target.replaceChildren(heading, details);
    target.scrollTop = 0;
  } catch (error) {
    if (current('provenance', serial)) target.replaceChildren(heading, notice(message(error), '', () => openProvenance(id, proof, calendarRecord)));
  }
}
function closeProvenance() {
  nextSerial('provenance');
  closeLayer('provBackdrop');
  $('provSheetContent').replaceChildren();
}

let toastTimer;
function toast(text) {
  const target = $('toast');
  target.textContent = text;
  target.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { target.hidden = true; }, 2400);
}

function setupTouchFeedback() {
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const feedback = node('div', 'touch-feedback');
  feedback.setAttribute('aria-hidden', 'true');
  document.body.append(feedback);
  let tap = null;
  const listener = { capture: true, passive: true };
  const moved = event => Math.hypot(event.clientX - tap.x, event.clientY - tap.y) > 9;

  document.addEventListener('pointerdown', event => {
    tap = null;
    if (!event.isPrimary || !(event.target instanceof Element) || event.button !== 0 || reducedMotion.matches
      || event.target.closest('.db-svg, input, textarea, select, [contenteditable="true"], :disabled')) return;
    tap = {
      id: event.pointerId, x: event.clientX, y: event.clientY, time: event.timeStamp,
      control: event.target.closest('button, a[href], [role="button"]'),
      onDark: Boolean(event.target.closest('.pulse-header, .primary-btn, .nav-ai-orb, .ai-send-btn'))
    };
  }, listener);
  document.addEventListener('pointermove', event => {
    if (tap?.id === event.pointerId && moved(event)) tap = null;
  }, listener);
  document.addEventListener('pointercancel', event => {
    if (tap?.id === event.pointerId) tap = null;
  }, listener);
  document.addEventListener('pointerup', event => {
    if (tap?.id !== event.pointerId) return;
    const { x, y, time, control, onDark } = tap;
    const dragged = moved(event);
    tap = null;
    if (dragged || event.timeStamp - time > 360 || reducedMotion.matches) return;
    const ripple = node('div', control ? (onDark ? 'tap-ripple on-dark' : 'tap-ripple') : 'tap-ripple on-surface');
    const rect = control?.getBoundingClientRect();
    const region = rect ? node('div', 'tap-ripple-region', ripple) : ripple;
    if (rect) {
      Object.assign(region.style, {
        left: rect.left + 'px', top: rect.top + 'px', width: rect.width + 'px', height: rect.height + 'px',
        borderRadius: getComputedStyle(control).borderRadius
      });
    }
    ripple.style.left = (x - (rect?.left ?? 0)) + 'px';
    ripple.style.top = (y - (rect?.top ?? 0)) + 'px';
    if (feedback.childElementCount >= 3) feedback.firstElementChild.remove();
    ripple.addEventListener('animationend', () => region.remove(), { once: true });
    feedback.append(region);
  }, listener);
  reducedMotion.addEventListener('change', () => feedback.replaceChildren());
}

function togglePassword(show = $('password').type === 'password') {
  $('password').type = show ? 'text' : 'password';
  $('revealPassword').setAttribute('aria-pressed', String(show));
  $('revealPassword').setAttribute('aria-label', show ? '隐藏密码' : '显示密码');
}
function openSettings() {
  $('settingsHeading').textContent = mobileApi.connected ? '配置' : '登录';
  togglePassword(false);
  $('connectStatus').textContent = '';
  setLoginMode(Boolean(mobileApi.campusAvailable));
  openLayer('settingsOverlay');
}
function closeSettings() {
  togglePassword(false);
  $('password').value = '';
  resetCampusChallenge();
  closeLayer('settingsOverlay');
}
let schoolLogin = false;
function resetCampusChallenge() {
  $('campusChallenge').hidden = true;
  $('campusChallengeImage').removeAttribute('src');
  $('campusCode').value = '';
  $('campusCode').required = false;
  $('campusCode').disabled = true;
}
function setLoginMode(campus) {
  resetCampusChallenge();
  schoolLogin = campus;
  $('username').placeholder = campus ? '请输入学工号' : '请输入账号';
  $('loginAccountLabel').textContent = campus ? '学工号' : '账号';
  $('connectButton').textContent = campus ? '校园账号登录' : '登录并连接';
  $('loginInstructions').textContent = campus ? '使用中国药科大学学工号和统一身份认证密码登录。'
    : '使用 BioRadar 账号登录。';
  $('switchLoginMode').hidden = !mobileApi.campusAvailable;
  $('switchLoginMode').textContent = campus ? '使用 BioRadar 账号' : '使用校园账号';
  $('campusLoginHelp').hidden = !campus;
  $('logoutCampusButton').hidden = !mobileApi.campusActive;
}
function toggleLoginMode() {
  togglePassword(false);
  $('password').value = '';
  $('connectStatus').textContent = '';
  setLoginMode(!schoolLogin);
}
async function logoutCampus() {
  const control = $('logoutCampusButton');
  control.disabled = true;
  try {
    await mobileApi.logoutCampus();
    toast('已退出校园账号');
  } catch (error) {
    toast('已清除此设备的登录，服务端注销暂未确认');
  } finally {
    control.disabled = false;
    refreshConnection('profile');
    openSettings();
  }
}
async function connectApi(event) {
  event.preventDefault();
  const status = $('connectStatus');
  const submit = $('connectButton');
  status.textContent = '正在连接…';
  submit.disabled = true;
  $('switchLoginMode').disabled = true;
  try {
    const username = $('username').value.trim();
    const password = $('password').value;
    $('password').value = '';
    const code = $('campusCode').value.trim();
    resetCampusChallenge();
    const user = schoolLogin ? await mobileApi.connectCampus(username, password, code)
      : await mobileApi.connect(username, password);
    if (user?.captcha) {
      if (!/^data:image\/(png|jpeg|gif);base64,[A-Za-z0-9+/=]+$/.test(user.captcha)) {
        throw new Error('学校验证码暂时无法显示。');
      }
      $('campusChallengeImage').src = user.captcha;
      $('campusChallenge').hidden = false;
      $('campusCode').disabled = false;
      $('campusCode').required = true;
      status.textContent = '学校要求验证码。请重新输入密码并填写图中的验证码。';
      $('password').focus();
      return;
    }
    $('password').value = '';
    state.scope = { ...fallbackScope, space_code: user?.default_space || fallbackScope.space_code };
    refreshConnection(state.tab);
    closeSettings();
    toast('登录成功');
  } catch (error) {
    status.textContent = message(error);
  } finally {
    submit.disabled = false;
    $('switchLoginMode').disabled = false;
  }
}
function refreshConnection(targetTab = 'pulse') {
  showFacultyOnReturn = false;
  $('contentBody').replaceChildren();
  $('askHistory').hidden = !mobileApi.connected || mobileApi.demo;
  checkAppUpdate(false);
  profileRevision++;
  loadDiscovery();
  if (mobileApi.readerActions) syncReaderProfile().catch(() => toast('个人资料同步失败，暂时显示本机记录'));
  resetInAppNotifications();
  nextSerial('pulse');
  nextSerial('topics');
  state.scopeOptions = null;
  state.topic = '';
  state.topicView = 'recommended';
  generatedFeed.recent = [];
  $('pulseColumns').replaceChildren();
  renderPulseHighlights([]);
  stopCalendar();
  const lastAccount = mobileApi.readLocal('alertOwner','');
  if (mobileApi.accountId && lastAccount !== mobileApi.accountId) {
    window.AndroidMobile?.clearCalendarAlerts?.();
    mobileApi.writeLocal('alertOwner', mobileApi.accountId);
  }
  state.calendarType = 'all';
  calendarFilter.setChoice('all');
  state.month = mobileApi.connected ? localMonth() : demoMonth;
  state.calendarDay = 'all';
  $('environmentBadge').textContent = mobileApi.connected ? '已登录 · ' + mobileApi.account
    : mobileApi.demo ? '演示模式 · 样例数据' : '尚未登录';
  if (mobileApi.backendDemo) $('environmentBadge').textContent += ' · 合成测试数据';
  document.body.classList.toggle('content-backend', mobileApi.contentBackend);
  nextSerial('content');
  stopGeneratedFeed();
  if ($('contentOverlay')) closeContentPanel();
  selectFeedColumn();
  $('pulseSubTabs').hidden = false;
  closeProvenance();
  closeObjectPage();
  closeSearch();
  closeMcpBuilder();
  resetChat();
  restoreLatestAsk = mobileApi.resumableAsk;
  renderScopeLabel();
  if (mobileApi.contentBackend) {
    $('scopeLabel').textContent = '全部内容';
    $('digestScopeTag').textContent = '平台快讯';
  }
  renderProfile();
  switchTab(targetTab);
  if (targetTab !== 'ask') void resumeAsk();
}
window.bioBack = function () {
  const dialog = document.querySelector('.choice-sheet[open], .topic-delete-confirm[open]');
  if (dialog) { dialog.close(); return true; }
  if ($('noticeDeleteSheet').classList.contains('open')) { closeNoticeDelete(); return true; }
  if (window.BioDashboard?.back()) return true;
  const layers = [
    ['contentOverlay', backContentPanel],
    ['provBackdrop', closeProvenance], ['settingsOverlay', closeSettings],
    ['mcpBuilderOverlay', closeMcpBuilder], ['objectOverlay', closeObjectPage],
    ['searchOverlay', closeSearch], ['scopeBackdrop', closeScopePanel]
  ];
  // Close the visible top layer first, keeping the article underneath intact.
  const top = layers.filter(([id]) => $(id).classList.contains('open'))
    .sort(([a], [b]) => Number(getComputedStyle($(b)).zIndex) - Number(getComputedStyle($(a)).zIndex))[0];
  if (top) { top[1](); return true; }
  if (state.tab === 'pulse') return false;
  switchTab('pulse');
  return true;
};
$('mcpPromptInput').addEventListener('input', () => {
  if (state.recipe || $('compileButton').disabled) resetRecipe();
});
for (const item of document.querySelectorAll('.overlay-page, .scope-backdrop, .sheet-backdrop')) {
  item.inert = true;
  item.setAttribute('role', 'dialog');
  item.setAttribute('aria-hidden', 'true');
}
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && window.bioBack()) event.preventDefault();
});
function preloadDashboard() {
  const screen = $('launchScreen');
  const stage = document.querySelector('.stage');
  stage.inert = true;
  const finish = () => {
    clearTimeout(deadline);
    screen.hidden = true;
    stage.inert = false;
  };
  const deadline = setTimeout(finish, 3500);
  $('launchSkip').onclick = finish;
  // Login restoration and the feed start immediately, even on a slow connection.
  BioDashboard.preload().then(finish, finish);
}
preloadDashboard();
refreshConnection();
setupTouchFeedback();
setupPullRefresh();
window.addEventListener('bio-session-expired', () => {
  refreshConnection(state.tab);
  openSettings();
  $('connectStatus').textContent = '登录已过期，请重新登录。';
});
async function restoreLogin() {
  try {
    const user = await mobileApi.restoreCampus(true);
    if (user) {
      state.scope = { ...fallbackScope, space_code: user.default_space || fallbackScope.space_code };
      refreshConnection();
    } else if (!mobileApi.connected && !mobileApi.demo) openSettings();
  } catch (error) {
    if (mobileApi.connected) return;
    if (error.httpStatus === 401) {
      openSettings();
      $('connectStatus').textContent = '登录已过期，请重新登录。';
    } else {
      $('pulseSignalList').replaceChildren(notice('暂时无法恢复登录，请检查网络后重试。', '', restoreLogin));
    }
  }
}
if (!mobileApi.demo) restoreLogin();
window.bioResumeCampus = () => {
  void resumeAsk();
  if (mobileApi.campusActive) mobileApi.restoreCampus().catch(error => {
    if (error.httpStatus !== 401) toast('暂时无法续期，请检查网络后重试。');
  });
};

function checkAppUpdate(manual = true) {
  if (!window.AndroidMobile?.checkForUpdate) {
    if (manual) toast('请在安卓 App 中检查和安装更新');
    return;
  }
  try { AndroidMobile.checkForUpdate(mobileApi.serverOrigin, manual); }
  catch { if (manual) toast('无法检查更新，请检查服务器配置'); }
}
