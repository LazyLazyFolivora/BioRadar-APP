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
  pulsePage: 1,
  topic: '',
  topicView: 'recommended',
  topicOffset: 0,
  reportCursors: [null],
  mode: 'structured_ontology',
  conversation: null,
  chatTurn: 0,
  radarScope: '320000',
  month: demoMonth,
  calendarType: 'all',
  calendarDay: 'all',
  calendarEntries: [],
  calendarNotice: null,
  recipe: null,
  recipePrompt: '',
  object: null,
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
function nextSerial(channel) {
  const value = (state.serials.get(channel) || 0) + 1;
  state.serials.set(channel, value);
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

function switchTab(tab) {
  if (!$('tab-' + tab)) return;
  closeScopePanel();
  state.tab = tab;
  const slot = $('tab-' + tab).querySelector('[data-header-slot]');
  if (slot) slot.append($('headerActions'));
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
  if (tab === 'pulse') renderPulse();
  if (tab === 'topics') renderReports();
  if (tab === 'radar') renderRadar();
  if (tab === 'calendar') loadCalendar();
  if (tab === 'profile') renderProfile();
}

function renderProfile() {
  $('profileName').textContent = mobileApi.connected ? mobileApi.account || '当前账号' : mobileApi.demo ? '演示体验' : '未登录';
  $('profileStatus').textContent = mobileApi.connected ? '个人账号' : mobileApi.demo ? '当前内容为演示样例' : '前往配置登录后查看个人内容';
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
    ['快讯和专题怎么选？', '快讯：围绕一项近期变化生成短文，快速了解发生了什么。', '专题：保存一组研究问题，比较和解释多条资料，同一专题可以积累多篇报告。'],
    ['新建快讯或专题', '进入快讯或专题，点击“新建”，填写想了解的问题、选择资料时间范围，再点“开始生成”。提交后直接开始，提纲会在后台准备，无需另行保存或运行。', '自己的文章和正在生成的任务在对应栏目的“我的”中查看。日期按北京时间计算，包含开始和结束当天。'],
    ['自动更新', '新建时可以打开“自动更新”，选择每天或每周的提交时间。现在生成第一篇，之后按照同样的资料范围持续更新。默认只生成一次。', '快讯的更新计划在“我的 → 关注与自动更新”，专题的更新计划在自己的专题详情中修改。关闭计划不会取消已提交任务。'],
    ['推荐主题和关注', '推荐中的文章可以直接阅读；关注主题后，在“我的”中查看并接收新文章提醒。关注不会替你生成新文章。需要改变问题时，选择“按我的需求生成”。', '普通账号的内容需管理员审核后公开；管理员明确加入发布白名单的账号，其后续提交的指定类型内容可自动公开。原稿和公共副本分别管理。'],
    ['进度和完成通知', '主页面右上角的清单图标是任务记录，铃铛是通知。铃铛红点表示有未读消息。', '提交成功后可以先浏览，任务会在后台继续。生成完成后在 App 内提醒，点击通知可查看结果。', '关闭 App 后不会发送手机通知栏推送；重新登录同一账号仍可查看未读通知。任务失败原因请到任务记录查看。'],
    ['阅读与导出', '阅读文章时可查看参考来源。专题报告出现导出按钮时，导出文件保存在手机的下载目录。'],
    ['资料不足怎么办？', '先检查任务记录中的原因，核对对象名称和日期范围，必要时缩小问题或扩大查询日期。没有查到不代表没有发生。'],
    ['账号与数据说明', '我的 → 配置：管理服务器地址和登录连接，也可以切换到内置演示。', '我的 → 数据说明：查看当前来源及覆盖范围。演示数据不代表真实业务结果。']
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
  state.pulsePage = 1;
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
  const add = button('', () => mobileApi.canGenerate ? openResearchComposer('topic_report') : openMcpBuilder(), 'quick-item');
  add.append(node('div', 'quick-icon dashed', '+'), node('span', 'quick-label', '新建专题'));
  $(id).replaceChildren(...items, add);
}
function filterPulse(category, element) {
  if (mobileApi.contentBackend) { generatedFeed.page = 1; generatedFeed.mine = false; generatedFeed.cursors = [null]; }
  state.pulseCategory = category;
  state.pulsePage = 1;
  selectButton(element);
  renderPulse();
}
function filterTopic(track, element) {
  state.pulseTrack = track;
  state.pulsePage = 1;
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
  return node('article', 'signal-row',
    node('div', Number(signal.rank) <= 3 ? 'signal-num top3' : 'signal-num', String(signal.rank || '').padStart(2, '0')),
    node('div', 'signal-content', title, factMeta,
      node('div', 'inline-status', [signal.company_group, signal.disclosed_date_cst, signal.late_arrival_note].filter(Boolean).join(' · ')), clues));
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
    const response = await mobileApi.request('/pulse', { params: {
      ...state.scope, category: state.pulseCategory, track: state.pulseTrack, page: state.pulsePage, page_size: pageSize
    } });
    if (!current('pulse', serial)) return;
    const data = response.data || {};
    const signals = list(data.important_signals);
    topicStrip('homeQuickTopics', data.pinned_topics);
    target.replaceChildren(...[overlapStatus(response), ...signals.map(signalRow),
      !signals.length && fallbackEmpty(response, '该筛选下暂无重要事件。')].filter(Boolean));
    if (Number(response.total) > pageSize || state.pulsePage > 1) {
      const prev = button('上一页', () => { state.pulsePage--; renderPulse(); });
      const next = button('下一页', () => { state.pulsePage++; renderPulse(); });
      prev.disabled = state.pulsePage <= 1;
      next.disabled = Number(response.total) <= state.pulsePage * pageSize;
      target.append(node('div', 'form-row', prev, next));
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
  state.reportCursors = [null];
  switchTab('topics');
}

function reportCard(report) {
  const detail = node('div', 'report-left', node('div', 'report-title', report.title),
    node('div', 'report-desc', report.lead || report.summary),
    node('div', 'report-foot', list(report.badges).map(label => pill(label, 'teal')), !mobileApi.contentBackend && checkBadge(report.biocheck_status),
      node('span', '', readerTime(report.published_at))));
  const thumb = report.cover_media_sha256 && node('div', 'report-thumb');
  if (thumb) loadMedia(thumb, report.cover_media_sha256, '研报配图');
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
  const offset = state.topicOffset;
  const cursor = state.reportCursors.at(-1);
  try {
    const response = topicId && mobileApi.contentBackend
      ? await mobileApi.request('/topics/' + encodeURIComponent(topicId), { params: { limit, ...(cursor ? { cursor } : {}) } })
      : await mobileApi.request('/topics', { params: mobileApi.contentBackend ? { directory: true, limit, offset }
        : { ...state.scope, ...(topicId ? { topic_id: topicId } : {}) } });
    if (!current('topics', serial)) return;
    const data = response.data || {};
    const topics = list(data.live_topics);
    if (!topicId) {
      const paged = Object.hasOwn(data, 'next_offset');
      const entries = paged ? topics : topics.slice(offset, offset + limit);
      const next = paged ? data.next_offset : topics.length > offset + limit ? offset + limit : null;
      const recommended = !offset && (paged ? data.recommended_report : list(data.reports)[0]);
      const suggested = !offset && !recommended && entries.find(topic => topic.source === 'platform');
      const move = to => { state.topicOffset = to; renderReports(); };
      target.replaceChildren(...[
        mobileApi.canGenerate && button('推荐主题 · 直接阅读或加入定制', () => openTopicLibrary('topic_report')),
        recommended && node('section', 'topic-recommendation', node('h2', '', '推荐阅读'), reportCard(recommended)),
        suggested && node('section', 'topic-recommendation', node('h2', '', '推荐专题'),
          button(suggested.label, () => selectTopic(suggested.topic_id), 'topic-directory-item'),
          notice('首篇报告发布后可在此阅读。')),
        node('h2', 'topic-directory-heading', '全部专题'),
        overlapStatus(response),
        ...entries.map(topic => button(topic.label, () => selectTopic(topic.topic_id), 'topic-directory-item')),
        !entries.length && fallbackEmpty(response, '暂无专题。'),
        node('div', 'form-row content-actions',
          offset > 0 && button('上一页', () => move(Math.max(0, offset - limit))),
          next != null && button('下一页', () => move(next)))
      ].filter(Boolean));
      return;
    }
    const selected = mobileApi.contentBackend ? data : topics.find(topic => topic.topic_id === topicId);
    const reports = list(mobileApi.contentBackend ? data.reports?.items : data.reports);
    target.replaceChildren(...[
      node('div', 'form-row content-actions', button('← 全部专题', () => selectTopic(''))),
      node('h2', 'topic-directory-heading', selected?.label || '专题'),
      overlapStatus(response),
      selected?.recipe && mobileApi.contentBackend && node('div', 'form-row content-actions',
        mobileApi.canGenerate && button('运行专题', () => generateTopicReport(topicId)),
        mobileApi.canGenerate && selected.source === 'user' && button('定时生成', () => openTopicSchedule(topicId)),
        button(selected.subscribed ? '取消关注' : '关注专题', async () => {
          try {
            const result = await mobileApi.request('/topics/' + encodeURIComponent(topicId) + '/subscribe', { body: { push: !selected.subscribed } });
            toast(result.data.effective_status_after_action);
            if (current('topics', serial)) renderReports();
          } catch (error) { toast(message(error)); }
        })),
      selected?.source === 'user' && node('p', 'inline-status', topicScheduleLabel(selected.schedule)),
      selected?.origin_topic_id && button('查看来源主题的已有内容', () => openLibraryTopic(selected.origin_topic_id)),
      selected?.source === 'platform' && mobileApi.canGenerate && button('加入我的定制并设置生成计划', () => openLibraryTopic(topicId)),
      ...reports.map(reportCard),
      !reports.length && fallbackEmpty(response, '该专题暂无可阅读的报告。'),
      node('div', 'form-row content-actions',
        cursor && button('上一页', () => { state.reportCursors.pop(); renderReports(); }),
        data.reports?.next_cursor && button('下一页', () => { state.reportCursors.push(data.reports.next_cursor); renderReports(); }))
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
function resetRecipe() {
  nextSerial('recipe');
  state.recipe = null;
  state.recipePrompt = '';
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
  const serial = nextSerial('recipe');
  $('compileButton').disabled = true;
  $('compileButton').classList.add('is-working');
  $('mcpPreviewText').classList.add('is-working');
  $('mcpPreviewText').textContent = '正在生成预览…';
  try {
    let response = await mobileApi.request('/topics/mcp-compile', { body: { prompt } });
    if (response.data?.job_id) {
      const job = await waitForContentJob(response.data.job_id, () => current('recipe', serial),
        text => { $('mcpPreviewText').textContent = text; });
      if (!job) return;
      response = { ...response, data: job.result };
    }
    if (!current('recipe', serial)) return;
    const recipe = response.data;
    if (!recipe?.recipe_id) throw new Error(response.message || '没有生成有效的配方。');
    state.recipe = recipe;
    state.recipePrompt = prompt;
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
  } catch (error) {
    if (current('recipe', serial)) $('mcpPreviewText').textContent = message(error);
  } finally {
    if (current('recipe', serial)) {
      $('compileButton').disabled = false;
      $('compileButton').classList.remove('is-working');
      $('mcpPreviewText').classList.remove('is-working');
    }
  }
}
async function commitNewTopic() {
  const label = $('topicName').value.trim();
  if (!state.recipe || state.recipePrompt !== $('mcpPromptInput').value.trim()) {
    $('topicCreateStatus').textContent = '请为当前输入重新生成配方。'; return;
  }
  if (!label) { $('topicCreateStatus').textContent = '请输入专题名称。'; return; }
  const serial = nextSerial('recipe');
  $('createTopicButton').disabled = true;
  $('topicCreateStatus').textContent = '正在保存…';
  try {
    const response = await mobileApi.request('/topics/mcp-create', { body: {
      recipe_id: state.recipe.recipe_id, topic_name: label, pin_to_home: $('pinTopic').checked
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

function setRadarScope(scope) {
  state.radarScope = scope === 'cn' ? 'CN' : '320000';
  selectButton($(scope === 'cn' ? 'radarCnBtn' : 'radarJsBtn'));
  renderRadar();
}
function cardSection(title, items, tag) {
  return node('section', 'card sec-card', node('div', 'sec-head',
    node('span', 'sec-title', title), tag && node('span', 'sec-tag', tag)), items);
}
function sparkline(values) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('width', '64');
  svg.setAttribute('height', '22');
  svg.setAttribute('viewBox', '0 0 64 22');
  svg.setAttribute('aria-hidden', 'true');
  const points = list(values).map(Number).filter(Number.isFinite);
  if (points.length < 2) return svg;
  const min = Math.min(...points);
  const range = Math.max(...points) - min || 1;
  const line = document.createElementNS(ns, 'polyline');
  line.setAttribute('points', points.map((n, i) =>
    [2 + i * 60 / (points.length - 1), 18 - (n - min) / range * 14].join(',')).join(' '));
  line.setAttribute('stroke', '#0D9488');
  line.setAttribute('fill', 'none');
  line.setAttribute('stroke-width', '2.2');
  svg.append(line);
  return svg;
}
async function renderRadar() {
  const serial = nextSerial('radar');
  const target = $('radarDetails');
  $('radarKpis').replaceChildren();
  target.replaceChildren(notice('加载态势…'));
  try {
    const response = await mobileApi.request('/radar/overview', { params: { ...state.scope, space_code: state.radarScope,
      park_name: state.radarScope === 'CN' ? '全省' : state.scope.park_name } });
    if (!current('radar', serial)) return;
    const row = response.data || {};
    $('radarKpis').replaceChildren(...list(row.kpis).map(kpi => node('div', 'card kpi-card',
      node('div', 'kpi-num', kpi.value ?? '—'), node('div', 'kpi-name', kpi.label), node('div', 'kpi-sub', kpi.subtext))));
    const bars = list(row.regional_benchmark).map(item => {
      const fill = node('div', 'bar-fill' + (item.highlight ? ' js' : ''));
      fill.style.width = Math.min(100, Math.max(0, Number(item.pct) || 0)) + '%';
      return node('div', 'bar-row', node('span', 'bar-name', item.region), node('div', 'bar-track', fill),
        node('span', 'bar-val', item.count == null ? '—' : item.count + ' 项'));
    });
    const trends = list(row.m5_track_trends).map(item => node('div', 'track-row',
      node('div', '', node('div', 'track-name', item.name),
        node('div', 'track-sub', item.jiangsu_orgs == null ? '' : '江苏活跃企业 ' + item.jiangsu_orgs + ' 家')),
      sparkline(item.sparkline), node('div', '', node('strong', '', item.new_trials_quarter == null ? '—' : item.new_trials_quarter + ' 项'),
        pill(item.trend_label || '季度态势', item.trend_label === '回落' ? 'gray' : 'teal'))));
    const companies = list(row.top_orgs).map(item => {
      const rowButton = button('', () => openObjectPage(item.object_id), 'org-row');
      rowButton.append(node('span', 'org-name', item.name), pill(item.tier_tag || '重点', 'navy'),
        node('span', '', item.events_90d_label));
      rowButton.disabled = !item.object_id;
      return rowButton;
    });
    target.replaceChildren(...[
      overlapStatus(response), bars.length && cardSection('区域位次客观对标（近一年 1 类新药受理）', bars, 'CDE'),
      trends.length && cardSection('前沿赛道季度态势', trends),
      companies.length && cardSection('重点标杆药企动态榜', companies, '近 90 天'),
      response.status === 'normal' && response.coverage_statement && node('div', 'honest-note', response.coverage_statement)
    ].filter(Boolean));
  } catch (error) {
    if (current('radar', serial)) target.replaceChildren(notice(message(error), '', renderRadar));
  }
}

function localMonth() {
  const now = new Date();
  return now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0');
}
function moveMonth(delta) {
  const [year, month] = state.month.split('-').map(Number);
  const date = new Date(year, month - 1 + delta, 1);
  state.month = date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0');
  state.calendarDay = 'all';
  loadCalendar();
}
function filterCal(category, element) {
  state.calendarType = category;
  state.calendarDay = 'all';
  selectButton(element);
  loadCalendar();
}
async function loadCalendar() {
  const serial = nextSerial('calendar');
  const month = state.month;
  $('calendarMonth').textContent = month.replace('-', '年') + '月';
  $('weekStrip').replaceChildren();
  const target = $('calList');
  target.replaceChildren(notice('加载日历…'));
  try {
    const category = state.calendarType;
    const response = await mobileApi.request('/calendar', { params: {
      ...state.scope, month, type: ['reg', 'js'].includes(category) ? 'all' : category,
      space_code: category === 'js' ? '320000' : state.scope.space_code
    } });
    if (!current('calendar', serial)) return;
    state.calendarNotice = response;
    state.calendarEntries = list(response.data?.milestones).filter(item => typeof item.date === 'string'
      && item.date.startsWith(month + '-')
      && (category !== 'js' || item.is_js !== false)
      && (category !== 'reg' || ['reg', 'tcm'].includes(item.type)));
    renderCalendar();
  } catch (error) {
    if (current('calendar', serial)) target.replaceChildren(notice(message(error), '', loadCalendar));
  }
}
function renderCalendar() {
  const entries = state.calendarEntries;
  const days = [...new Set(entries.map(item => item.date))].sort();
  const makeDay = (id, label, number) => {
    const item = button('', () => { state.calendarDay = id; renderCalendar(); },
      'day-cell' + (state.calendarDay === id ? ' active' : ''));
    item.append(node('span', 'day-wk', label), node('span', 'day-num', number), node('span', 'day-dot has'));
    return item;
  };
  $('weekStrip').replaceChildren(makeDay('all', '全部', '本月'),
    ...days.map(day => makeDay(day, '星期' + '日一二三四五六'[new Date(day + 'T12:00:00').getDay()], day.slice(-2))));
  const filtered = entries.filter(item => state.calendarDay === 'all' || item.date === state.calendarDay);
  const response = state.calendarNotice;
  $('calList').replaceChildren(...[overlapStatus(response), ...filtered.map(milestoneCard),
    !filtered.length && fallbackEmpty(response, '这个月没有匹配的节点。')].filter(Boolean));
}
function milestoneCard(item) {
  const watchlist = mobileApi.readLocal('milestones', []);
  const reminder = watchlist.includes(item.milestone_id);
  const watch = button(reminder ? '✓ 已关注' : '关注此节点', () => {
    try {
      const updated = reminder ? watchlist.filter(id => id !== item.milestone_id) : [...watchlist, item.milestone_id];
      mobileApi.writeLocal('milestones', updated);
      renderCalendar();
      toast(reminder ? '已取消本机关注' : '已在本机标记关注');
    } catch (error) { toast(message(error)); }
  }, 'remind-btn' + (reminder ? ' on' : ''));
  const displayDate = item.date_precision === 'estimated_month' ? item.date.slice(0, 7) + '（预计月份）' : item.date;
  return node('article', 'card cal-card', node('div', 'cal-top',
    pill(item.badge_label || '关键节点', item.type === 'patent' ? 'indigo' : 'teal'), watch),
    node('div', 'cal-title', item.title),
    node('div', 'cal-meta', node('span', '', [displayDate, item.org_name].filter(Boolean).join(' · ')),
      item.version_id && button('原件 ›', () => openProvenance(item.version_id))));
}

function setAiMode(mode) {
  state.mode = mode === 'deep' ? 'deep_synthesis' : 'structured_ontology';
  selectButton($(mode === 'deep' ? 'modeDeep' : 'modeQuery'));
  const hint = $('aiModeHint');
  if (hint) hint.textContent = mode === 'deep' ? '围绕一个问题综合证据与线索' : '查询对象、事件和可核对的计数';
}
function resetChat() {
  state.conversation = null;
  state.chatTurn++;
  $('recommendBox').style.display = '';
  $('chatFeed').replaceChildren(node('div', 'ai-greeting', node('h2', '', '有什么我能帮您的吗？'),
    node('p', '', '输入问题，查看事实、线索与引用原件。')));
  document.querySelector('.ai-send-btn').disabled = false;
}
function runDemoAsk(key) {
  if (key === 'mech_glp1') return evaluateMechanism(sampleQuestions[key]);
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
  const turn = ++state.chatTurn;
  const feed = $('chatFeed');
  if (!state.conversation) feed.replaceChildren();
  $('recommendBox').style.display = 'none';
  const send = document.querySelector('.ai-send-btn');
  send.disabled = true;
  const output = node('div', 'bubble-ai', notice('正在查找相关证据…'));
  feed.append(node('div', 'bubble-user', query), output);
  output.scrollIntoView({ block: 'nearest' });
  try {
    const response = await mobileApi.request('/ask', { body: {
      query, mode: state.mode, conversation_id: state.conversation, space_code: state.scope.space_code
    } });
    if (turn !== state.chatTurn) return;
    const answer = response.data || {};
    state.conversation = answer.conversation_id || null;
    const citations = new Map(list(answer.citations).map(item => [item.id, item]));
    const citationButton = (id, label) => {
      const citation = citations.get(id);
      return citation?.version_id ? button(label || citation.label || '查看原件', () => openProvenance(citation.version_id), 'cite-btn') : null;
    };
    const passages = values => node('ul', 'ai-list', list(values).map(part =>
      node('li', '', part.text, list(part.citation_ids).map(id => citationButton(id)))));
    const facts = list(answer.facts);
    const clues = list(answer.clues);
    output.replaceChildren(...[overlapStatus(response), answer.routed_engine && node('div', 'ai-trust-head',
      answer.routed_engine, checkBadge(answer.biocheck_status)),
      facts.length && nature('fact'), facts.length && passages(facts),
      clues.length && nature('clue'), clues.length && passages(clues),
      !facts.length && !clues.length && fallbackEmpty(response, '暂未找到可展示的结论。'),
      citations.size && node('div', 'source-carousel', [...citations.keys()].map(id => citationButton(id))),
      (facts.length || clues.length) && button('把此问题转为活专题', () => openMcpBuilder(query))
    ].filter(Boolean));
  } catch (error) {
    if (turn === state.chatTurn) output.replaceChildren(notice(message(error), '', () => askRadar(query)));
  } finally {
    if (turn === state.chatTurn) send.disabled = false;
  }
}

function openSearch() {
  openLayer('searchOverlay');
  $('searchResults').replaceChildren(notice('输入对象名称、别名或登记号。'));
  $('searchInput').focus();
}
function closeSearch() { nextSerial('search'); closeLayer('searchOverlay'); }
async function submitSearch(event) {
  event?.preventDefault();
  const q = $('searchInput').value.trim();
  if (!q) return;
  $('searchInput').blur();
  const serial = nextSerial('search');
  const target = $('searchResults');
  target.replaceChildren(notice('搜索中…'));
  try {
    const response = await mobileApi.request('/objects/search', { params: { ...state.scope, q, limit: 20 } });
    if (!current('search', serial)) return;
    const candidates = list(response.data?.items || response.data?.candidates);
    const rows = candidates.map(item => {
      const detail = button(item.name || item.object_id, () => openObjectPage(item.object_id), 'card result-button');
      detail.append(node('div', 'inline-status', [item.object_layer, ...list(item.aliases)].filter(Boolean).join(' · ')));
      return detail;
    });
    target.replaceChildren(...[overlapStatus(response), ...rows,
      !rows.length && fallbackEmpty(response, '没有匹配的对象。')].filter(Boolean));
  } catch (error) {
    if (current('search', serial)) target.replaceChildren(notice(message(error), '', submitSearch));
  }
}
async function openObjectPage(id) {
  if (!id) return;
  const serial = nextSerial('object');
  const target = $('objPageBody');
  $('objPageTitle').textContent = '对象档案';
  state.object = null;
  openLayer('objectOverlay');
  target.replaceChildren(notice('加载对象档案…'));
  try {
    const response = await mobileApi.request('/objects/' + encodeURIComponent(id), { params: state.scope });
    if (!current('object', serial)) return;
    const data = response.data;
    if (response.status === 'ambiguous') {
      target.replaceChildren(notice('有多个对象候选。'), ...list(data?.items || data?.candidates).map(item =>
        button(item.name || item.object_id, () => openObjectPage(item.object_id), 'card result-button')));
    } else if (!statusHasDetails(response) || data?.header?.object_id !== id) {
      target.replaceChildren(notice('暂未找到与该编号相符的对象档案。'));
    } else {
      state.object = data;
      renderObjectLayer(data.header.object_layer === 'L3' ? 'L3' : 'L1', overlapStatus(response));
    }
  } catch (error) {
    if (current('object', serial)) target.replaceChildren(notice(message(error), '', () => openObjectPage(id)));
  }
}
function closeObjectPage() { nextSerial('object'); closeLayer('objectOverlay'); }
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
function renderObjectLayer(layer, coverage = null) {
  const data = state.object;
  if (!data) return;
  $('objPageTitle').textContent = data.header.name_cn || data.header.name_en || '对象档案';
  const tabs = node('div', 'layer-tabs', [['L1', '成分'], ['L2', '在研'], ['L3', '产品']].map(([key, name]) => {
    const tab = button(key + ' ' + name, () => renderObjectLayer(key, coverage), 'layer-tab' + (key === layer ? ' active' : ''));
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

async function loadMedia(target, key, title) {
  function unavailable() { target.replaceChildren(node('div', 'inline-status', '原图暂不可用。')); }
  try {
    const src = await mobileApi.request('/media/' + encodeURIComponent(key));
    if (typeof src !== 'string' || !src.startsWith('data:image/')) return unavailable();
    const image = node('img', 'source-image');
    image.loading = 'lazy';
    image.decoding = 'async';
    image.src = src;
    image.alt = title;
    image.addEventListener('error', unavailable);
    target.replaceChildren(image);
  } catch { unavailable(); }
}
async function openProvenance(id) {
  if (!id) return;
  const serial = nextSerial('provenance');
  const target = $('provSheetContent');
  const heading = node('div', 'sheet-head', node('strong', '', '原件溯源'), button('关闭', closeProvenance));
  openLayer('provBackdrop');
  target.replaceChildren(heading, notice('加载原件信息…'));
  try {
    const response = await mobileApi.request('/provenance/' + encodeURIComponent(id));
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
      (data.quoted_excerpt || data.excerpt) && node('blockquote', 'provenance-excerpt', data.quoted_excerpt || data.excerpt));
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
      const mediaBox = node('div');
      details.append(node('figure', 'evidence-figure', mediaBox,
        node('figcaption', 'inline-status', media.caption || (media.page_no ? '第 ' + media.page_no + ' 页' : '来源配图'))));
      loadMedia(mediaBox, media.media_sha256, media.caption || '来源配图');
    }
    target.replaceChildren(heading, details);
  } catch (error) {
    if (current('provenance', serial)) target.replaceChildren(heading, notice(message(error), '', () => openProvenance(id)));
  }
}
function closeProvenance() { nextSerial('provenance'); closeLayer('provBackdrop'); }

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
    if (!event.isPrimary) {
      tap = null;
      return;
    }
    if (!(event.target instanceof Element) || event.button !== 0 || reducedMotion.matches
      || event.target.closest('input, textarea, select, [contenteditable="true"], :disabled')) return;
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

function openSettings() {
  $('apiAddress').value = mobileApi.readLocal('lastOrigin', mobileApi.defaultOrigin) || mobileApi.defaultOrigin;
  $('connectStatus').textContent = '';
  openLayer('settingsOverlay');
}
function closeSettings() { $('password').value = ''; closeLayer('settingsOverlay'); }
async function connectApi(event) {
  event.preventDefault();
  const status = $('connectStatus');
  const submit = $('connectButton');
  status.textContent = '正在连接…';
  submit.disabled = true;
  try {
    const user = await mobileApi.connect($('apiAddress').value, $('username').value.trim(), $('password').value);
    $('password').value = '';
    state.scope = { ...fallbackScope, space_code: user?.default_space || fallbackScope.space_code };
    refreshConnection(state.tab);
    closeSettings();
    toast('登录成功');
  } catch (error) {
    status.textContent = message(error);
  } finally {
    submit.disabled = false;
  }
}
function setDemoMode() {
  mobileApi.enableDemo();
  state.scope = { ...fallbackScope, ...mobileApi.readLocal('scope', {}) };
  refreshConnection(state.tab);
  closeSettings();
  toast('已切回内置演示');
}
function refreshConnection(targetTab = 'pulse') {
  resetInAppNotifications();
  for (const channel of ['scope', 'pulse', 'topics', 'calendar', 'radar', 'search', 'object', 'provenance', 'recipe']) {
    nextSerial(channel);
  }
  state.scopeOptions = null;
  state.topic = '';
  state.topicView = 'recommended';
  state.topicOffset = 0;
  state.reportCursors = [null];
  state.pulsePage = 1;
  state.month = mobileApi.connected ? localMonth() : demoMonth;
  state.calendarDay = 'all';
  $('environmentBadge').textContent = mobileApi.connected ? '已登录 · ' + mobileApi.account
    : mobileApi.demo ? '演示模式 · 样例数据' : '尚未登录';
  if (mobileApi.backendDemo) $('environmentBadge').textContent += ' · 合成测试数据';
  document.body.classList.toggle('content-backend', mobileApi.contentBackend);
  document.querySelector('.digest-title').firstChild.textContent = mobileApi.contentBackend ? '📡 快讯 ' : '📡 今日重要事件 ';
  document.querySelector('.digest-sub').textContent = mobileApi.contentBackend ? '引用可查' : '原件可查';
  nextSerial('content');
  nextSerial('generated-feed');
  if ($('contentOverlay')) closeContentPanel();
  generatedFeed.mine = false;
  generatedFeed.cursors = [null];
  generatedFeed.page = 1;
  $('pulseSubTabs').hidden = false;
  closeProvenance();
  closeObjectPage();
  closeSearch();
  closeMcpBuilder();
  resetChat();
  renderScopeLabel();
  if (mobileApi.contentBackend) {
    $('scopeLabel').textContent = '全部内容';
    $('digestScopeTag').textContent = '平台快讯';
  }
  renderProfile();
  switchTab(targetTab);
}
window.bioBack = function () {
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
refreshConnection();
setupTouchFeedback();
if (!mobileApi.demo) openSettings();
