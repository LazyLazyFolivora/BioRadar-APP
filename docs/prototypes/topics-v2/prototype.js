"use strict";
const $ = selector => document.querySelector(selector);
const scenes = [...document.querySelectorAll('.scene')];
let selected = 'home', minePage = 'pending', readOrigin = 'home', currentReportKey = 'adc';
const reportStates = {};
const topics = {
  adc: {title: '国内 ADC 企业竞争格局', summary: '从临床证据、管线布局和竞争差异三个角度，梳理重点企业与后续观察方向。', paragraph: '本专题围绕国内 ADC 企业展开，关注临床证据如何支撑管线价值，以及不同企业在研发方向上的差异。'},
  rna: {title: '小核酸药物的递送技术与开发路径', summary: '围绕递送技术、临床开发和适应症布局，整理这一领域的研究脉络。', paragraph: '本专题围绕小核酸药物的递送技术展开，按技术路线、开发阶段与适应症方向组织研究内容。'}
};
let personal = {...topics.adc};
function go(id) {
  const target = document.getElementById(id);
  if (!target?.classList.contains('scene')) return;
  selected = id;
  if (id === 'pending' || id === 'ready') minePage = id;
  scenes.forEach(scene => scene.classList.toggle('viewing', scene.id === id));
  document.querySelectorAll('.flow-group').forEach(group => group.classList.toggle('current-flow', group.contains(target)));
  target.scrollIntoView({behavior:'auto', block:'start'});
}
function showNotice(title, text) {
  $('#notice-title').textContent = title; $('#notice-body').textContent = text; $('#notice').showModal();
}
function readTopic(key) {
  const item = key === 'personal' ? personal : topics[key];
  if (!item) return;
  currentReportKey = key;
  readOrigin = key === 'personal' ? 'ready' : 'home';
  $('#reader-badge').textContent = key === 'personal' ? '我的定制' : '平台推荐';
  $('#document-state').value = reportStates[key] || 'normal';
  renderReport(reportFixture(item, reportStates[key] || 'normal'));
  go('read');
}
// Contract-shaped fixtures are synthetic. They never call MCP or the APP backend.
function reportFixture(item, state) {
  const data = {
    doc_type:'report', kind:'special', title:item.title, lead:item.summary,
    revision:1, nature_label:'mixed', published_at:'2026-12-10 15:30',
    authored_by:'recipe', exportable_formats:['docx'], corrections:[], confidence_parts:[],
    toc:[{block_id:'scope',text:'研究范围与主要问题'},{block_id:'analysis',text:'比较与分析'},{block_id:'outlook',text:'后续关注重点'}],
    citations:[
      {id:'demo-c1',label:'临床登记资料（示意）',support_level:'stated_done',support_note:null,
        excerpt:'此处展示对应原件的引用片段。当前为原型示意，不对应真实企业或项目。'},
      {id:'demo-c2',label:'企业披露资料（示意）',support_level:'stated_plan',support_note:'资料仅说明计划，不代表已经完成。',
        excerpt:'此处展示计划性表述的原件片段，用于说明“计划”与“已发生”的区别。'}
    ],
    blocks:[
      {block_id:'scope',type:'heading',level:1,text:'一、研究范围与主要问题'},
      {block_id:'p1',type:'paragraph',nature:'fact',text:item.paragraph,citation_ids:['demo-c1']},
      {block_id:'analysis',type:'heading',level:1,text:'二、比较与分析'},
      {block_id:'p2',type:'paragraph',nature:'judgment',text:'分析框架（示意）：综合比较证据成熟度与管线差异，区分已经披露的结果和尚待验证的计划。',citation_ids:['demo-c2']},
      {block_id:'outlook',type:'heading',level:1,text:'三、后续关注重点'},
      {block_id:'p3',type:'paragraph',nature:'fact',text:'整理后续观察节点，并保留尚未解决的问题；当前内容仅用于演示研报的阅读和引用方式。',citation_ids:[]}
    ]
  };
  const envelope={code:0,status:'normal',mock:true,coverage_statement:'',data};
  if(state==='corrected') {data.revision=2;data.has_correction=true;data.corrections=[{type:'correction',summary:'本报告的资料范围说明已更正，请以当前版本为准。'}];}
  if(state==='withdrawn') {data.withdrawn=true;data.corrections=[{type:'withdrawal',summary:'本报告已撤回，保留记录供查阅，请勿继续据此判断。'}];data.exportable_formats=[];}
  if(state==='coverage') {envelope.status='partial_coverage';envelope.coverage_statement='部分相关资料尚未覆盖，本报告仅反映当前可取得的信息。';data.confidence_parts=[{part:'coverage_and_freshness',label:'资料覆盖',state:'partial',text:'尚未覆盖的资料不代表相关事件没有发生。'}];}
  if(state==='preprint') {data.preprint_notice='预印本，未经同行评议';}
  if(state==='unknown') {data.kind='future_report_kind';data.revision=2;data.revision_kind='future_non_material_revision';data.is_non_material_update=true;data.blocks.splice(2,0,{block_id:'future',type:'future_optional_block',text:'未知块不渲染'});}
  return envelope;
}
let displayedReport;
function textNode(tag, text, className='') {const el=document.createElement(tag);el.textContent=text;el.className=className;return el;}
function citationDetail(citation) {
  const body=$('#notice-body');body.replaceChildren();$('#notice-title').textContent='参考来源 · 演示数据';
  body.append(textNode('strong',citation.label),textNode('p',citation.excerpt));
  if(citation.support_note)body.append(textNode('p',citation.support_note,'support-note'));
  body.append(textNode('small','正式对接时，按接口返回的原件标识打开对应来源。此原型没有真实原件链接。'));
  $('#notice').showModal();
}
function renderReport(envelope) {
  const data=envelope.data;displayedReport=data;
  $('#reader-title').textContent=data.title;
  $('#reader-lead').textContent=data.lead;
  $('#reader-nature').textContent=data.nature_label==='mixed'?'事实与研判':'资料整理';
  $('#reader-nature').classList.toggle('amber',data.nature_label==='mixed');
  $('.article-meta').textContent=(currentReportKey==='personal'?'生成于 ':'发布于 ')+data.published_at+' · 专题研报';
  const notice=$('#document-notice');notice.replaceChildren();
  if(envelope.status!=='normal' && envelope.coverage_statement)notice.append(textNode('p',envelope.coverage_statement,'contract-warning'));
  if(data.preprint_notice)notice.append(textNode('p',data.preprint_notice,'contract-warning'));
  if(data.withdrawn)notice.append(textNode('p','已撤回 · '+data.corrections[0].summary,'contract-correction'));
  else if(data.has_correction && !data.is_non_material_update)notice.append(textNode('p','已更正 · '+data.corrections[0].summary,'contract-correction'));
  notice.hidden=!notice.childElementCount;
  $('#read .article-page').classList.toggle('withdrawn',Boolean(data.withdrawn));
  const toc=$('#toc-links');toc.replaceChildren();
  data.toc.forEach(entry=>{
    const button=textNode('button',entry.text,'text');
    button.onclick=()=>$('#report-blocks').querySelector('[data-block="'+entry.block_id+'"]')?.scrollIntoView({block:'start',behavior:'auto'});
    toc.append(button);
  });
  $('#report-blocks').replaceChildren();
  data.blocks.forEach(block=>{
    let node;
    if(block.type==='heading'){node=textNode('h3',block.text);node.dataset.block=block.block_id;}
    else if(block.type==='paragraph'){
      node=textNode('p',block.text,block.nature==='judgment'||block.nature==='clue'?'research-judgment':'');
      (block.citation_ids||[]).forEach(id=>{
        const index=data.citations.findIndex(c=>c.id===id);if(index<0)return;
        const citation=data.citations[index];const ref=textNode('button','['+(index+1)+']','citation-ref');
        ref.setAttribute('aria-label','查看引用 '+(index+1)+'：'+citation.label);ref.onclick=()=>citationDetail(citation);node.append(ref);
        if(citation.support_level!=='stated_done'&&citation.support_note)node.append(textNode('small',citation.support_note,'support-note'));
      });
    } else return; // Unknown optional block types must not break the report.
    $('#report-blocks').append(node);
  });
  $('#report-confidence').replaceChildren();
  data.confidence_parts.forEach(part=>{
    const button=textNode('button',part.label,'confidence-part');button.onclick=()=>showNotice(part.label,part.text);$('#report-confidence').append(button);
  });
  $('#report-references').replaceChildren();
  data.citations.forEach((citation,i)=>{const button=textNode('button','['+(i+1)+'] '+citation.label,'text');button.onclick=()=>citationDetail(citation);$('#report-references').append(button);});
  $('#export-word').hidden=!data.exportable_formats.includes('docx');
  document.querySelectorAll('[data-report="'+currentReportKey+'"]').forEach(card=>{
    card.querySelector('.document-card-notice')?.remove();
    card.classList.toggle('withdrawn-card',Boolean(data.withdrawn));
    if(data.withdrawn || data.has_correction)card.prepend(textNode('p',data.withdrawn?'已撤回 · 保留记录供查阅':'已更正 · 请阅读当前版本','document-card-notice'));
  });
}
function setPending(failed = false) {
  $('#pending-status').replaceChildren();
  if (!failed) {const spinner = document.createElement('i'); spinner.className = 'spinner'; spinner.setAttribute('aria-hidden','true'); $('#pending-status').append(spinner);}
  $('#pending-status').append(document.createTextNode(failed ? '生成失败' : '正在生成'));
  $('#pending-status').classList.toggle('failed',failed);
  $('#pending-stage').textContent = failed ? '本次未能完成生成' : '正在检索资料、整理分析依据';
  $('#pending-hint').textContent = failed ? '示意原因：资料服务暂时不可用。稍后可重试，原需求会保留。' : '完成后，这张卡片会出现“阅读专题”。';
  $('#pending-submitted').textContent = failed ? '需求已保留' : '无需重复提交';
  $('#retry').hidden = !failed;
  go('pending');
}
function setPublication(published) {
  $('#publication-status').textContent = published ? '公开状态：已进入平台推荐' : '公开状态：待平台审核';
  $('#publication-hint').textContent = published ? '你的原专题仍保留在“我的专题”中。' : '不影响你现在阅读；审核通过后进入平台推荐。';
}
function publishRecommendation() {
  delete reportStates.published;
  topics.published = {...personal};
  $('#published-recommendation')?.remove();
  const card = document.createElement('article');card.id = 'published-recommendation';card.className = 'card report';card.dataset.report = 'published';
  const badge = document.createElement('span');badge.className = 'pill';badge.textContent = '平台推荐';
  const heading = document.createElement('h3');heading.textContent = personal.title;
  const summary = document.createElement('p');summary.textContent = personal.summary;
  const read = document.createElement('button');read.className = 'primary';read.textContent = '阅读专题';read.onclick = () => readTopic('published');
  card.append(badge,heading,summary,read);
  $('#home .segments').after(card);
}
// Decorative elements retain the existing application's palette and navigation.
 document.querySelectorAll('.statusbar').forEach(el => {el.innerHTML='<span>9:41</span><span class="mock-label">演示数据</span><span>5G ▰</span>';});
 document.querySelectorAll('.header-icons').forEach(el => {
  el.innerHTML='<button aria-label="任务记录"><svg viewBox="0 0 24 24"><path d="M8 5H5v16h14V5h-3M8 3h8v5H8zM8 12h8M8 16h8"/></svg></button><button aria-label="通知"><svg viewBox="0 0 24 24"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></svg><i class="dot"></i></button>';
  el.querySelectorAll('button').forEach(button => button.onclick=()=>showNotice(button.getAttribute('aria-label'),'保留现有入口；你也可以直接在“我的专题”查看生成状态和结果。'));
 });
 document.querySelectorAll('.app-nav').forEach(el => {
  [['📡','快讯'],['📑','专题'],['✦','问雷达'],['📊','态势'],['📅','日历'],['♙','我的']].forEach(([icon,label],i)=>{
   const button=document.createElement('button');button.className=i===1?'active':'';
   const graphic=document.createElement('i');graphic.textContent=icon;if(i===2)graphic.className='orb';
   const text=document.createElement('span');text.textContent=label;button.append(graphic,text);
   button.onclick=()=>i===1?go('home'):showNotice(label,'此栏目沿用现有 App，本原型只演示专题。');el.append(button);
  });
 });
document.querySelectorAll('[data-go]').forEach(button=>button.onclick=()=>go(button.dataset.go));
document.querySelectorAll('[data-mine]').forEach(button=>button.onclick=()=>go(minePage));
document.querySelectorAll('[data-read]').forEach(button=>button.onclick=()=>readTopic(button.dataset.read));
$('#reader-back').onclick=$('#reader-return').onclick=()=>go(readOrigin);
$('#submit').onclick=()=>{
 const question=$('#question').value.trim();
 if(question.length<2){$('#create-error').textContent='请填写你想了解的专题需求。';$('#question').focus();return;}
 $('#create-error').textContent='';
 const title=$('#custom-title').value.trim() || question.slice(0,22)+(question.length>22?'…':'');
 const requirements = [question,$('#extra').value.trim()].filter(Boolean).join('；');
 personal={title,summary:requirements,paragraph:'本专题按你提出的需求展开分析。以下为阅读布局示意，不代表已生成真实研究结论。'};
 delete reportStates.personal;
 document.querySelectorAll('[data-report="personal"]').forEach(card=>{
   card.classList.remove('withdrawn-card');card.querySelector('.document-card-notice')?.remove();
 });
 document.querySelectorAll('.custom-name').forEach(el=>el.textContent=title);
 document.querySelectorAll('.custom-prompt').forEach(el=>el.textContent=requirements);
 setPublication(false);setPending();
 $('#action-message').textContent='任务已提交，完成后可在“我的专题”查看。';
 $('#demo-status').textContent='已模拟提交：同一个专题在“我的专题”显示生成中。可用顶部控制模拟完成。';
};
$('#retry').onclick=()=>{setPending();$('#demo-status').textContent='已模拟重试，沿用原来的专题和需求。';};
$('#simulate-complete').onclick=()=>{setPublication(false);go('ready');$('#demo-status').textContent='已模拟生成完成：本人可以直接阅读，不必等平台审核。';};
$('#simulate-published').onclick=()=>{setPublication(true);publishRecommendation();go('ready');$('#demo-status').textContent='已模拟审核通过，在推荐专题也能阅读。白名单账号可按平台规则自动通过。';};
$('#simulate-failed').onclick=()=>{setPending(true);$('#demo-status').textContent='失败仍保留原专题，可从卡片上重试。';};
$('#close-notice').onclick=()=>$('#notice').close();
$('#document-state').onchange=()=>{reportStates[currentReportKey]=$('#document-state').value;readTopic(currentReportKey);};
$('#export-word').onclick=()=>{if(displayedReport.exportable_formats.includes('docx'))showNotice('导出 Word · 原型演示','正式页面下载接口返回的 Word 文件；本原型只展示导出入口，没有生成或下载真实文件。');};
$('#mode').onclick=()=>{document.body.classList.add('single');go(selected);};
$('#all').onclick=()=>{document.body.classList.remove('single');window.scrollTo(0,0);};
const initial=new URLSearchParams(location.search).get('screen');
renderReport(reportFixture(personal,'normal'));
if(initial&&scenes.some(scene=>scene.id===initial)){document.body.classList.add('single');go(initial);}
