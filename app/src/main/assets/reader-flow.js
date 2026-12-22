'use strict';

// Store routes, not detached DOM: returning refetches data with fresh request guards.
let readerTrail = [], readerRoutePending = false;
let contentBackHandler = null;
function readerRoute(key, render) {
  if (readerTrail[readerTrail.length - 1]?.key !== key) readerTrail.push({ key, render });
  readerRoutePending = true;
}
function backContentPanel() {
  if (contentBackHandler?.()) return;
  if (readerTrail.length > 1) {
    readerTrail.pop();
    const previous = readerTrail.pop(); previous.render();
  } else closeContentPanel();
}
function readerTabs(selected, change, personalLabel = '我的定制专题') {
  return node('nav', 'reader-tabs', ...[['recommended', '官方精选'], ['mine', personalLabel]].map(([key, label]) => {
    const control = button(label, () => change(key), key === selected ? 'active' : '');
    control.setAttribute('aria-pressed', String(key === selected)); return control;
  }));
}
function goToMyContent(kind) {
  if (kind === 'brief') {
    closeContentPanel();
    switchTab('pulse');
  } else {
    closeContentPanel();
    state.topicView = 'mine'; selectTopic('');
  }
}
function openResearchComposer(kind, template = null) {
  if (kind === 'topic_report') return mobileApi.hostedTopics
    ? openHostedTopicComposer(template?.prompt || '') : openTopicComposer(template);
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
  const preview = report?.lead || report?.summary || (item.prompt && item.prompt !== heading ? item.prompt : '');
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
    preview && node('p', 'content-preview', preview),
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
    button('专题', () => openMySubscriptions('topic_report'))));
}

async function openMySubscriptions(kind='brief', offset=0){
  readerRoute('subscriptions:'+kind+':'+offset,()=>openMySubscriptions(kind,offset));
  const serial=openContentPanel('关注的主题'),body=$('contentBody');body.replaceChildren(notice('加载中…'));
  try{
    const followed=await mobileApi.request('/topic-library/following',{params:{kind,offset,limit:20}});
    if(!current('content',serial))return;
    const publicItems=list(followed.data.items);
    const subscription = item => node('article','card content-article',
      button(item.title,()=>openLibraryTopic(item.topic_id),'text-button content-title'));
    libraryBody(body,node('div','reader-tabs', ...[['brief','快讯主题'],['topic_report','专题']].map(
      ([type,label]) => button(label, () => openMySubscriptions(type), kind === type ? 'active' : ''))),
      node('p','inline-status','平台发布新文章时会在应用内通知你。'),
      ...publicItems.map(subscription),
      !publicItems.length&&notice('还没有关注主题。'),button('发现主题',()=>openTopicLibrary(kind)),
      pageTail(serial, '/topic-library/following', {kind,limit:20}, followed.data.next_offset, subscription, 'offset'));
  }catch(error){if(current('content',serial))body.replaceChildren(notice(message(error),'',()=>openMySubscriptions(kind,offset)));}
}

let rootProgressCleanup=null;
function stopTopicRefresh() {
  rootProgressCleanup?.();
  rootProgressCleanup = null;
}
function hostedJobKey() {
  return 'hostedTopicJobs:' + mobileApi.serverOrigin + ':' + mobileApi.accountId;
}

// Older servers return only a job id. Keep a bounded caption, never the full request body.
function hostedWorkingTitle(query) {
  const text = query.replace(/\s+/g, ' ').trim().replace(/[，,。！？!?；;]+$/, '');
  const subject = text.replace(/^(?:请|麻烦)?(?:帮我|给我)?(?:深度|深入|持续)?(?:调研|分析|跟踪|追踪)(?:一下)?[，,:：\s]*/, '') || text;
  const chars = Array.from(subject.replace(/(?:现在|目前)?(?:走到哪一步了?|进展如何|进展怎么样了?)$/, '进展'));
  return chars.length > 36 ? chars.slice(0,35).join('').trimEnd() + '…' : chars.join('');
}

function saveHostedJobs(key, ids, caption) {
  const keep = [...new Set(ids.map(String))].slice(0, 30);
  mobileApi.writeLocal(key, keep);
  const captions = list(mobileApi.readLocal(key + ':titles', []))
    .filter(entry => keep.includes(entry.id) && entry.id !== caption?.id);
  if (caption) captions.push(caption);
  mobileApi.writeLocal(key + ':titles', captions);
}

function openHostedTopicComposer(initial = '', once = false) {
  const serial = openContentPanel(once ? '深度调研' : '定制专题');
  const period = choiceButton('更新频率', [
    ['once','仅生成一次专报'], ['daily','每天刷新'], ['weekly','每周刷新'], ['monthly','每月刷新']
  ], once ? 'once' : 'weekly', 'form-field');
  const query = node('textarea', 'form-field');
  query.rows = 5; query.maxLength = 4000; query.value = initial;
  query.placeholder = '例如：持续跟踪 ADC 新药的临床进展，每月汇总一次';
  const status = node('p', 'notice content-form-status');
  status.setAttribute('role', 'status');
  let lastRequest, requestId;
  const submit = button(once ? '生成专报' : '提交定制', async () => {
    if (!query.value.trim()) { status.textContent = '请填写需要追踪的主题。'; query.focus(); return; }
    submit.disabled = true;
    status.replaceChildren(thinkingDots(), '正在提交调研…');
    const key = hostedJobKey();
    try {
      const body = {query:query.value.trim(), mode:period.value === 'once' ? 'once' : 'track',
        ...researchPreferences()};
      if (body.mode === 'track') body.period = period.value;
      const fingerprint = JSON.stringify(body);
      if (lastRequest !== fingerprint) { requestId = requestUuid(); lastRequest = fingerprint; }
      const result = await mobileApi.request('/custom-topics', {body:{...body,request_id:requestId}});
      if (key !== hostedJobKey()) return;
      const pending = list(mobileApi.readLocal(key, []));
      const id = String(result.data.job_id);
      try { saveHostedJobs(key, [id, ...pending], {
        id, title:result.data.title || hostedWorkingTitle(body.query), query:body.query
      }); }
      catch (_) { toast('任务已提交，本机暂无法保存进度编号。'); }
      if (current('content', serial)) goToMyContent('topic_report');
    } catch (error) {
      if (current('content', serial)) { status.textContent = message(error); submit.disabled = false; }
    }
  }, 'primary-btn');
  $('contentBody').replaceChildren(libraryField('调研需求', query, 'hostedTopicQuery'), libraryField('更新频率',period,'hostedPeriod'), submit, status);
}

function hostedResultBlocks(result) {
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
    const url = item?.source_url || item?.url || item?.label;
    const link = socialSource(url);
    if (link) { link.textContent = label; link.className = 'cite-btn'; return link; }
    return item?.version_id ? button(label, () => openProvenance(item.version_id), 'cite-btn')
      : node('span', 'article-footnote', label);
  };
  return [
    ...renderDocumentBlocks({blocks: result.answer_blocks, citations, ask: true}, byCard, byNumber, source),
    citations.length && askSources(citations, source)
  ].filter(Boolean);
}

function topicPeriod(value) {
  return ({daily:'每天更新',weekly:'每周更新',monthly:'每月更新'})[value] || '';
}

function confirmTopicDeletion() {
  const dialog = node('dialog', 'topic-delete-confirm');
  const question = node('h2', '', '是否确认删除？');
  question.id = 'topicDeleteQuestion';
  dialog.setAttribute('aria-labelledby', question.id);
  dialog.append(node('div', '', question, node('div', 'notice-delete-actions',
    button('否', () => dialog.close(), ''),
    button('是', () => dialog.close('yes'), 'confirm-delete'))));
  dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
  document.body.append(dialog);
  return new Promise(resolve => {
    dialog.onclose = () => {
      dialog.remove();
      resolve(dialog.returnValue === 'yes');
    };
    dialog.showModal();
  });
}

function hostedCancelButton(id, title, deleting, active) {
  const key = hostedJobKey();
  const control = button(deleting ? '删除专题' : '取消生成', async () => {
    if (!active() || key !== hostedJobKey()) return;
    const confirmed = deleting ? await confirmTopicDeletion()
      : confirm('取消「' + title + '」的生成（#' + id + '）？若已生成周期专题，也会停止后续追踪。');
    if (!confirmed || !active() || key !== hostedJobKey()) return;
    control.disabled = true;
    try {
      const reply = await mobileApi.request('/custom-topics/jobs/' + encodeURIComponent(id) + '/cancel',{body:{}});
      if (key !== hostedJobKey()) return;
      if (reply.data?.status !== 'cancelled') throw Error('上游未确认取消，请刷新后重试');
      const jobId = id.replace(/^app-/, '');
      try { saveHostedJobs(key,list(mobileApi.readLocal(key,[])).filter(v=>String(v)!==jobId)); }
      catch { /* The upstream response remains authoritative. */ }
      if (active()) {
        toast(deleting ? '已删除专题并停止追踪' : '已取消生成');
        renderReports();
      }
    } catch (error) {
      if (active() && key === hostedJobKey()) toast(message(error));
    } finally { control.disabled = false; }
  },'text-button hosted-cancel');
  return control;
}

function hasHostedReport(result) {
  if (!result) return false;
  return [result.summary, result.markdown, result.report_markdown, result.body, result.content]
    .some(value => typeof value === 'string' && value.trim()) ||
    [...list(result.answer_blocks), ...list(result.blocks)].some(block =>
      typeof block === 'string' ? block.trim() :
        block && (block.text || block.content || block.title || ['figure','table','chart'].includes(block.type)));
}

async function showTopicArticles(id, serial, target, page) {
  const active = () => current('content', serial) && target.isConnected;
  const render = item => generatedArticleCard(item);
  try {
    if (page && Array.isArray(page.items)) {
      libraryBody(target, ...page.items.map(render),
        !page.items.length && notice('暂无已发布的关联文章。'),
        listTail(page.next_offset, async offset => {
          const {data} = await mobileApi.request('/custom-topics/' + encodeURIComponent(id),
            {params:{article_offset:offset}});
          return {items:data.related_articles.items, next:data.related_articles.next_offset};
        }, render, active));
      return;
    }
    // Older servers expose only the topic-filtered feed.
    const params = {topic_id:id, page_size:100};
    const {data} = await mobileApi.request('/feed', {params:{...params, page:1}});
    if (!active()) return;
    const items = list(data.items);
    libraryBody(target, ...items.map(render), !items.length && notice('暂无已发布的关联文章。'),
      pageTail(serial, '/feed', params, data.next_page, render));
  } catch (error) {
    if (active()) target.replaceChildren(notice(message(error), '', () => showTopicArticles(id, serial, target, page)));
  }
}

async function openHostedTopic(id, title, once = false) {
  readerRoute((once ? 'brief:' : 'hosted:') + id, () => openHostedTopic(id, title, once));
  const serial = openContentPanel(title, {refreshOnClose:false});
  const body = $('contentBody');
  body.replaceChildren(notice('正在加载专题…'));
  try {
    const {data} = await mobileApi.request((once ? '/custom-topics/jobs/' : '/custom-topics/') + encodeURIComponent(id),
      once ? {} : {params:{article_offset:0}});
    if (!current('content', serial)) return;
    if (data.visibility === 'public' && !hasHostedReport(data.result)) {
      return showTopicArticles(id, serial, body, data.related_articles);
    }
    const report = data.result ? renderRadarBrief(data.result, data.title||title,
      ref=>openProvenance(ref.version_id,ref.provenance_proof)) : null;
    const blocks = report ? [report] : [];
    if (report) ReportPdf.addHeaderAction($('contentHeaderActions'), {
      title:data.result.title || data.title || title, root:report
    });
    if (data.result && !data.trigger?.period && (data.query || once)) {
      blocks.push(button('基于此问题创建周期专题',()=>openHostedTopicComposer(data.query || data.result.title || ''),'text-button'));
    }
    libraryBody(body,
      data.trigger?.on_new_card && node('p', 'inline-status', '有匹配的新卡片时更新'),
      data.trigger?.period && node('p', 'inline-status', topicPeriod(data.trigger.period)),
      data.next_run_at && node('p', 'inline-status', '下次更新 ' + readerTime(data.next_run_at)),
      data.last_update_error && notice(data.last_update_error),
      ...blocks,
      !blocks.length && notice('暂时没有可阅读的结果。'),
      data.visibility === 'public' && button('查看已发布的关联文章', event => {
        const articles = node('section', 'topic-articles', notice('加载关联文章…'));
        event.currentTarget.replaceWith(articles);
        void showTopicArticles(id, serial, articles, data.related_articles);
      }));
  } catch (error) {
    if (!current('content', serial)) return;
    // Fixed public topics remain readable from the local feed during an upstream outage.
    if (!once && error.httpStatus >= 500 &&
        ['multi_target','adc_global','glp1_metabolic','jiangsu_pharma'].includes(id)) {
      return showTopicArticles(id, serial, body);
    }
    body.replaceChildren(notice(message(error), '', () => openHostedTopic(id, title, once)));
  }
}

async function openOfficialTopic(topic, label = '', page = 1) {
  const serial = openContentPanel(topic.label, {refreshOnClose:false});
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
      pageTail(serial, '/feed', {topic_id:topic.topic_id,page_size:20,...(label ? {label} : {})},
        response.data?.next_page, item => generatedArticleCard(item)));
  } catch (error) {
    if (current('content', serial)) body.replaceChildren(notice(message(error), '', () => openOfficialTopic(topic, label, page)));
  }
}

function hostedResultPreview(result) {
  const blocks = list(result?.answer_blocks);
  const summary = blocks.find(block => block && typeof block.text === 'string' && block.text.trim());
  const text = result?.summary || result?.lead || summary?.text || result?.coverage_statement || '';
  return String(text).replace(/\[[A-Z0-9]+(?:\.[0-9]+)*\]/g, '').replace(/\s+/g, ' ').trim().slice(0, 180);
}

function hostedCardMeta(label, status, statusClass = 'inline-status') {
  return node('div', 'topic-card-meta',
    node('span', 'inline-status', label),
    status instanceof Node ? status : node('span', statusClass, status));
}

function hostedReportCard(meta, read) {
  const card = node('article', 'card content-article topic-reader-card',
    hostedCardMeta('深度调研', '可阅读'),
    button(meta.title, read, 'text-button content-title'),
    meta.preview && node('p', 'content-preview', meta.preview),
    meta.asOf && node('p', 'inline-status', '数据截至 ' + meta.asOf),
    node('div', 'form-row content-actions', button('阅读专题', read, 'primary-btn')));
  if (meta.jobId) card.dataset.jobId = meta.jobId;
  if (meta.topicId) card.dataset.topicId = meta.topicId;
  card.addEventListener('click', event => {
    if (!event.target.closest('button,details,a')) read();
  });
  return card;
}

function mountHostedTopics(target, serial, signal) {
  const key = hostedJobKey();
  const complete = new Map();
  let polling = true;
  const active = () => key === hostedJobKey() && current('topics', serial) && target.isConnected;
  const dismiss = id => {
    const control = button('移除记录', async () => {
      if (control.disabled || !active()) return;
      control.disabled = true;
      try {
        await mobileApi.request('/custom-topics/jobs/' + encodeURIComponent(id) + '/dismiss', {body:{}});
        if (key !== hostedJobKey()) return;
        try { saveHostedJobs(key, list(mobileApi.readLocal(key, [])).filter(value => String(value) !== id)); }
        catch (_) { /* The server record has already been removed. */ }
        complete.delete(id);
        if (active()) { toast('已移除记录'); await refresh(); }
      } catch (error) {
        if (active()) toast(message(error));
        control.disabled = false;
      }
    }, 'text-button hosted-cancel');
    return control;
  };
  const refresh = async () => {
    try {
      const topics = await mobileApi.request('/custom-topics', {signal});
      if (!active()) return;
      const own = list(topics.data?.items).filter(topic =>
        topic.visibility === 'private' && topic.owner_user_id === mobileApi.accountId);
      const linked = new Map();
      const finished = new Set(own.map(topic => topic.topic_id));
      const known = [...new Set([...list(topics.data?.job_ids), ...list(mobileApi.readLocal(key, []))].map(String))];
      const pending = known.filter(id => !finished.has('app-' + id));
      const jobs = await Promise.all(pending.map(id => complete.get(id) ||
        mobileApi.request('/custom-topics/jobs/' + encodeURIComponent(id), {signal}).catch(error =>
          error.httpStatus === 404 ? {data:{job_id:id,status:'cancelled'}} : null)));
      if (!active()) return;
      const reports = [], working = [];
      const savedMeta = new Map(list(mobileApi.readLocal(key + ':titles', [])).map(item => [String(item.id), item]));
      for (const job of jobs) {
        if (!job || finished.has(job.data.topic_id)) continue;
        const data = job.data;
        const jobId = String(data.job_id || job.id || '');
        const saved = savedMeta.get(jobId) || {};
        const title = data.result?.title || data.title || saved.title || '定制专题';
        if (data.status === 'succeeded' && data.topic_id) {
          // Newer upstream jobs return topic_id on success. Link to its detail view even if
          // /custom-topics has not listed the new topic yet; that detail loads report and charts.
          linked.set(data.topic_id, {
            ...data, topic_id:data.topic_id, title, visibility:'private', owner_user_id:mobileApi.accountId
          });
          complete.set(jobId, {data:{job_id:data.job_id,status:data.status,topic_id:data.topic_id,title,
            ...(data.trigger ? {trigger:data.trigger} : {})}});
        } else if (data.status === 'succeeded' && data.result) {
          const preview = hostedResultPreview(data.result);
          const asOf = String(data.result.as_of_date || data.result.as_of || '').slice(0, 10);
          reports.push({jobId, title, preview, asOf});
          // Keep only a summary for this account and view. Reopen with fresh citation proofs.
          complete.set(jobId, {data:{job_id:data.job_id,status:data.status,
            result:{title,preview,as_of_date:asOf}}});
        } else if (data.status !== 'cancelled') {
          if (data.status === 'failed') complete.set(jobId, job);
          working.push(job);
        }
      }
      polling = jobs.some(job => !job)
        || working.some(job => ['queued','running','pending'].includes(job.data.status));
      const resolved = new Set(known.filter(id=>finished.has('app-'+id)));
      for (const job of jobs) {
        if (job && (job.data.status === 'cancelled' || finished.has(job.data.topic_id))) {
          resolved.add(String(job.data.job_id));
        }
      }
      if (resolved.size) {
        try { saveHostedJobs(key, list(mobileApi.readLocal(key, [])).filter(id => !resolved.has(String(id)))); }
        catch (_) { /* Keep the list readable even if browser storage is unavailable. */ }
      }
      const ownTopics = [...own, ...linked.values()];
      const reportCards = reports.map(meta => hostedReportCard(meta,
        () => openHostedTopic(meta.jobId, meta.title, true)));
      const jobCards = working.map(({data}) => {
        const id = String(data.job_id);
        const saved = savedMeta.get(id) || {};
        const title = data.result?.title || data.title || saved.title || '定制专题';
        const pending = ['queued','running','pending'].includes(data.status);
        const failed = data.status === 'failed';
        const status = pending ? processingStatus(data.status === 'queued' ? '排队中' : '正在生成')
          : failed ? node('span', 'content-failure', '本次生成未完成')
          : node('span', 'inline-status', data.status === 'succeeded' ? '可阅读' : '状态待更新');
        const card = node('article', 'card content-article topic-reader-card',
          hostedCardMeta('我的定制', status),
          node('h3', 'content-title research-title', title));
        card.dataset.jobId = id;
        if (pending) {
          card.append(node('div', 'research-wait', thinkingDots(), '深度调研中，可能需要 10–30 分钟'));
          const cancel = /^[1-9][0-9]*$/.test(id) && hostedCancelButton(id, title, false, active);
          if (cancel) card.append(node('div', 'form-row content-actions', cancel));
        } else if (failed) {
          const failure = typeof data.error === 'string' ? data.error
            : data.error?.message || data.error?.detail || data.message || '调研失败';
          card.append(node('div', 'notice hosted-failure', failure));
          const actions = [button(saved.query ? '重试生成' : '重新提交',
            () => openHostedTopicComposer(saved.query || '', true), 'primary-btn')];
          if (/^[1-9][0-9]*$/.test(id)) actions.push(dismiss(id));
          card.append(node('div', 'form-row content-actions', ...actions));
        } else {
          card.append(node('div', 'notice', '调研已完成，正在同步专题。'));
        }
        return card;
      });
      const ownCards = ownTopics.map(topic => {
        const title = topic.title || '定制专题';
        const read = () => openHostedTopic(topic.topic_id, title);
        const preview = hostedResultPreview(topic.result);
        const period = topicPeriod(topic.trigger?.period)
          || (topic.trigger?.on_new_card ? '匹配新卡时更新' : '定制专题');
        const card = node('article', 'card content-article topic-reader-card',
          hostedCardMeta('我的定制', '可阅读'),
          button(title, read, 'text-button content-title'),
          preview && node('p', 'content-preview', preview),
          node('p', 'inline-status', period),
          node('div', 'form-row content-actions',
            button('阅读专题', read, 'primary-btn'),
            /^app-[1-9][0-9]*$/.test(topic.topic_id) && hostedCancelButton(topic.topic_id, title, true, active)));
        card.dataset.topicId = topic.topic_id;
        card.addEventListener('click', event => {
          if (!event.target.closest('button,details,a')) read();
        });
        return card;
      });
      libraryBody(target, ...reportCards, ...jobCards,
      !reports.length && !working.length && !ownTopics.length && !jobs.some(job=>!job)
        && node('p','inline-status','还没有托管专题或调研专报。'),
      jobs.some(job => !job) && notice('部分专题进度暂不可用。'),
      ...ownCards);
    } catch (error) {
      if (active()) target.replaceChildren(notice(message(error), '', refresh));
    }
  };
  return refreshWhileVisible(() => polling && active(), refresh, {interval:5000});
}

const pinnedMultiTarget = {topic_id:'multi_target', title:'多靶标前沿追踪'};

function directoryRole(topic) {
  const title = (topic.label || topic.title || '').replace(/\s/g, '');
  if (topic.topic_id === 'news_home' || title === '首页推送流') return 'feed';
  if (topic.topic_id === pinnedMultiTarget.topic_id || title === pinnedMultiTarget.title) return 'first';
  if (topic.topic_id === 'jiangsu_pharma' || title === '江苏重点药企与区域对标') return 'second';
  return '';
}

function directoryRows(official, hosted) {
  const seen = new Set(), featured = [], tracked = [];
  let first, second;
  for (const [items, publicTopic] of [[official, false], [hosted, true]]) {
    for (const item of items) {
      const role = directoryRole(item);
      if (role === 'feed' || seen.has(item.topic_id)) continue;
      seen.add(item.topic_id);
      const entry = {item, publicTopic};
      if (role === 'first') first = first || entry;
      else if (role === 'second') second = second || entry;
      else (publicTopic ? tracked : featured).push(entry);
    }
  }
  // The public directory arrives later. Reserve the same working entry from the first paint.
  if (!first && mobileApi.hostedTopics) first = {item:pinnedMultiTarget, publicTopic:true};
  if (first) featured.unshift(first);
  if (second) tracked.splice(1, 0, second);
  return {featured, tracked};
}

function directoryRow({item, publicTopic}) {
  if (!publicTopic) return officialTopicRow(item);
  const lead = directoryRole(item) === 'first';
  const row = button('',()=>openHostedTopic(item.topic_id,item.title),lead ? 'official-row' : 'official-row hosted-public');
  row.dataset.topic = item.topic_id;
  row.append(node('span','official-copy',node('strong','',item.title),
    node('small','',lead ? '新靶点、新机制与研发进展' : topicPeriod(item.trigger?.period) || '查看追踪详情')),
    node('span','official-arrow','›'));
  if (lead) row.append(node('span','official-art'));
  return row;
}

function renderDirectory(target, official, hosted, status) {
  const {featured, tracked} = directoryRows(official, hosted);
  libraryBody(target, ...featured.map(directoryRow),
    tracked.length && node('h2','topic-directory-heading','雷达追踪'),
    ...tracked.map(directoryRow), status);
  if (!target.childElementCount && !target.parentElement?.querySelector('article')) {
    target.append(notice('暂无可阅读的推荐专题。'));
  }
}

async function renderReaderTopics(background = false, loaded = null){
  const serial=nextSerial('topics'),body=$('reportList'),id=state.topic;
  const view=state.topicView||'recommended';
  stopTopicRefresh();
  const showDirectory = !id && view === 'recommended';
  const tabs = label => readerTabs(view,key=>{state.topicView=key;renderReports();},label);
  let shared = showDirectory && mobileApi.hostedTopics ? node('section','official-list') : null;
  if (!background) {
    if (shared) {
      libraryBody(body, tabs(), shared);
    } else body.replaceChildren(notice('加载专题…'));
  }
  try{
    if(!id){
      const params = {directory:true,view,limit:8,offset:0};
      const controller = new AbortController();
      const {signal} = controller;
      let stopHosted, stopLocal;
      rootProgressCleanup = () => {controller.abort(); stopHosted?.(); stopLocal?.();};
      let official = [], tracked = [], trackingStatus;
      async function loadPublicTopics() {
        trackingStatus = notice('加载雷达追踪…');
        renderDirectory(shared, official, tracked, trackingStatus);
        try {
          const {data} = await mobileApi.request('/custom-topics', {signal});
          if (signal.aborted) return;
          tracked = list(data.items).filter(item => item.visibility === 'public' && item.owner_user_id == null);
          trackingStatus = null;
        } catch {
          if (signal.aborted) return;
          trackingStatus = notice('雷达追踪暂不可用', '', loadPublicTopics);
        }
        renderDirectory(shared, official, tracked, trackingStatus);
      }
      if (shared) void loadPublicTopics();
      let response = loaded;
      if (!response) {
        try { response = await mobileApi.request('/topics',{params, signal}); }
        catch (error) {
          if (!mobileApi.hostedTopics) throw error;
          response = {data:{}, directoryError:true};
        }
      }
      if(!current('topics',serial))return;
      const visibleItem = t => {
        if (view !== 'recommended') return true;
        const role = directoryRole(t);
        return role !== 'feed' && !(showDirectory && mobileApi.hostedTopics && role === 'first');
      };
      const items = list(response.data.live_topics).filter(visibleItem);
      official = [response.data.judgment_banner, ...list(response.data.official_topics)].filter(Boolean);
      if (!shared && showDirectory && official.length) shared = node('section','official-list');
      const hosted = view === 'mine' && mobileApi.hostedTopics ? node('section', '', notice('正在加载定制专题…')) : null;
      libraryBody(body,tabs(response.data.personal_topics_label),
        shared, hosted,
        response.directoryError && notice('本地专题暂不可用','',()=>renderReports()),
        ...items.map(item=>readerTopicCard(item,view==='mine')),
        !shared&&!hosted&&!items.length&&notice(view==='mine'?'还没有定制专题。点击右上角“定制专题”，告诉我们你想研究什么。':'暂无可阅读的推荐专题。'),
        listTail(response.data.next_offset, async offset => {
          const {data} = await mobileApi.request('/topics',{params:{...params,offset}, signal});
          return {items:list(data.live_topics), next:data.next_offset};
        }, item => visibleItem(item) ? readerTopicCard(item, view==='mine') : null, () => current('topics',serial)));
      if (shared) renderDirectory(shared, official, tracked, trackingStatus);
      if (hosted) stopHosted = mountHostedTopics(hosted, serial, signal);
      if(items.some(item=>['queued','running'].includes(item.latest_job?.status))) {
        const active=()=>current('topics',serial)&&state.tab==='topics'&&!state.topic;
        const signature=JSON.stringify(response.data);
        stopLocal=refreshWhileVisible(active,async()=>{
          try {
            const fresh=await mobileApi.request('/topics',{params, signal});
            if(active()&&JSON.stringify(fresh.data)!==signature) renderReaderTopics(true,fresh);
          } catch (_) { /* Preserve the last known cards and retry on the next tick. */ }
        }, {interval:5000, immediate:false});
      }
      return;
    }
    const response=await mobileApi.request('/topics/'+encodeURIComponent(id),{params:{limit:8}});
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
      pageTail(serial, '/topics/'+encodeURIComponent(id), {limit:8}, item.reports?.next_cursor, reportCard, 'cursor', 'topics'));
  }catch(error){if(current('topics',serial))body.replaceChildren(notice(message(error),'',renderReports));}
}
