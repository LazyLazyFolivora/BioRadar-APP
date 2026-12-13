'use strict';

// Store routes, not detached DOM: returning refetches data with fresh request guards.
let readerTrail = [], readerRoutePending = false;
function readerRoute(key, render) {
  if (readerTrail[readerTrail.length - 1]?.key !== key) readerTrail.push({ key, render });
  readerRoutePending = true;
}
function backContentPanel() {
  if (readerTrail.length > 1) {
    readerTrail.pop();
    const previous = readerTrail.pop(); previous.render();
  } else closeContentPanel();
}
function readerTabs(selected, change, topics = false, personalLabel = '我的定制专题') {
  return node('nav', 'reader-tabs', ...[['recommended', topics ? '官方精选' : '推荐快讯'], ['mine', topics ? personalLabel : '我的快讯']].map(([key, label]) => {
    const control = button(label, () => change(key), key === selected ? 'active' : '');
    control.setAttribute('aria-pressed', String(key === selected)); return control;
  }));
}
function goToMyContent(kind) {
  if (kind === 'brief') {
    generatedFeed.mine = true; generatedFeed.cursors = [null]; generatedFeed.page = 1;
    if (state.tab === 'pulse' && $('contentOverlay').classList.contains('open')) {
      $('appBody').scrollTop = 0;
      closeContentPanel();
    } else {
      closeContentPanel();
      switchTab('pulse');
    }
  } else {
    closeContentPanel();
    state.topicView = 'mine'; state.topicOffset = 0; selectTopic('');
  }
}
function openResearchComposer(kind = 'brief', template = null, retry = null) {
  if (kind === 'topic_report') return mobileApi.hostedTopics
    ? openHostedTopicComposer(template?.prompt || '') : openTopicComposer(template);
  readerRoute('compose:' + (retry?.job_id || kind), () => openResearchComposer(kind, template, retry));
  const serial = openContentPanel(retry ? '重试快讯' : '定制快讯');
  const prompt = node('textarea', 'form-field'); prompt.id = 'briefPrompt'; prompt.rows = 5; prompt.maxLength = 4000;
  prompt.value = retry?.brief_request?.prompt || template?.prompt || '';
  prompt.placeholder = '例如：最近一周 ADC 药物有哪些值得关注的监管进展？';
  const period = node('select', 'form-field'); period.id = 'briefPeriod';
  for (const [value, text] of [['1','今天'],['7','近 7 天'],['30','近 30 天'],['custom','选择日期']]) {
    const option = node('option', '', text); option.value = value; period.append(option);
  }
  const start = node('input', 'form-field'), end = node('input', 'form-field');
  start.type = end.type = 'date'; start.id = 'briefStart'; end.id = 'briefEnd';
  const dates = node('div', 'reader-date-fields', libraryField('开始日期', start, 'briefStart'), libraryField('结束日期', end, 'briefEnd'));
  const today = new Date(Date.now()+8*3600000).toISOString().slice(0,10);
  period.onchange = () => {
    dates.hidden = period.value !== 'custom';
    const days = Number(period.value);
    if (days) { start.value = new Date(Date.parse(today+'T00:00:00Z')-(days-1)*86400000).toISOString().slice(0,10); end.value = today; }
    updateSummary();
  };
  const automatic = node('input'); automatic.type = 'checkbox'; automatic.id = 'researchAutomatic';
  const frequency = node('select', 'form-field'); frequency.id = 'researchFrequency';
  for (const [value, text] of [['daily','每天'],['weekly','每周']]) { const option=node('option','',text);option.value=value;frequency.append(option); }
  frequency.value = 'daily';
  const weekday=node('select','form-field');weekday.id='researchWeekday';
  [...'一二三四五六日'].forEach((day,index)=>{const option=node('option','','星期'+day);option.value=index;weekday.append(option);});
  const time=node('input','form-field');time.type='time';time.value='09:00';time.id='researchTime';
  const dayField=libraryField('星期',weekday,weekday.id);
  const recurring=node('div','',libraryField('更新频率',frequency,frequency.id),dayField,libraryField('提交时间（北京时间）',time,time.id));
  const summary=node('p','inline-status');
  const title=node('input','form-field');title.maxLength=200;title.value=retry?.brief_request?.title || template?.title || '';title.placeholder='不填则根据需求自动命名';
  const status=node('div','notice content-form-status');status.setAttribute('role','status');
  let requestId='', fingerprint='';
  const originalStart = readerDate(retry?.window?.start), originalEnd = readerDate(retry?.window?.end);
  const originalDates = originalStart && originalEnd && originalStart < originalEnd
    ? { start: readerTime(originalStart, true), end: readerTime(new Date(originalEnd.getTime() - 1), true) } : null;
  const submit=button('开始生成',async()=>{
    const days=(Date.parse(end.value)-Date.parse(start.value))/86400000+1;
    if(prompt.value.trim().length<2){status.textContent='请填写需要研究的问题。';return;}
    if(!start.value||!end.value||!Number.isInteger(days)||days<1){status.textContent='请选择有效日期，开始日期不能晚于结束日期。';return;}
    if(automatic.checked && (days>365 || !/^\d{2}:\d{2}$/.test(time.value))){status.textContent='自动更新请选择有效时间和 1～365 天的资料范围。';return;}
    const [hour,minute]=time.value.split(':').map(Number);
    const unchanged = originalDates?.start === start.value && originalDates?.end === end.value;
    const payload={kind,prompt:prompt.value.trim(),title:title.value.trim(),scope:template?.scope || {},
      ...(!unchanged ? {date_range:{start:start.value,end:end.value}} : {}),lookback_days:Math.min(days,365),
      ...(retry ? {retry_job_id:retry.job_id} : {}),
      ...(template?.topic_id ? {template_id:template.topic_id} : {}),
      schedule:automatic.checked ? {enabled:true,frequency:frequency.value,weekday:Number(weekday.value),hour,minute,lookback_days:days} : null};
    const next=JSON.stringify(payload);
    if(next!==fingerprint){fingerprint=next;requestId=requestUuid();}
    submit.disabled=true;submit.classList.add('is-working');status.textContent='正在提交…';
    try{
      const response=await mobileApi.request('/research/start',{body:{...payload,request_id:requestId}});
      if(!current('content',serial))return;
      acceptBriefSubmission(response.data?.job);
    }catch(error){if(current('content',serial)){status.textContent=message(error);submit.disabled=false;submit.classList.remove('is-working');}}
  },'primary-btn');
  function updateSummary(){
    recurring.hidden=!automatic.checked;dayField.hidden=frequency.value!=='weekly';
    const days=(Date.parse(end.value)-Date.parse(start.value))/86400000+1;
    submit.textContent=automatic.checked?'生成并开启定时更新':retry?'重试生成':'开始生成';
    summary.textContent=automatic.checked ? '现在生成第一篇；之后按计划提交，每次查询最近 '+(days>0?days:'—')+' 天。完成后在应用内提醒。'
      : '本次生成一篇，完成后在“我的”中查看，并通过应用内通知提醒。';
  }
  automatic.onchange=frequency.onchange=start.onchange=end.onchange=updateSummary;
  period.value='7';period.onchange();
  if (originalDates) { period.value = 'custom'; start.value = originalDates.start; end.value = originalDates.end; period.onchange(); }
  const options=node('details','reader-options',node('summary','','更多设置（选填）'),libraryField('名称',title,'researchTitle'),
    !retry && node('label','reader-auto-toggle',automatic,' 定时生成我的快讯'),!retry && recurring);
  libraryBody($('contentBody'), retry && notice(briefFailureText(retry)),
    libraryField('你想了解什么？',prompt,prompt.id),libraryField('资料时间范围（北京时间）',period,period.id),dates,
    options,submit,summary,status);
}

function openTopicComposer(template = null) {
  readerRoute('compose:topic_report', () => openTopicComposer(template));
  const serial = openContentPanel('定制专题');
  const prompt = node('textarea', 'form-field'); prompt.id = 'topicPrompt'; prompt.rows = 5; prompt.maxLength = 4000;
  prompt.value = template?.prompt || '';
  prompt.placeholder = '例如：比较 ADC 领域主要公司的管线进展，分析竞争差异和需要跟踪的风险。';
  const title = node('input', 'form-field'); title.id = 'topicTitle'; title.maxLength = 200;
  title.placeholder = '不填则根据需求自动命名'; title.value = template?.title || '';
  const extra = node('textarea', 'form-field'); extra.id = 'topicExtra'; extra.rows = 3; extra.maxLength = 2000;
  extra.placeholder = '例如：重点关注中国市场，比较临床进展与商业化风险。';
  const start = node('input', 'form-field'), end = node('input', 'form-field');
  start.type = end.type = 'date'; start.id = 'topicStart'; end.id = 'topicEnd';
  const status = node('div', 'notice content-form-status'); status.setAttribute('role', 'status');
  let requestId = '', fingerprint = '';
  const submit = button('提交生成', async () => {
    if (prompt.value.trim().length < 2) { status.textContent = '请填写你想研究的问题。'; prompt.focus(); return; }
    if ((start.value || end.value) && (!start.value || !end.value || start.value > end.value)) {
      status.textContent = '请填写完整的资料时间范围，开始日期不能晚于结束日期。'; return;
    }
    const payload = { kind: 'topic_report', prompt: prompt.value.trim(), title: title.value.trim(),
      additional_requirements: extra.value.trim(), scope: template?.scope || {},
      ...(template?.topic_id ? { template_id: template.topic_id } : {}),
      ...(start.value ? { date_range: { start: start.value, end: end.value } } : {}) };
    const next = JSON.stringify(payload);
    if (next !== fingerprint) { fingerprint = next; requestId = requestUuid(); }
    submit.disabled = true; submit.classList.add('is-working'); status.textContent = '正在提交…';
    try {
      const response = await mobileApi.request('/research/start', { body: { ...payload, request_id: requestId } });
      if (!current('content', serial)) return;
      if (!response.data?.job?.job_id) throw new Error('未收到生成任务，请重试提交。');
      goToMyContent('topic_report');
      toast('已提交，请稍等。完成后会在应用内通知你。');
    } catch (error) {
      if (current('content', serial)) { status.textContent = message(error); submit.disabled = false; submit.classList.remove('is-working'); }
    }
  }, 'primary-btn');
  $('contentBody').replaceChildren(node('p', 'reader-intro', '告诉我们你想研究什么，系统会检索资料并生成一篇专题报告。'),
    libraryField('你想看什么专题？', prompt, prompt.id), libraryField('专题名称（选填）', title, title.id),
    node('details', 'reader-options', node('summary', '', '更多要求（选填）'), libraryField('补充要求', extra, extra.id),
      node('p', 'inline-status', '资料时间范围可以不选；如需限定时期，请填写以下日期（北京时间）。'),
      node('div', 'reader-date-fields', libraryField('开始日期', start, start.id), libraryField('结束日期', end, end.id))),
    node('p', 'inline-status', '提交后到“我的专题”查看进度。完成后可直接阅读，并收到应用内通知。'), submit, status);
}

function officialTopicRow(topic) {
  const row = button('', () => openOfficialTopic(topic), 'official-row');
  row.dataset.topic = topic.topic_id;
  if (Number.isInteger(topic.cover)) row.dataset.cover = String(topic.cover);
  row.append(node('span','official-copy', node('strong','',topic.label),
    node('small','',topic.description || list(topic.labels).join('、'))),
    node('span','official-arrow','›'), node('span','official-art'));
  return row;
}

function recommendedReport(report, read) {
  const card = button('', read, 'recommended-report');
  card.setAttribute('aria-label', '阅读专题');
  card.append(node('span','recommended-head',node('strong','','推荐专题'),node('small','','可阅读 ›')),
    node('strong','recommended-title',report.title),node('span','recommended-copy',report.lead || report.summary),
    node('span','recommended-tags', ...list(report.tags).slice(0,4).map(tag => pill(tag))),
    node('span','recommended-time',report.is_demo && pill('示例资讯'),readerTime(report.published_at)));
  return card;
}

function readerTopicCard(item, mine) {
  const report = item.latest_report, job = item.latest_job;
  const pending = ['queued', 'running'].includes(job?.status), failed = job?.status === 'failed';
  const read = () => openGeneratedArticle(report.doc_id || report.id, true);
  if (report && !mine && !report.withdrawn) return recommendedReport(report, read);
  const cover = report?.cover_media_sha256 ? node('div', 'article-cover') : null;
  if (cover) loadMedia(cover, report.cover_media_sha256, report.cover_media?.caption || '来源配图');
  const heading = report && !mine ? report.title : (item.title || item.label);
  const publication = ({ pending: '待平台审核', rejected: '暂未选入推荐', approved: '已审核，待上架',
    published: '已进入平台推荐', withdrawn: '已从平台推荐下架', draft: '待平台上架' })[item.publication_status] || '尚未公开';
  const retry = button('重试生成', async () => {
    retry.disabled = true; retry.classList.add('is-working');
    try {
      await mobileApi.request('/topics/' + encodeURIComponent(item.topic_id) + '/runs', { body: {} });
      if (state.tab === 'topics' && !state.topic && state.topicView === 'mine') renderReaderTopics(true);
      toast('已重新提交，完成后会在应用内通知你。');
    } catch (error) { toast(message(error)); retry.disabled = false; retry.classList.remove('is-working'); }
  });
  const card = node('article', 'card content-article topic-reader-card',
    node('div', 'topic-card-meta', node('span', 'inline-status', mine ? '我的定制' : '推荐专题'),
      pending ? processingStatus(job.status === 'queued' ? '排队中' : '正在生成') :
        node('span', failed ? 'content-failure' : 'inline-status', failed ? '本次生成未完成' : report ? '可阅读' : '尚未生成')),
    report ? button(heading, read, 'text-button content-title') : node('h3', 'content-title', heading),
    cover,
    node('p', 'content-preview', report?.lead || report?.summary || item.prompt),
    pending && node('div', 'topic-generation-panel',
      node('p', '', job.status === 'queued' ? '任务已提交，正在等待处理。' : '正在检索资料、整理分析依据。'),
      node('p', 'inline-status', '完成后，这张卡片会出现“阅读专题”。你可以先浏览其他内容，完成后会收到应用内通知。')),
    failed && node('p', 'inline-status', '需求已保留，可以重试生成。' + (report ? '已有报告仍可阅读。' : '')),
    report?.is_demo && node('span', 'tag', '演示数据'),
    report?.withdrawn && notice('此报告已撤回，打开可查看说明。', 'coverage'),
    report?.has_correction && !report?.withdrawn && node('p', 'inline-status', '报告有更正，请查看正文说明。'),
    report && node('p', 'inline-status', readerTime(report.published_at)),
    node('div', 'form-row content-actions', report && button(pending || failed ? '阅读已有报告' : '阅读专题', read, 'primary-btn'),
      mine && !pending && (failed || !report) && retry),
    mine && report && node('details','topic-publication-note',node('summary','','公开状态'),node('p','',publication)),
    mine && report && button('历史报告与设置', () => selectTopic(item.topic_id), 'text-button'));
  if (report) card.addEventListener('click', event => {
    if (!event.target.closest('button,details,a')) read();
  });
  card.dataset.topicId = item.topic_id;
  return card;
}

function openSubscriptionManager() {
  readerRoute('subscriptions', openSubscriptionManager);
  openContentPanel('订阅管理');
  $('contentBody').append(node('section', 'card settings-links',
    button('快讯主题', () => openMySubscriptions('brief')),
    button('专题', () => openMySubscriptions('topic_report')),
    button('定时生成计划', () => openBriefChannels())));
}

async function openMySubscriptions(kind='brief', offset=0){
  readerRoute('subscriptions:'+kind+':'+offset,()=>openMySubscriptions(kind,offset));
  const serial=openContentPanel('关注的主题'),body=$('contentBody');body.replaceChildren(notice('加载中…'));
  try{
    const followed=await mobileApi.request('/topic-library/following',{params:{kind,offset,limit:20}});
    if(!current('content',serial))return;
    const publicItems=list(followed.data.items);
    libraryBody(body,node('div','reader-tabs', ...[['brief','快讯主题'],['topic_report','专题']].map(
      ([type,label]) => button(label, () => openMySubscriptions(type), kind === type ? 'active' : ''))),
      node('p','inline-status','平台发布新文章时会在应用内通知你。'),
      ...publicItems.map(item=>node('article','card content-article',button(item.title,()=>openLibraryTopic(item.topic_id),'text-button content-title'))),
      !publicItems.length&&notice('还没有关注主题。'),button('发现主题',()=>openTopicLibrary(kind)),
      node('div','form-row content-actions',offset>0&&button('上一页',()=>openMySubscriptions(kind,Math.max(0,offset-20))),
        followed.data.next_offset!=null&&button('下一页',()=>openMySubscriptions(kind,followed.data.next_offset))));
  }catch(error){if(current('content',serial))body.replaceChildren(notice(message(error),'',()=>openMySubscriptions(kind,offset)));}
}

let rootProgressCleanup=null;
function watchRootJobs(active, jobs, changed, params, retryOnLoad = false){
  if(!active())return;
  rootProgressCleanup?.();rootProgressCleanup=null;
  if(!retryOnLoad && !jobs.some(j=>['queued','running'].includes(j.status)))return;
  const signature=items=>JSON.stringify(items.map(j=>[j.job_id,j.status,j.result_id]));
  rootProgressCleanup=refreshWhileVisible(active,async()=>{
    try{const response=await mobileApi.request('/jobs',{params});
      const updates=list(response.data).filter(j=>j.kind==='brief');
      if (generatedFeed.submitted && !updates.some(job => job.job_id === generatedFeed.submitted.job_id)) return;
      if(active()&&(retryOnLoad||signature(updates)!==signature(jobs)))changed(updates);
    }catch(_){/* Keep the last known state until the next refresh. */}
  },5000);
}

function hostedJobKey() {
  return 'hostedTopicJobs:' + mobileApi.serverOrigin + ':' + mobileApi.accountId;
}

function openHostedTopicComposer(initial = '') {
  const serial = openContentPanel('定制专题');
  const query = node('textarea', 'form-field');
  query.rows = 5; query.maxLength = 4000; query.value = initial;
  query.placeholder = '例如：持续跟踪 ADC 新药的临床进展，每月汇总一次';
  const status = node('p', 'notice content-form-status');
  status.setAttribute('role', 'status');
  const submit = button('提交定制', async () => {
    if (!query.value.trim()) { status.textContent = '请填写需要追踪的主题。'; query.focus(); return; }
    submit.disabled = true;
    const key = hostedJobKey();
    try {
      const result = await mobileApi.request('/custom-topics', {body:{query:query.value.trim()}});
      if (key !== hostedJobKey()) return;
      const pending = list(mobileApi.readLocal(key, []));
      try { mobileApi.writeLocal(key, [result.data.job_id, ...pending].slice(0, 30)); }
      catch (_) { toast('任务已提交，本机暂无法保存进度编号。'); }
      if (current('content', serial)) goToMyContent('topic_report');
    } catch (error) {
      if (current('content', serial)) { status.textContent = message(error); submit.disabled = false; }
    }
  }, 'primary-btn');
  $('contentBody').replaceChildren(libraryField('追踪需求', query, 'hostedTopicQuery'), submit, status);
}

function hostedResultBlocks(result, showCoverage = true) {
  const citations = list(result?.citations);
  const byCard = new Map(), byNumber = new Map();
  citations.forEach((citation, index) => {
    if (citation.id || citation.citation_id) byCard.set(citation.id || citation.citation_id, [index + 1]);
    byNumber.set(index + 1, [index + 1]);
  });
  const source = number => {
    const item = citations[number - 1];
    const label = '[' + number + ']';
    if (item?.version_id && item.provenance_proof) {
      return button(label, () => openProvenance(item.version_id, item.provenance_proof), 'cite-btn');
    }
    const url = item?.source_url || item?.url;
    const link = socialSource(url);
    if (link) { link.textContent = label; link.className = 'cite-btn'; return link; }
    return item?.version_id ? button(label, () => openProvenance(item.version_id), 'cite-btn')
      : node('span', 'article-footnote', label);
  };
  return [
    showCoverage && result?.coverage_statement && notice(result.coverage_statement, 'coverage'),
    ...renderDocumentBlocks({blocks: result?.answer_blocks || result?.blocks, citations}, byCard, byNumber, source),
    citations.length && node('div', 'source-carousel', ...citations.map((citation, index) =>
      node('span', '', source(index + 1), citation.label || citation.title)))
  ].filter(Boolean);
}

async function openHostedTopic(id, title) {
  readerRoute('hosted:' + id, () => openHostedTopic(id, title));
  const serial = openContentPanel(title);
  const body = $('contentBody');
  body.replaceChildren(notice('正在加载专题…'));
  try {
    const {data} = await mobileApi.request('/custom-topics/' + encodeURIComponent(id));
    if (!current('content', serial)) return;
    const blocks = hostedResultBlocks(data.result);
    libraryBody(body,
      data.trigger?.on_new_card && node('p', 'inline-status', '有匹配的新卡片时更新'),
      data.trigger?.period && node('p', 'inline-status', data.trigger.period === 'weekly' ? '每周更新' : '每月更新'),
      data.next_run_at && node('p', 'inline-status', '下次更新 ' + readerTime(data.next_run_at)),
      data.last_update_error && notice(data.last_update_error),
      ...blocks, !blocks.length && notice('暂时没有可阅读的结果。'));
  } catch (error) {
    if (current('content', serial)) body.replaceChildren(notice(message(error), '', () => openHostedTopic(id, title)));
  }
}

async function openOfficialTopic(topic, label = '', page = 1) {
  const serial = openContentPanel(topic.label);
  const body = $('contentBody');
  body.replaceChildren(notice('正在加载专题内容…'));
  try {
    const response = await mobileApi.request('/feed', {params:{
      topic_id: topic.topic_id, page, page_size: 20, ...(label ? {label} : {})
    }});
    if (!current('content', serial)) return;
    const filters = node('div', 'entity-tags reader-filter-list', ...['', ...list(topic.labels)].map(value => {
      const control = button(value || '全部', () => openOfficialTopic(topic, value), value === label ? 'chip-filter active' : 'chip-filter');
      control.setAttribute('aria-pressed', String(value === label));
      return control;
    }));
    const items = list(response.data?.items);
    libraryBody(body, filters, ...items.map(item => generatedArticleCard(item)),
      !items.length && notice('暂时没有可阅读的内容。'),
      node('div','form-row content-actions', page > 1 && button('上一页', () => openOfficialTopic(topic,label,page-1)),
        response.data?.next_page && button('下一页',()=>openOfficialTopic(topic,label,response.data.next_page))));
  } catch (error) {
    if (current('content', serial)) body.replaceChildren(notice(message(error), '', () => openOfficialTopic(topic, label, page)));
  }
}

function mountHostedTopics(target, serial) {
  const key = hostedJobKey();
  const active = () => key === hostedJobKey() && current('topics', serial) && target.isConnected;
  const refresh = async () => {
    try {
      const pending = list(mobileApi.readLocal(key, []));
      const [topics, ...jobs] = await Promise.all([
        mobileApi.request('/custom-topics'),
        ...pending.map(id => mobileApi.request('/custom-topics/jobs/' + encodeURIComponent(id)).catch(() => null))
      ]);
      if (!active()) return;
      const own = list(topics.data?.items).filter(topic => topic.visibility === 'private');
      const finished = new Set(own.map(topic => topic.topic_id));
      const working = jobs.filter(job => job && !finished.has(job.data.topic_id));
      if (pending.length && jobs.some(job => job && finished.has(job.data.topic_id))) {
        const resolved = new Set(jobs.filter(job => job && finished.has(job.data.topic_id)).map(job => job.data.job_id));
        try { mobileApi.writeLocal(key, list(mobileApi.readLocal(key, [])).filter(id => !resolved.has(id))); }
        catch (_) { /* Keep the list readable even if browser storage is unavailable. */ }
      }
      libraryBody(target, ...working.map(({data}) => node('p', 'notice', data.status === 'failed'
        ? (data.error || '专题创建失败') : '正在创建定制专题…')),
      jobs.some(job => !job) && notice('部分专题进度暂不可用。'),
      ...own.map(topic => node('article', 'card content-article',
        button(topic.title, () => openHostedTopic(topic.topic_id, topic.title), 'text-button content-title'))));
    } catch (error) {
      if (active()) target.replaceChildren(notice(message(error), '', refresh));
    }
  };
  void refresh();
  return refreshWhileVisible(active, refresh, 5000);
}

async function renderReaderTopics(background = false, loaded = null){
  const serial=nextSerial('topics'),body=$('reportList'),id=state.topic;
  const view=state.topicView||'recommended',offset=state.topicOffset;
  const cursor=state.reportCursors[state.reportCursors.length - 1];
  rootProgressCleanup?.(); rootProgressCleanup = null;
  if (!background) body.replaceChildren(notice('加载专题…'));
  try{
    if(!id){
      const params = {directory:true,view,limit:8,offset};
      const response = loaded || await mobileApi.request('/topics',{params});
      if(!current('topics',serial))return;
      const items = list(response.data.live_topics);
      const official = list(response.data.official_topics);
      const banner = response.data.judgment_banner;
      const hosted = view === 'mine' && mobileApi.hostedTopics ? node('section', '', notice('正在加载定制专题…')) : null;
      libraryBody(body,readerTabs(view,key=>{state.topicView=key;state.topicOffset=0;renderReports();}, true,
        response.data.personal_topics_label),
        view === 'recommended' && !offset && (banner || official.length) &&
          node('section','official-list', ...[banner, ...official].filter(Boolean).map(officialTopicRow)),
        hosted,
        ...items.map(item=>readerTopicCard(item,view==='mine')),
        !hosted&&!items.length&&(view==='mine'||(!banner&&!official.length))&&notice(view==='mine'?'还没有定制专题。点击右上角“定制专题”，告诉我们你想研究什么。':'暂无可阅读的推荐专题。'),
        node('div','form-row content-actions',offset>0&&button('上一页',()=>{state.topicOffset=Math.max(0,offset-8);renderReports();}),
          response.data.next_offset!=null&&button('下一页',()=>{state.topicOffset=response.data.next_offset;renderReports();})));
      const stopHosted = hosted ? mountHostedTopics(hosted, serial) : null;
      let stopLocal = null;
      if(items.some(item=>['queued','running'].includes(item.latest_job?.status))) {
        const active=()=>current('topics',serial)&&state.tab==='topics'&&!state.topic;
        const signature=JSON.stringify(response.data);
        stopLocal=refreshWhileVisible(active,async()=>{
          try {
            const fresh=await mobileApi.request('/topics',{params});
            if(active()&&JSON.stringify(fresh.data)!==signature) renderReaderTopics(true,fresh);
          } catch (_) { /* Preserve the last known cards and retry on the next tick. */ }
        },5000);
      }
      rootProgressCleanup=()=>{stopHosted?.();stopLocal?.();};
      return;
    }
    const response=await mobileApi.request('/topics/'+encodeURIComponent(id),{params:{limit:8,...(cursor?{cursor}:{})}});
    if(!current('topics',serial))return;
    const item=response.data, publicTopic=item.source==='platform';
    const follow=button(item.subscribed?'已关注 · 取消':'关注',async()=>{
      follow.disabled=true;
      try{await mobileApi.request('/topics/'+encodeURIComponent(id)+'/subscribe',{body:{push:!item.subscribed}});
        if(current('topics',serial)){toast(item.subscribed?'已取消关注':'已关注，在“我的”中查看。');renderReports();}
      }catch(error){if(current('topics',serial)){toast(message(error));follow.disabled=false;}}
    },'primary-btn');
    libraryBody(body,button('← 专题列表',()=>selectTopic('')),node('h2','topic-directory-heading',item.title||item.label),
      node('details','reader-options',node('summary','','研究范围'),node('p','content-paragraph',item.prompt)),
      node('div','form-row content-actions',publicTopic?(item.follow_supported!==false&&follow):button('生成新报告',()=>generateTopicReport(id),'primary-btn'),
        publicTopic?button('按我的需求生成',()=>openResearchComposer('topic_report',item)):button('自动更新设置',()=>openTopicSchedule(id))),
      node('p','inline-status',publicTopic?'关注后接收平台的新报告，不会重复生成。':topicScheduleLabel(item.schedule)),
      ...list(item.reports?.items).map(reportCard),!list(item.reports?.items).length&&notice(publicTopic?'暂未发布报告。可关注等待更新，或按自己的需求生成。':'报告生成后会出现在这里，进度可在“我的”或右上角任务记录查看。'),
      node('div','form-row content-actions',cursor&&button('上一页',()=>{state.reportCursors.pop();renderReports();}),
        item.reports?.next_cursor&&button('下一页',()=>{state.reportCursors.push(item.reports.next_cursor);renderReports();})));
  }catch(error){if(current('topics',serial))body.replaceChildren(notice(message(error),'',renderReports));}
}
