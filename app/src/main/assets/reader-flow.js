'use strict';

// Store routes, not detached DOM: returning refetches data with fresh request guards.
let readerTrail = [], readerRoutePending = false;
function readerRoute(key, render) {
  if (readerTrail.at(-1)?.key !== key) readerTrail.push({ key, render });
  readerRoutePending = true;
}
function backContentPanel() {
  if (readerTrail.length > 1) {
    readerTrail.pop();
    const previous = readerTrail.pop(); previous.render();
  } else closeContentPanel();
}
function readerTabs(selected, change, topics = false) {
  return node('nav', 'reader-tabs', ...[['recommended', topics ? '推荐专题' : '推荐'], ['mine', topics ? '我的专题' : '我的']].map(([key, label]) => {
    const control = button(label, () => change(key), key === selected ? 'active' : '');
    control.setAttribute('aria-pressed', String(key === selected)); return control;
  }));
}
function goToMyContent(kind) {
  closeContentPanel();
  if (kind === 'brief') {
    generatedFeed.mine = true; generatedFeed.cursors = [null]; generatedFeed.page = 1; switchTab('pulse');
  } else {
    state.topicView = 'mine'; state.topicOffset = 0; selectTopic('');
  }
}
function pendingResearchCard(job) {
  const label = job.kind === 'brief' ? '快讯' : '专题报告';
  return node('article', 'card content-article', processingStatus(label + (job.status === 'queued' ? '排队中' : '生成中')),
    node('p', 'inline-status', readerTime(job.created_at)), button('查看进度', () => {
      openContentPanel('生成进度'); showTaskSubmitted(job, job.kind);
    }));
}

function openResearchComposer(kind = 'brief', template = null) {
  if (kind === 'topic_report') return openTopicComposer(template);
  const label = kind === 'brief' ? '快讯' : '专题报告';
  readerRoute('compose:' + kind, () => openResearchComposer(kind, template));
  const serial = openContentPanel('新建' + label);
  const prompt = node('textarea', 'form-field'); prompt.id = 'briefPrompt'; prompt.rows = 5; prompt.maxLength = 4000;
  prompt.value = template?.prompt || '';
  prompt.placeholder = kind === 'brief' ? '例如：最近一周 ADC 药物有哪些值得关注的监管进展？'
    : '例如：比较 ADC 领域主要公司的管线进展，分析竞争差异和需要跟踪的风险。';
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
  frequency.value = kind === 'brief' ? 'daily' : 'weekly';
  const weekday=node('select','form-field');weekday.id='researchWeekday';
  [...'一二三四五六日'].forEach((day,index)=>{const option=node('option','','星期'+day);option.value=index;weekday.append(option);});
  const time=node('input','form-field');time.type='time';time.value='09:00';time.id='researchTime';
  const dayField=libraryField('星期',weekday,weekday.id);
  const recurring=node('div','',libraryField('更新频率',frequency,frequency.id),dayField,libraryField('提交时间（北京时间）',time,time.id));
  const summary=node('p','inline-status');
  const title=node('input','form-field');title.maxLength=200;title.value=template?.title || '';title.placeholder='不填则根据需求自动命名';
  const status=node('div','notice content-form-status');status.setAttribute('role','status');
  let requestId='', fingerprint='';
  const submit=button('开始生成',async()=>{
    const days=(Date.parse(end.value)-Date.parse(start.value))/86400000+1;
    if(prompt.value.trim().length<2){status.textContent='请填写需要研究的问题。';return;}
    if(!start.value||!end.value||!Number.isInteger(days)||days<1){status.textContent='请选择有效日期，开始日期不能晚于结束日期。';return;}
    if(automatic.checked && (days>365 || !/^\d{2}:\d{2}$/.test(time.value))){status.textContent='自动更新请选择有效时间和 1～365 天的资料范围。';return;}
    const [hour,minute]=time.value.split(':').map(Number);
    const payload={kind,prompt:prompt.value.trim(),title:title.value.trim(),scope:template?.scope || {},
      date_range:{start:start.value,end:end.value},lookback_days:Math.min(days,365),
      ...(template?.topic_id ? {template_id:template.topic_id} : {}),
      schedule:automatic.checked ? {enabled:true,frequency:frequency.value,weekday:Number(weekday.value),hour,minute,lookback_days:days} : null};
    const next=JSON.stringify(payload);
    if(next!==fingerprint){fingerprint=next;requestId=crypto.randomUUID();}
    submit.disabled=true;submit.classList.add('is-working');status.textContent='正在提交…';
    try{
      const response=await mobileApi.request('/research/start',{body:{...payload,request_id:requestId}});
      if(!current('content',serial))return;
      generatedFeed.mine=true;state.topicView='mine';readerTrail=[];
      showTaskSubmitted(response.data.job,kind);
    }catch(error){if(current('content',serial)){status.textContent=message(error);submit.disabled=false;submit.classList.remove('is-working');}}
  },'primary-btn');
  function updateSummary(){
    recurring.hidden=!automatic.checked;dayField.hidden=frequency.value!=='weekly';
    const days=(Date.parse(end.value)-Date.parse(start.value))/86400000+1;
    submit.textContent=automatic.checked?'生成并开启自动更新':'开始生成';
    summary.textContent=automatic.checked ? '现在生成第一篇；之后按计划提交，每次查询最近 '+(days>0?days:'—')+' 天。完成后在应用内提醒。'
      : '本次生成一篇，完成后在“我的”中查看，并通过应用内通知提醒。';
  }
  automatic.onchange=frequency.onchange=start.onchange=end.onchange=updateSummary;
  period.value='7';period.onchange();
  const options=node('details','reader-options',node('summary','','名称（选填）'),libraryField('名称',title,'researchTitle'));
  $('contentBody').replaceChildren(node('p','reader-intro',kind==='brief'?'快速了解近期变化。':'围绕一个问题，整理资料并形成分析报告。'),
    libraryField('你想了解什么？',prompt,prompt.id),libraryField('资料时间范围（北京时间）',period,period.id),dates,
    node('label','reader-auto-toggle',automatic,' 自动更新'),recurring,summary,options,submit,status);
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
    if (next !== fingerprint) { fingerprint = next; requestId = crypto.randomUUID(); }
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

function readerTopicCard(item, mine) {
  const report = item.latest_report, job = item.latest_job;
  const pending = ['queued', 'running'].includes(job?.status), failed = job?.status === 'failed';
  const read = () => openGeneratedArticle(report.doc_id || report.id, true);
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
    mine && report && node('p', 'topic-publication-note', '公开状态：' + publication + '。' +
      (report.withdrawn ? '原稿已撤回，请查看撤回说明。' : '不影响你现在阅读；经平台审核后才会推荐给其他用户。')),
    mine && report && button('历史报告与设置', () => selectTopic(item.topic_id), 'text-button'));
  card.dataset.topicId = item.topic_id;
  return card;
}

async function openMySubscriptions(kind='brief', offset=0){
  readerRoute('subscriptions:'+kind+':'+offset,()=>openMySubscriptions(kind,offset));
  const serial=openContentPanel('关注与自动更新'),body=$('contentBody');body.replaceChildren(notice('加载中…'));
  try{
    const [followed,personal]=await Promise.all([
      mobileApi.request('/topic-library/following',{params:{kind,offset,limit:20}}),
      kind==='brief'?mobileApi.request('/brief-channels',{params:{offset,limit:20}}):Promise.resolve({data:{items:[]}})]);
    if(!current('content',serial))return;
    const own=list(personal.data.items),publicItems=list(followed.data.items);
    libraryBody(body,node('h3','','我关注的公共主题'),node('p','inline-status','平台发布新文章时通知我，不会自动生成个人内容。'),
      ...publicItems.map(item=>node('article','card content-article',button(item.title,()=>openLibraryTopic(item.topic_id),'text-button content-title'))),
      !publicItems.length&&notice('还没有关注主题。'),button('发现主题',()=>openTopicLibrary(kind)),
      kind==='brief'&&node('h3','','我的更新计划'),...own.map(item=>node('article','card content-article',
        button(item.title,()=>openBriefChannel(item.topic_id),'text-button content-title'),node('p','inline-status',topicScheduleLabel(item.schedule)))),
      kind==='brief'&&!own.length&&notice('新建快讯时开启“自动更新”，会在这里保存计划。'),
      node('div','form-row content-actions',offset>0&&button('上一页',()=>openMySubscriptions(kind,Math.max(0,offset-20))),
        (followed.data.next_offset!=null||personal.data.next_offset!=null)&&button('下一页',()=>openMySubscriptions(kind,offset+20))));
  }catch(error){if(current('content',serial))body.replaceChildren(notice(message(error),'',()=>openMySubscriptions(kind,offset)));}
}

let rootProgressCleanup=null;
function watchRootJobs(active, jobs, changed){
  if(!active())return;
  rootProgressCleanup?.();rootProgressCleanup=null;
  if(!jobs.some(j=>['queued','running'].includes(j.status)))return;
  const signature=JSON.stringify(jobs.map(j=>[j.job_id,j.status]));
  rootProgressCleanup=refreshWhileVisible(active,async()=>{
    try{const response=await mobileApi.request('/jobs');
      if(active()&&JSON.stringify(list(response.data).map(j=>[j.job_id,j.status]))!==signature)changed();
    }catch(_){/* Keep the last known state until the next refresh. */}
  },5000);
}

async function renderReaderTopics(background = false, loaded = null){
  const serial=nextSerial('topics'),body=$('reportList'),id=state.topic;
  const view=state.topicView||'recommended',offset=state.topicOffset,cursor=state.reportCursors.at(-1);
  rootProgressCleanup?.(); rootProgressCleanup = null;
  if (!background) body.replaceChildren(notice('加载专题…'));
  try{
    if(!id){
      const params = {directory:true,view,limit:8,offset};
      const response = loaded || await mobileApi.request('/topics',{params});
      if(!current('topics',serial))return;
      const items = list(response.data.live_topics);
      libraryBody(body,readerTabs(view,key=>{state.topicView=key;state.topicOffset=0;renderReports();}, true),
        node('p','reader-intro',view==='mine'?'你定制的专题都在这里，完成后可直接阅读。':'选择感兴趣的专题，直接阅读已有报告。'),
        ...items.map(item=>readerTopicCard(item,view==='mine')),
        !items.length&&notice(view==='mine'?'还没有定制专题。点击右上角“定制专题”，告诉我们你想研究什么。':'暂无可阅读的推荐专题。你也可以按自己的需求定制。'),
        node('div','form-row content-actions',offset>0&&button('上一页',()=>{state.topicOffset=Math.max(0,offset-8);renderReports();}),
          response.data.next_offset!=null&&button('下一页',()=>{state.topicOffset=response.data.next_offset;renderReports();})));
      if(items.some(item=>['queued','running'].includes(item.latest_job?.status))) {
        const active=()=>current('topics',serial)&&state.tab==='topics'&&!state.topic;
        const signature=JSON.stringify(response.data);
        rootProgressCleanup=refreshWhileVisible(active,async()=>{
          try {
            const fresh=await mobileApi.request('/topics',{params});
            if(active()&&JSON.stringify(fresh.data)!==signature) renderReaderTopics(true,fresh);
          } catch (_) { /* Preserve the last known cards and retry on the next tick. */ }
        },5000);
      }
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
      node('div','form-row content-actions',publicTopic?follow:button('生成新报告',()=>generateTopicReport(id),'primary-btn'),
        publicTopic?button('按我的需求生成',()=>openResearchComposer('topic_report',item)):button('自动更新设置',()=>openTopicSchedule(id))),
      node('p','inline-status',publicTopic?'关注后接收平台的新报告，不会重复生成。':topicScheduleLabel(item.schedule)),
      ...list(item.reports?.items).map(reportCard),!list(item.reports?.items).length&&notice(publicTopic?'暂未发布报告。可关注等待更新，或按自己的需求生成。':'报告生成后会出现在这里，进度可在“我的”或右上角任务记录查看。'),
      node('div','form-row content-actions',cursor&&button('上一页',()=>{state.reportCursors.pop();renderReports();}),
        item.reports?.next_cursor&&button('下一页',()=>{state.reportCursors.push(item.reports.next_cursor);renderReports();})));
  }catch(error){if(current('topics',serial))body.replaceChildren(notice(message(error),'',renderReports));}
}
