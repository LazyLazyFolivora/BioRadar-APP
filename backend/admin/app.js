"use strict";
const $ = (selector) => document.querySelector(selector);
const apiRoot = "/api/v1/admin";
let token = sessionStorage.getItem("radar-admin-token") || "";
let username = "";
let page = "overview";
let pageVersion = 0;
let configState = null;
let offset = 0;
const libraryOffsets = {brief:0,topic_report:0};
let filters = {status:"all",kind:"all",q:""};
let toastTimer;
const names = {overview:"工作概览",contents:"内容审核",presets:"快讯与专题",library:"推荐主题库",jobs:"生成任务",skills:"编排 Skills",settings:"系统配置",audit:"操作记录"};
const descriptions = {
  overview:"从研究规则到内容发布，在这里掌握平台内容的生产进度。",
  contents:"核对结论与引用证据。审核发布后，内容才会进入 App。",
  presets:"定义平台持续关注的问题、研究范围与更新频率。",
  library:"审阅用户生成的内容，整理为公共主题；收录的文章仍需审核发布。",
  jobs:"查看生成进度、查询路径和证据覆盖，定位失败原因。",
  skills:"定义研究方法：问什么、找哪些证据、如何组织结论。",
  settings:"管理上游连接、模型预算、缓存与推荐策略。",
  audit:"记录谁在何时修改了配置、生成任务或发布内容。"
};
const labels = {draft:"待审核",published:"已发布",rejected:"已退回",withdrawn:"已下架",queued:"排队中",running:"生成中",succeeded:"已完成",failed:"失败",brief:"快讯",topic:"专题",topic_report:"专题报告",compile:"配方编译",demo:"演示数据"};
Object.assign(names,{usercontents:'用户内容',publicationrules:'发布白名单'});
Object.assign(names,{featured:'官方精选',dashboard:'态势看板'});
Object.assign(names,{feedback:'用户反馈',calendar:'日历同步'});
Object.assign(names,{appupdates:'安卓版本'});
Object.assign(descriptions,{appupdates:'上传 APK、配置当前发布版本与更新说明。'});
Object.assign(names,{journals:'智库月报'});
Object.assign(descriptions,{journals:'上传 PDF 并发布到网页端的智库月报。'});
Object.assign(descriptions,{featured:'管理 App 专题页的推荐入口、展示顺序和内容来源。',dashboard:'维护看板数据与展示属性，发布到内存缓存供 App 获取。'});
Object.assign(descriptions,{feedback:'查看移动端提交的意见和文章问题。',calendar:'查看历史月份回填进度、各数据源的同步时间与覆盖范围。'});
Object.assign(descriptions,{usercontents:'查看用户原稿，审核是否公开。审核不影响本人阅读自己的结果。',publicationrules:'按用户和内容类型配置免人工审核；仅对启用后提交的新任务生效。'});
labels.pending='待审核';

// Text is always inserted through text nodes, including model output and upstream evidence.
function el(tag, attrs={}, ...children) {
  const node = document.createElement(tag);
  for (const [key,value] of Object.entries(attrs)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2),value);
    else if (key === "class") node.className = value;
    else if (key === "checked" || key === "disabled" || key === "required" || key === "hidden") node[key] = value;
    else if (key === "value") node.value = value;
    else node.setAttribute(key,value);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false) node.append(child instanceof Node ? child : String(child));
  }
  return node;
}
function clear(node,...children) {node.replaceChildren(...children);return node;}
function button(text,handler,cls="secondary") {return el("button",{type:"button",class:cls,onclick:(event)=>perform(event.currentTarget,handler)},text);}
function badge(status) {return el("span",{class:"badge "+status},labels[status]||status);}
function date(value) {return value?new Date(value).toLocaleString("zh-CN",{hour12:false}):"—";}
function kind(value) {return labels[value]||value;}
function json(value) {return JSON.stringify(value,null,2);}
function toast(message,error=false) {
  clearTimeout(toastTimer);const node=$("#toast");node.textContent=message;node.className=error?"error-toast":"";node.hidden=false;
  toastTimer=setTimeout(()=>{node.hidden=true;},5000);
}
async function perform(control,work) {
  if(control.disabled)return;
  control.disabled=true;
  try {await work();} catch(error){toast(error.message,true);}
  finally {control.disabled=false;}
}
async function api(path,options={}) {
  let response;
  try {
    response=await fetch(apiRoot+path,{...options,headers:{
      ...(token?{Authorization:"Bearer "+token}:{}),
      ...(options.body?{"Content-Type":"application/json"}:{}),
      ...(options.headers||{})
    }});
  } catch {throw new Error("无法连接后台服务，请检查服务是否正在运行。");}
  let data;
  try {data=await response.json();}catch{
    throw new Error(response.status===413?"文件超过服务器的上传大小限制。":"服务返回异常，请稍后重试。");
  }
  if(!response.ok){
    if(response.status===401 && !path.endsWith("/login")) signOut();
    const errors=data.data?.errors?.map(x=>x.field.join(".")+": "+x.message).join("；");
    throw new Error(errors || data.message || "请求失败");
  }
  return data.data;
}
function post(path,data,headers={}) {return api(path,{method:"POST",body:data?json(data):undefined,headers});}
function requestKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}
function signOut() {
  window.DashboardEditor?.reset();
  token="";sessionStorage.removeItem("radar-admin-token");configState=null;pageVersion++;
  $("#workspace").hidden=true;$("#login-view").hidden=false;
  if($("#modal").open)$("#modal").close();
  $("#login-form").elements.password.value="";
}
function enter(name) {
  username=name;$("#username").textContent=name;$("#login-view").hidden=true;$("#workspace").hidden=false;
  navigate();
}
$("#login-form").addEventListener("submit",async event=>{
  event.preventDefault();const form=event.currentTarget;const submit=form.querySelector("button");submit.disabled=true;$("#login-error").textContent="";
  try{
    const result=await post("/auth/login",{username:form.elements.username.value.trim(),password:form.elements.password.value});
    token=result.access_token;sessionStorage.setItem("radar-admin-token",token);form.elements.password.value="";enter(result.username);
  }catch(error){$("#login-error").textContent=error.message;}finally{submit.disabled=false;}
});
$("#logout").onclick=()=>perform($("#logout"),async()=>{await post("/auth/logout");signOut();});
$("#top-logout").onclick=()=>perform($("#top-logout"),async()=>{await post("/auth/logout");signOut();});
$("#password-button").onclick=()=>passwordDialog();
$("#close-modal").onclick=()=>$("#modal").close();
$("#refresh").onclick=()=>perform($("#refresh"),()=>renderPage());
window.addEventListener("hashchange",navigate);
function navigate() {
  if(!token)return;
  const next=location.hash.slice(1);page=Object.hasOwn(names,next)?next:"overview";offset=0;filters={status:"all",kind:"all",q:""};
  renderPage();
}
async function renderPage() {
  const version=++pageVersion;
  document.querySelectorAll("nav a").forEach(a=>{a.classList.toggle("active",a.dataset.page===page);if(a.dataset.page===page)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");});
  const selected = document.querySelector('.sidebar nav a.active');
  if (selected) {
    const navigation=selected.closest('nav'), link=selected.getBoundingClientRect(), area=navigation.getBoundingClientRect();
    if (navigation.scrollHeight>navigation.clientHeight) {
      if(link.top<area.top)navigation.scrollTop+=link.top-area.top;
      else if(link.bottom>area.bottom)navigation.scrollTop+=link.bottom-area.bottom;
    }
    if (navigation.scrollWidth>navigation.clientWidth) {
      if(link.left<area.left)navigation.scrollLeft+=link.left-area.left;
      else if(link.right>area.right)navigation.scrollLeft+=link.right-area.right;
    }
  }
  $("#page-title").textContent=names[page];$("#breadcrumb").textContent=names[page];$("#page-description").textContent=descriptions[page];
  $("#page-eyebrow").textContent={overview:"WORKSPACE",contents:"EDITORIAL REVIEW",usercontents:"USER CONTENT",publicationrules:"PUBLICATION RULES",presets:"RESEARCH PROGRAMS",library:"TOPIC LIBRARY",jobs:"GENERATION TASKS",skills:"RESEARCH METHODS",settings:"CONFIGURATION",audit:"AUDIT LOG",featured:"FEATURED TOPICS",feedback:"FEEDBACK",calendar:"CALENDAR",journals:"JOURNALS"}[page];
  const host=$("#page-content");clear(host,el("div",{class:"loading"},"正在加载…"));
  try{
    const view=await ({overview:overview,contents:contents,usercontents:userContents,publicationrules:publicationRules,presets:presets,library:library,jobs:jobs,skills:skills,settings:settings,audit:audit,featured:()=>featuredEditor(),dashboard:()=>DashboardEditor.render(),appupdates:()=>AppReleases.render(),feedback:readerFeedback,calendar:calendarStatus,journals:journalPublishing}[page])();
    if(version===pageVersion)clear(host,view);
  }catch(error){
    if(version===pageVersion)clear(host,el("div",{class:"error-panel",role:"alert"},el("strong",{},"加载失败"),el("p",{},error.message),button("重新加载",()=>renderPage())));
  }
}
function panel(title,description,body,action) {
  return el("section",{class:"panel"},el("div",{class:"panel-header"},el("div",{},el("h2",{},title),description?el("p",{},description):null),action),body);
}
async function journalPublishing() {
  const catalog = await api('/journals');
  if (!catalog.configured) {
    return panel('上传并发布', '', empty('尚未配置发布目录',
      '请在服务端设置 RADAR_INSIGHT_REPORTS_DIR，并确保网关服务账号能够读写该目录。'));
  }
  const month = el('input', {type:'month', required:true});
  const title = el('input', {type:'text', maxlength:200, required:true});
  const picker = el('input', {type:'file', accept:'application/pdf,.pdf', required:true});
  const status = el('p', {class:'muted', role:'status'});
  const error = el('p', {class:'inline-error', role:'alert'});
  const submit = el('button', {type:'submit', class:'primary'}, '上传并发布');
  const label = (name, input) => el('label', {class:'field'}, el('span', {}, name), input);
  const form = el('form', {class:'dashboard-form'},
    label('刊期', month), label('刊物标题', title), label('PDF 文件', picker),
    el('p', {class:'muted'}, '每月发布一期，单份 PDF 最大 ', catalog.max_pdf_bytes / (1024 * 1024), ' MiB。'),
    status, error, el('div', {class:'form-actions'}, submit));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    error.textContent = '';
    const selected = picker.files[0];
    const issueTitle = title.value.trim();
    if (!issueTitle || !/^\d{4}-(0[1-9]|1[0-2])$/.test(month.value) || !selected) {
      error.textContent = '请填写刊期、标题并选择 PDF。';
      return;
    }
    if (selected.size > catalog.max_pdf_bytes) {
      error.textContent = '所选 PDF 超过上传大小限制。';
      return;
    }
    if (!confirm('确认将「' + issueTitle + '」发布为 ' + month.value + ' 月报？发布后登录用户可阅读。')) return;
    const query = new URLSearchParams({month:month.value, title:issueTitle});
    submit.disabled = true;
    status.textContent = '正在上传 PDF 并发布…';
    try {
      await api('/journals?' + query, {
        method:'POST', body:selected, headers:{'Content-Type':'application/pdf'}
      });
      if (page === 'journals' && form.isConnected) {
        toast('月报已发布。');
        await renderPage();
      }
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      submit.disabled = false;
      status.textContent = '';
    }
  });
  const published = catalog.issues.length ? table(['刊期','刊物标题'], catalog.issues.map(issue => [issue.month,issue.title])) :
    empty('暂无已发布月报', '发布后会列在这里。');
  return el('div', {}, panel('上传并发布', '', form), panel('已发布月报', '', published));
}
function empty(title,message,action) {return el("div",{class:"empty"},el("strong",{},title),el("p",{},message),action);}
function keyline(title,value) {return el("div",{class:"keyline"},el("span",{},title),el("strong",{},value));}
function details(title,value) {return el("details",{},el("summary",{},title),el("pre",{},json(value)));}
function table(headers,rows) {
  return el("div",{class:"table-scroll"},el("table",{},el("thead",{},el("tr",{},headers.map(t=>el("th",{scope:"col"},t)))),el("tbody",{},rows.map(row=>el("tr",{},row.map(cell=>el("td",{},cell)))))));
}
function pagination(total) {
  const previous=button("上一页",async()=>{offset=Math.max(0,offset-20);await renderPage();});
  const next=button("下一页",async()=>{offset+=20;await renderPage();});
  previous.disabled=offset===0;next.disabled=offset+20>=total;
  return el("div",{class:"pagination"},el("span",{},"共 "+total+" 条 · "+(total?offset+1:0)+"–"+Math.min(total,offset+20)),el("div",{},previous,next));
}
async function readerFeedback() {
  const resolved = filters.status === "resolved";
  const data = await api("/feedback?offset="+offset+"&resolved="+resolved);
  const body = el("div",{class:"feedback-list"});
  for (const row of data.items) {
    const card = el("article",{},el("small",{},date(row.created_at)),
      el("p",{},row.message),row.doc_id && el("small",{},"文章 ID "+row.doc_id));
    if (!resolved) card.append(button("标为已处理", async()=>{
      await post("/feedback/"+row.id+"/resolve",{});
      if (data.items.length===1) offset=Math.max(0,offset-20);
      await renderPage();
    }));
    body.append(card);
  }
  if (!data.items.length) body.append(el("p",{},"暂无反馈"));
  if (offset) body.append(button("上一页",()=>{offset-=20;return renderPage();}));
  if (data.more) body.append(button("下一页",()=>{offset+=20;return renderPage();}));
  return panel(resolved?"已处理":"待处理","",body,button(resolved?"查看待处理":"查看已处理",()=>{
    offset=0;filters.status=resolved?"all":"resolved";return renderPage();
  }));
}

let calendarMonth = "";
async function calendarStatus() {
  const params = calendarMonth ? "?" + new URLSearchParams({month: calendarMonth}) : "";
  const data = await api("/calendar" + params);
  const picker = el("input", {type:"month", value:data.month, min:data.earliest_month,
    max:data.latest_scheduled_month, onchange:event=>{
      if (!event.target.value || !event.target.validity.valid) return;
      calendarMonth = event.target.value;
      renderPage();
    }});
  const monthPicker = el("label", {}, "查看月份", picker);
  const rows = data.sources.map(source => [source.label,
    source.stale ? (source.synced_at ? "保留上次快照" : "同步失败") : source.synced_at ? "已取得快照" : "尚未同步",
    source.count, date(source.synced_at), source.warning || "—"]);
  return el("div", {},
    panel("历史回填", null, el("div", {}, keyline("最早可浏览月", data.earliest_month),
      keyline("历史月份已同步", `${data.history_ready} / ${data.history_total}`),
      keyline("近期刷新间隔", `${data.refresh_interval_minutes} 分钟`))),
    panel(`${data.month} 数据快照`, `上次尝试 ${date(data.last_attempt_at)}`,
      table(["来源", "状态", "节点数", "最后成功同步", "覆盖或失败说明"], rows), monthPicker));
}
async function overview() {
  const data=await api("/overview");
  const metrics=[
    ["待审核内容",data.contents.draft||0,"等待管理员核对并发布","accent"],
    ["已发布内容",data.contents.published||0,"当前对 App 用户可见",""],
    ["进行中任务",(data.jobs.running||0)+(data.jobs.queued||0),"排队与生成中的平台任务",""],
    ["研究规则",data.rules,data.scheduled_rules+" 项已开启自动更新",""]
  ];
  return el("div",{},
    data.worker?.status!=="ok"?el("div",{class:"notice",role:"alert"},"生成进程不可用：当前没有有效的 worker 心跳，任务可能持续排队。请检查后台进程。"):null,
    data.mcp_mode==="fixture"?el("div",{class:"notice"},"当前 MCP 使用演示数据。后台流程可完整测试；连接真实上游后才能生成真实业务内容。"):null,
    el("div",{class:"metrics"},metrics.map(([title,note,caption,cls])=>el("div",{class:"metric "+cls},el("div",{class:"caption"},title),el("div",{class:"number"},note),el("div",{class:"caption"},caption)))),
    el("div",{class:"split"},
      panel("让研究有序进入发布","默认采用人工审核，自动发布需在规则中明确开启。",
        el("div",{class:"flow"},[
          ["01 / 定义问题","配置研究规则","选择研究方法与范围，按需生成或设置更新周期。"],
          ["02 / 核对证据","审阅平台草稿","检查结论、引用原件及覆盖缺口，避免无依据的推断。"],
          ["03 / 对外呈现","发布与持续更新","发布后进入 App；需要纠正时可下架并重新生成。"]
        ].map(([n,t,d])=>el("div",{class:"flow-item"},el("span",{},n),el("h3",{},t),el("p",{},d)))),
        el("a",{href:"#contents"},"进入内容审核 →")),
      panel("当前运行配置",null,el("div",{},keyline("运行环境",data.environment),keyline("生成进程",data.worker?.status==="ok"?"正常":"不可用"),keyline("上游数据",data.mcp_mode==="fixture"?"演示模式":"MCP HTTP"),keyline("生成模型",data.llm_mode==="fixture"?"演示模型":data.model),keyline("历史失败任务",data.jobs.failed||0)),
        el("a",{href:"#settings"},"管理配置 →"))),
    panel("最近的平台任务","可打开任务查看查询路径和证据覆盖。",
      data.latest_job?table(["任务","状态","创建时间","操作"],[[kind(data.latest_job.kind)+" · "+data.latest_job.job_id.slice(0,8),badge(data.latest_job.status),date(data.latest_job.created_at),button("查看详情",()=>showJob(data.latest_job.job_id),"text-button")]]):empty("还没有平台生成任务","从快讯与专题中选择一项规则，生成第一篇草稿。",el("a",{href:"#presets"},"配置研究规则 →"))));
}
function selectField(label,name,values,current) {
  const select=el("select",{name},values.map(([value,text])=>el("option",{value},text)));select.value=current;
  return el("label",{},label,select);
}
function filterbar(kindFilter=false) {
  const statusOptions=page==="jobs"?["all","queued","running","succeeded","failed"]:["all","draft","published","rejected","withdrawn"];
  const form=el("form",{class:"toolbar"},
    selectField("状态","status",statusOptions.map(v=>[v,v==="all"?"全部状态":labels[v]]),filters.status),
    kindFilter?selectField("内容类型","kind",[["all","全部类型"],["brief","快讯"],["topic_report","专题报告"]],filters.kind):null,
    kindFilter?el("label",{class:"search"},"按标题查找",el("input",{name:"q",value:filters.q,placeholder:"输入关键词",maxlength:200})):null,
    page==="jobs"?el("label",{class:"search"},"任务 ID",el("input",{name:"job_id",value:filters.q,
      placeholder:"粘贴完整任务 ID",maxlength:36,pattern:"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"})):null,
    el("button",{class:"secondary",type:"submit"},"筛选"));
  form.onsubmit=event=>{
    event.preventDefault();filters.status=form.elements.status.value;
    if(kindFilter){filters.kind=form.elements.kind.value;filters.q=form.elements.q.value;}
    if(page==="jobs")filters.q=form.elements.job_id.value.trim();
    offset=0;renderPage();
  };
  return form;
}
async function contents() {
  const session=token, version=pageVersion;
  const active=()=>session===token && version===pageVersion;
  const load=pageOffset=>api("/contents?"+new URLSearchParams({...filters,offset:pageOffset}));
  const initial=await load(offset);
  const list=el("div"), result=el("div",{role:"status"});
  const count=el("span",{class:"muted"});
  const publish=el("button",{type:"button",class:"primary"},"一键发布");

  function showRows(data, retry=new Set()) {
    const choices=[];
    const all=el("input",{type:"checkbox","aria-label":"全选本页待审核稿件"});
    let busy=false;
    function updateSelection() {
      const selected=choices.filter(({checkbox})=>checkbox.checked).length;
      count.textContent=selected?`已选 ${selected} 篇`:"可勾选本页待审核稿件";
      all.checked=selected>0 && selected===choices.length;
      all.indeterminate=selected>0 && selected<choices.length;
      all.disabled=busy || choices.length===0;
      publish.disabled=busy || selected===0;
      choices.forEach(({checkbox})=>{checkbox.disabled=busy;});
    }
    all.onchange=()=>{
      choices.forEach(({checkbox})=>{checkbox.checked=all.checked;});
      updateSelection();
    };
    const rows=data.items.map(item=>{
      const checkbox=item.status==="draft" && item.card_kind!=="lead"?el("input",{type:"checkbox",checked:retry.has(item.id),
        "aria-label":"选择稿件 "+item.title,onchange:updateSelection}):null;
      if(checkbox)choices.push({item,checkbox});
      return [item.card_kind==="lead"?badge("一线·单篇审核"):checkbox,
        el("div",{},button(item.title,()=>showContent(item.id),"row-title"),el("div",{class:"sub"},item.summary)),
        item.manual?"手动快讯":kind(item.kind),el("div",{},badge(item.status),item.pinned?badge("置顶"):null,item.is_demo?badge("demo"):null),
        date(item.published_at||item.requested_at),button("查看与审核",()=>showContent(item.id),"text-button")];
    });
    updateSelection();
    publish.onclick=async()=>{
      const batch=choices.filter(({checkbox})=>checkbox.checked).map(({item})=>item);
      if(!active() || busy || !batch.length)return;
      busy=true;
      updateSelection();
      const failures=[];
      let published=0;
      for(const [index,item] of batch.entries()) {
        if(session!==token)return;
        result.textContent=`正在发布第 ${index+1} 篇，共 ${batch.length} 篇…`;
        try {
          await submitModeration(item,"publish","管理员批量发布");
          published++;
        } catch(error) {
          failures.push({item,message:error.message});
        }
      }
      if(session!==token)return;
      const summary=`已发布 ${published} 篇，${failures.length} 篇未发布。`;
      if(!active()) {toast(summary,failures.length>0);return;}
      clear(result,el("div",{class:"notice info"},summary,
        failures.length?el("ul",{},failures.map(({item,message})=>el("li",{},el("strong",{},item.title)," · ",message))):null));
      try {
        let refreshed=await load(offset);
        if(!active())return;
        if(offset>0 && offset>=refreshed.total) {
          const previousOffset=Math.max(0,Math.floor((refreshed.total-1)/20)*20);
          refreshed=await load(previousOffset);
          if(!active())return;
          offset=previousOffset;
        }
        showRows(refreshed,new Set(failures.map(({item})=>item.id)));
      } catch(error) {
        if(active())result.append(el("p",{class:"inline-error"},"列表刷新失败。请点击「刷新数据」后继续。", " ",error.message));
      }
    };
    const grid=rows.length?table([all,"标题 / 摘要","类型","状态","发布时间 / 生成时间","操作"],rows)
      :empty("当前没有匹配的内容","可以调整筛选条件，或从研究规则生成一篇草稿。");
    grid.classList.add("review-table");
    clear(list,grid,pagination(data.total));
  }

  showRows(initial);
  return panel("平台内容库","只有平台内容进入此列表。用户的私人定制内容保持独立。",el("div",{},filterbar(true),
    el("div",{class:"review-actions"},publish,count),result,list),
    el("div",{class:"review-actions"},el("a",{href:"#presets"},"生成内容 →"),
      button("手动发布快讯",()=>openManualBrief(),"primary")));
}
function modal(title,body) {$("#modal-title").textContent=title;clear($("#modal-content"),body);if(!$("#modal").open)$("#modal").showModal();}
async function showContent(id) {
  const session=token, version=pageVersion;
  const item=await api("/contents/"+id);
  if(!session || session!==token || version!==pageVersion)return;
  const actions=el("div",{class:"dialog-actions"});
  if(item.job_id)actions.append(button("查看生成过程",()=>showJob(item.job_id)));
  if(item.editor)actions.append(button("编辑快讯",()=>openManualBrief(item),"primary"));
  if(item.manual && item.status==="published")actions.append(button(item.pinned?"取消置顶":"置顶快讯",async()=>{
    await post("/manual-briefs/"+item.id+"/pin",{pinned:!item.pinned,expected_revision:item.moderation_revision});
    if(session!==token || !actions.isConnected)return;
    $("#modal").close();toast(item.pinned?"已取消置顶":"已置顶");await renderPage();
  }));
  if(["draft","withdrawn","rejected"].includes(item.status))actions.append(button("审核并发布",()=>moderate(item,"publish"),"primary"));
  if(item.status==="draft")actions.append(button("退回稿件",()=>moderate(item,"reject"),"danger"));
  if(item.status==="published")actions.append(button("下架内容",()=>moderate(item,"withdraw"),"danger"));
  const body=el("div",{},
    item.editor?actions:null,
    el("div",{},badge(item.status)," ",badge(kind(item.kind)),item.is_demo?badge("demo"):null),
    item.card_kind==="lead"?el("p",{class:"notice"},"前沿线索·未核。请打开原文核对出处、时间和转述范围。发布后仍标为未核，不能作为事实报道。"):null,
    item.is_demo?el("p",{class:"notice"},"这是一篇演示稿件，包含合成数据，仅用于验证流程。"):null,
    item.moderation?.hits?.length?panel("内容检查 · "+item.moderation.version,
      "命中 "+item.moderation.total+" 组词项，按风险排序，最多展示 100 组。",
      table(["处置","字段","命中词","所在语境","词库"],item.moderation.hits.map(hit=>[
        ({block:"禁止发布",review:"人工复核",observe:"观察",medical:"医药语境"})[hit.level],
        hit.field,hit.word+" × "+hit.count,hit.context,hit.category]))):null,
    el("h2",{class:"article-title"},item.title),el("p",{class:"article-summary"},item.summary),
    item.editor?manualArticle(item.editor):adminImages(item.media),
    el("div",{class:"muted"},"生成时间 "+date(item.requested_at)+" · 内容版本 "+item.revision),
    item.editor?null:item.sections?.length?item.sections.map(s=>el("section",{class:"article-section"},el("h3",{},s.heading),
      el("p",{},s.text),el("small",{class:"muted"},"引用卡片："+(s.citation_ids||[]).join("、")))):el("div",{class:"article-body"},item.body),
    el("h3",{},"证据与引用"),
    item.citations.map(c=>el("div",{class:"citation"},el("span",{class:"citation-number"},"["+c.number+"] "+c.card_id),
      el("p",{},c.snapshot.source_name||"来源名称未提供"),el("p",{},"证据版本："+(c.evidence_version_id||"未提供")),
      item.card_kind==="lead" || item.manual ?el("div",{},el("p",{},c.snapshot.lead?.unverified_note),
        (c.snapshot.citations||[]).filter(ref=>/^https?:\/\//i.test(ref?.source_url)).map(ref=>
          el("a",{href:ref.source_url,target:"_blank",rel:"noopener noreferrer"},"查看原始出处 · "+(ref.source_id||"原文")))):null,
      details("展开证据快照",c.snapshot))),
    details("覆盖范围、缺口与自动核验",item.coverage),item.editor?null:actions);
  modal("内容预览与审核",body);
}
async function library() {
  const [candidates, briefs, reports] = await Promise.all([
    api('/library/candidates?offset='+offset), api('/library?kind=brief&offset='+libraryOffsets.brief),
    api('/library?kind=topic_report&offset='+libraryOffsets.topic_report)]);
  const rows = candidates.items.map(item => [item.title, badge(item.kind), date(item.published_at),
    button('预览并收录', () => curateDialog(item.id), 'text-button')]);
  const themes = data => data.items.map(item => [item.title, badge(item.kind),
    item.available_content_count+' 篇已发布', item.managed_by_preset ? '预置主题' : button('停止推荐', async()=>{
      await post('/library/'+item.topic_id+'/archive');toast('已停止推荐，已发布文章仍保留。');await renderPage();
    }, 'text-button')]);
  const directory=(label,kind,data)=>panel(label, '文章只有审核发布后才对用户可见；停止推荐不会撤回已有文章。',
    el('div',{},table(['主题','类型','可复用内容','操作'],themes(data)),el('div',{class:'pagination'},
      libraryOffsets[kind]>0 && button('上一页'+label,async()=>{libraryOffsets[kind]=Math.max(0,libraryOffsets[kind]-20);await renderPage();}),
      data.next_offset!=null && button('下一页'+label,async()=>{libraryOffsets[kind]=data.next_offset;await renderPage();}))));
  return el('div', {}, directory('推荐快讯主题','brief',briefs),directory('推荐专题','topic_report',reports),
    panel('用户内容候选', '原稿保持私人所有。确认适合公开后收录副本，再到内容审核发布。',
      rows.length ? table(['内容','类型','生成时间','操作'],rows) : empty('暂无候选内容','用户成功生成内容后会出现在这里。')), pagination(candidates.total));
}

async function curateDialog(id) {
  const session=token, version=pageVersion;
  const active=()=>Boolean(session) && session===token && version===pageVersion;
  const item = await api('/library/candidates/'+id);
  if(!active())return;
  let themes = await api('/library?kind='+item.kind+'&limit=100');
  if(!active())return;
  const target = selectField('收录到哪个主题','target', [['','新建公共主题'], ...themes.items.map(t=>[t.topic_id,t.title])], '');
  const search=el('input',{placeholder:'主题较多时，输入关键词查找',maxlength:100,'aria-label':'查找已有公共主题'});
  const searchThemes=button('查找已有主题',async()=>{
    const result=await api('/library?kind='+item.kind+'&limit=100&q='+encodeURIComponent(search.value.trim()));
    if(!active())return;
    themes=result;
    target.querySelector('select').replaceChildren(el('option',{value:''},'新建公共主题'),
      ...themes.items.map(t=>el('option',{value:t.topic_id},t.title)));
    form.elements.target.onchange();
  });
  const form = el('form', {}, el('h3',{},item.title), el('p',{},item.summary),
    el('div',{class:'article-body'},item.body),
    el('p',{class:'notice'},'请核对正文适合公开，未包含个人或保密信息。主题需求请改写为面向所有用户的描述。收录不会重新调用模型。'),
    search,searchThemes,target,
    el('label',{},'公共主题名称',el('input',{name:'title',required:true,maxlength:200,value:item.title})),
    el('label',{},'公共研究需求',el('textarea',{name:'prompt',required:true,minlength:2,maxlength:4000,rows:4})),
    el('button',{type:'submit',class:'primary'},'收录为待审核内容'));
  form.elements.target.onchange=()=>{
    const selected=themes.items.find(t=>t.topic_id===form.elements.target.value);
    form.elements.title.disabled=form.elements.prompt.disabled=Boolean(selected);
    form.elements.title.value=selected?.title || item.title;form.elements.prompt.value=selected?.prompt || '';
  };
  form.onsubmit=event=>{event.preventDefault();perform(form.querySelector('button[type=submit]'),async()=>{
    if(!active())return;
    const result=await post('/library/candidates/'+id+'/curate',{
      title:form.elements.title.value.trim(),prompt:form.elements.prompt.value.trim(),
      target_topic_id:form.elements.target.value || null,
      expected_revision:item.revision,expected_moderation_revision:item.moderation_revision});
    if(!active())return;
    toast('已收录，请核对引用后发布。');await showContent(result.content_id);
  });};
  modal('预览并收录为公共内容',form);
}

function submitModeration(item,action,reason,acknowledge=false) {
  return post("/contents/"+item.id+"/moderation",{action,expected_revision:item.moderation_revision,reason,...(acknowledge?{acknowledge_lead:true}:{})});
}
function moderate(item,action) {
  const lead=action==="publish" && item.card_kind==="lead";
  const words={publish:"发布内容",reject:"退回稿件",withdraw:"下架内容"};
  const form=el("form",{},el("p",{},item.title),
    el("div",{class:"notice info"},action==="publish"?"发布后内容将进入 App 平台列表。请确认结论与证据一致。":"操作后该内容不会出现在 App 平台列表中。"),
    lead?el("label",{},el("input",{type:"checkbox",name:"leadCheck",required:true}),"已核对原文，确认以未核线索发布并保留标识"):null,
    field("审核说明"+(action==="publish" && !lead?"（选填）":"（必填）"),"reason","", {textarea:true,required:lead || action!=="publish",maxlength:2000}),
    el("p",{class:"inline-error",role:"alert"}),el("div",{class:"form-actions"},button("返回预览",()=>showContent(item.id)),el("button",{type:"submit",class:action==="publish"?"primary":"danger"},words[action])));
  form.onsubmit=event=>{event.preventDefault();submitForm(form,async()=>{
    await submitModeration(item,action,form.elements.reason.value,lead && form.elements.leadCheck.checked);
    $("#modal").close();toast("已"+({publish:"发布",reject:"退回",withdraw:"下架"}[action]));await renderPage();
  });};
  modal(words[action],form);
}
async function loadConfig() {configState=await api("/configuration");return configState;}
async function saveConfig(document,secrets={}) {
  configState=await api("/configuration",{method:"PUT",body:json({expected_revision:configState.revision,document,secrets})});return configState;
}
async function presets() {
  const {document}=await loadConfig();
  return el("div",{},el("div",{class:"notice info"},"研究规则决定“持续关注什么”；Skill 决定“怎样找证据、形成判断”。关闭自动更新后，仍可手动生成。"),
    el("div",{class:"panel-header"},el("div",{},el("h2",{},"平台研究规则"),el("p",{},"共 "+document.presets.length+" 项 · 配置版本 "+configState.revision)),button("＋ 新建研究规则",()=>presetEditor(),"primary")),
    document.presets.length?el("div",{class:"rule-grid"},document.presets.map(p=>el("article",{class:"rule-card"},
      el("div",{class:"rule-top"},badge(kind(p.kind)),badge(p.enabled?"自动更新":"手动触发")),
      el("h3",{},p.title),el("p",{},p.prompt),
      el("div",{class:"rule-meta"},el("span",{},"Skill · "+p.skill_id),el("span",{},"周期 · "+p.interval_minutes+" 分钟"),el("span",{},p.publication_mode==="auto"?"自动发布":"人工审核")),
      el("div",{class:"rule-footer"},button("编辑规则",()=>presetEditor(p.key),"text-button"),button("生成一篇",()=>runPreset(p),"primary"))))):
      empty("先创建一个研究规则","输入你希望持续关注的研究问题。"));
}
async function runPreset(preset) {
  if(preset.kind==="brief") {
    const today=new Date(Date.now()+8*3600000).toISOString().slice(0,10);
    const form=el("form",{},el("p",{},"按事件日期选择，起止日期均包含当天（北京时间）。资料不足时可扩大范围重新生成。"),
      selectField("时间范围","period",[["1","今天"],["7","近 7 天"],["30","近 30 天"],["custom","自定义"]],"1"),
      field("开始日期","start",today,{type:"date",required:true}),field("结束日期","end",today,{type:"date",required:true}),
      el("p",{class:"inline-error",role:"alert"}),el("button",{type:"submit",class:"primary"},"按所选范围生成"));
    form.elements.period.onchange=()=>{const days=Number(form.elements.period.value);if(days){form.elements.start.value=new Date(Date.parse(today+"T00:00:00Z")-(days-1)*86400000).toISOString().slice(0,10);form.elements.end.value=today;}};
    for(const key of ["start","end"])form.elements[key].onchange=()=>{form.elements.period.value="custom";};
    form.onsubmit=event=>{event.preventDefault();submitForm(form,async()=>{
      const start=form.elements.start.value,end=form.elements.end.value;
      if(!start||!end||start>end)throw new Error("请选择有效日期，开始日期不能晚于结束日期。");
      await submitPreset(preset,{date_range:{start,end}});
    });};
    modal("生成快讯 · "+preset.title,form);return;
  }
  await submitPreset(preset,null);
}
async function submitPreset(preset,body) {
  const result=await post("/presets/"+encodeURIComponent(preset.key)+"/runs",body,{"Idempotency-Key":requestKey()});
  toast("任务已提交。"+(preset.publication_mode==="auto"?"校验通过后自动发布。":"生成完成后进入待审核列表。"));
  await showJob(result.job_id);
}
function field(label,name,value,options={}) {
  const {textarea=false,hint,...attrs}=options;
  const control=textarea?el("textarea",{name,...attrs},typeof value==="object"?json(value):value):el("input",{name,value,...attrs});
  return el("label",{},label,control,hint?el("div",{class:"hint"},hint):null);
}
async function submitForm(form,work) {
  const error=form.querySelector(".inline-error");if(error)error.textContent="";
  const submit=form.querySelector("button[type=submit]");submit.disabled=true;
  try{await work();}catch(exc){if(error)error.textContent=exc.message;else toast(exc.message,true);}finally{submit.disabled=false;}
}
function parseObject(text,label) {
  let result;try{result=JSON.parse(text);}catch{throw new Error(label+"必须是有效的 JSON 对象");}
  if(!result||typeof result!=="object"||Array.isArray(result))throw new Error(label+"必须是 JSON 对象");
  return result;
}
function presetEditor(key) {
  const existing=configState.document.presets.find(p=>p.key===key);
  const p=existing||{key:"",kind:"brief",title:"",prompt:"",skill_id:"basic",scope:{},interval_minutes:1440,enabled:false,publication_mode:"manual"};
  const form=el("form",{},el("div",{class:"form-grid"},
    field("规则编号","key",p.key,{required:true,pattern:"(?:[a-z0-9_]|-){1,80}",disabled:!!existing,hint:"英文小写、数字、下划线或短横线。创建后固定。"}),
    selectField("类型","kind",[["brief","快讯"],["topic","专题"]],p.kind),
    el("div",{class:"wide"},field("名称","title",p.title,{required:true,maxlength:200})),
    el("div",{class:"wide"},field("研究问题","prompt",p.prompt,{textarea:true,required:true,minlength:2,maxlength:4000,placeholder:"希望了解什么变化？需要解释哪些影响？"})),
    selectField("研究方法 / Skill","skill_id",configState.document.skills.map(s=>[s.id,s.id+" · v"+s.version]),p.skill_id),
    field("更新间隔（分钟）","interval_minutes",p.interval_minutes,{type:"number",min:5,max:525600,required:true}),
    el("div",{class:"wide"},field("研究范围（JSON）","scope",p.scope,{textarea:true,hint:'例如 {"space_code":"CN"}；留空对象 {} 表示不额外限定范围。值须为字符串。'})),
    selectField("发布方式","publication_mode",[["manual","生成草稿 → 管理员审核"],["auto","核验通过后自动发布"]],p.publication_mode),
    el("label",{class:"check-label"},el("input",{name:"enabled",type:"checkbox",checked:p.enabled}),"开启定时更新")),
    el("p",{class:"inline-error",role:"alert"}),
    el("div",{class:"form-actions"},existing?button("删除规则",()=>removePreset(p),"danger"):null,
      el("button",{type:"submit",class:"primary"},"保存规则")));
  form.elements.kind.disabled=!!existing;
  form.onsubmit=event=>{event.preventDefault();submitForm(form,async()=>{
    const f=form.elements;const updated={key:existing?existing.key:f.key.value.trim(),kind:f.kind.value,title:f.title.value.trim(),
      prompt:f.prompt.value.trim(),skill_id:f.skill_id.value,scope:parseObject(f.scope.value,"研究范围"),
      interval_minutes:Number(f.interval_minutes.value),enabled:f.enabled.checked,publication_mode:f.publication_mode.value};
    const document=structuredClone(configState.document);const index=document.presets.findIndex(x=>x.key===key);
    if(index<0)document.presets.push(updated);else document.presets[index]=updated;
    await saveConfig(document);$("#modal").close();toast("规则已保存，后续任务使用新配置");await renderPage();
  });};
  modal(existing?"编辑研究规则":"新建研究规则",form);
}
async function removePreset(p) {
  if(!window.confirm("删除规则「"+p.title+"」？历史稿件和任务会保留；关联平台专题将归档。"))return;
  const doc=structuredClone(configState.document);doc.presets=doc.presets.filter(x=>x.key!==p.key);await saveConfig(doc);
  $("#modal").close();toast("规则已删除，历史内容保留");await renderPage();
}
const stageLabels = {
  starting:"领取任务",planning:"制定研究配方",research:"检索证据",prepare:"整理证据",
  draft:"撰写稿件",review:"审核稿件",persist:"保存结果"
};
const activityLabels = {research_decision:"研究决策",reading_material:"回读材料",context_compaction:"整理上下文"};
const operationLabels = {initialize:"建立连接",list_tools:"加载工具",completion:"生成"};
function duration(ms) {
  if(!Number.isFinite(ms))return "—";
  const seconds=Math.max(0,Math.floor(ms/1000));
  const hours=Math.floor(seconds/3600),minutes=Math.floor(seconds%3600/60);
  return `${hours?hours+" 小时 ":""}${minutes?minutes+" 分 ":""}${seconds%60} 秒`;
}
function stageName(job) {
  if(job.progress?.lease_expired)return "等待 worker 接管";
  if(job.status==="queued")return job.attempt_count?"等待重试":"等待领取";
  return stageLabels[job.progress?.stage]||(job.status==="running"?"阶段暂未上报":"—");
}
async function jobs() {
  const params=new URLSearchParams({status:filters.status,offset});
  if(filters.q)params.set("job_id",filters.q);
  const data=await api("/jobs?"+params);
  const rows=data.items.map(j=>[
    el("div",{},button(j.preset_key||j.job_id.slice(0,8),()=>showJob(j.job_id),"row-title"),el("div",{class:"sub"},j.prompt)),
    kind(j.kind),badge(j.status),stageName(j),j.attempt_count,date(j.created_at),
    button("查看过程",()=>showJob(j.job_id),"text-button")
  ]);
  return panel("平台生成任务","任务详情保留查询轨迹、证据覆盖、失败原因和本次配置快照。",
    el("div",{},filterbar(),rows.length?table(["研究规则 / 问题","类型","状态","当前阶段","尝试次数","创建时间","操作"],rows):empty("没有匹配的任务","从快讯与专题中提交一次生成任务。"),pagination(data.total)));
}
function jobProgressView(job) {
  const progress=job.progress||{}, active=progress.active_call;
  const started=Date.parse(progress.stage_started_at);
  const ended=progress.stage_finished_at?Date.parse(progress.stage_finished_at):Date.now();
  const events=(progress.events||[]).slice().reverse();
  const isPending=["queued","running"].includes(job.status);
  const origin=active?.channel==="mcp"?"MCP":"模型";
  const currentCall=active?`${origin} · ${operationLabels[active.operation]||active.operation}${active.activity?" · "+(activityLabels[active.activity]||active.activity):""} · 已等待 ${duration(Date.now()-Date.parse(active.started_at))}`:null;
  const stageCaption=isPending?"当前阶段":"最后阶段";
  return el("section",{class:"panel", "aria-label":"生成进度"},
    el("h3",{},"生成进度"),
    keyline(stageCaption,stageName(job)),
    keyline("阶段耗时",job.status==="queued"?"—":duration(ended-started)),
    keyline("最近进展",progress.last_progress||"暂无进展记录"),
    keyline("进展时间",date(progress.last_progress_at)),
    currentCall?keyline("当前调用",currentCall):null,
    progress.calls?keyline("累计调用数",`MCP ${progress.calls.mcp||0} 次 · 模型 ${progress.calls.model||0} 次`):null,
    progress.task_limit_seconds?keyline("任务总时限",duration(progress.task_limit_seconds*1000)+"（含自动重试）"):null,
    progress.question?keyline("研究问题",progress.question):null,
    progress.research_step?keyline("最近查询",progress.research_step+" · 已取得 "+(progress.evidence_count||0)+" 份证据"):null,
    progress.duration_ms?keyline("累计调用耗时","MCP "+duration(progress.duration_ms.mcp||0)+" · 模型 "+duration(progress.duration_ms.model||0)):null,
    progress.model_limit?keyline("累计模型调用上限",progress.model_limit+" 次"):null,
    progress.tokens?keyline("Token","输入 "+progress.tokens.input+" · 输出 "+progress.tokens.output+(progress.tokens.partial?"（部分用量缺失）":"")):null,
    progress.tokens?keyline("累计模型费用估算",progress.tokens.cost==null?"未配置单价":"¥"+progress.tokens.cost+(progress.tokens.partial?"（不完整）":"")):null,
    progress.reading?keyline("重复回读",Math.round(100*progress.reading.repeated/Math.max(1,progress.reading.chars))+"%"):null,
    progress.evidence_stats?evidenceStats(progress.evidence_stats):null,
    progress.lease_expired?el("p",{class:"notice"},"上一次执行租约已到期，正在等待空闲 worker 接管。"):null,
    events.length?el("details",{},el("summary",{},"最近调用和阶段记录"),
      table(["时间","事件","耗时"],events.map(event=>[date(event.at),event.message,
        event.duration_ms==null?"—":event.duration_ms<1000?`${event.duration_ms} 毫秒`:duration(event.duration_ms)]))):null
  );
}
async function showJob(id) {
  renderJob(await api("/jobs/"+id));
}
function evidenceStats(s) {
  return el("div",{},keyline("证据筛选",s.evidence_count+" 份 → "+s.selected_count+" 份 · 重复卡号 "+s.duplicates+"/"+s.hits),
    keyline("材料规模",s.source_chars+" 字符 → "+s.selected_chars+" 字符"),
    keyline("检索停止原因",s.stop_reason),details("来源分布",s.sources));
}
function renderJob(j) {
  const id=j.job_id, result=j.result||{}, query=result.query||{};
  const live=el("div",{},jobProgressView(j));
  const actions=el("div",{class:"dialog-actions"},button("刷新状态",()=>showJob(id)));
  if(["running","queued"].includes(j.status))actions.append(button("停止任务",async()=>{
    if(!confirm("停止当前任务？已完成的阶段会保留，正在执行的请求可能仍会计费。"))return;
    await post("/jobs/"+id+"/cancel");await showJob(id);
  },"danger"));
  if(j.status==="failed")actions.append(button("从已保存阶段恢复",async()=>{
    const next=await post("/jobs/"+id+"/retry?resume=true",null,{"Idempotency-Key":requestKey()});
    await showJob(next.job_id);
  }));
  if(j.result_id)actions.append(button("预览成稿",()=>showContent(j.result_id),"primary"));
  if(j.status==="failed")actions.append(button("按当前配置重试",async()=>{
    const next=await post("/jobs/"+id+"/retry",null,{"Idempotency-Key":requestKey()});toast("已创建新任务，原失败记录保留");await showJob(next.job_id);
  },"primary"));
  modal("任务详情",el("div",{},el("div",{},badge(j.status)," ",badge(kind(j.kind))),
    el("h3",{class:"article-title"},j.input.prompt),
    j.window?keyline("事件时间范围",j.window.start+" 至 "+j.window.end+"（不含结束时刻）"):null,
    keyline("任务编号",j.job_id),keyline("创建时间",date(j.created_at)),keyline("完成时间",date(j.finished_at)),
    keyline("执行尝试",j.attempt_count),keyline("发布策略",j.input.publication_mode==="auto"?"自动发布":"人工审核"),
    j.error_message?el("div",{class:"notice"},j.error_code+" · "+j.error_message):null,
    live,
    result.outline?.length?details("研究提纲及候选证据",result.outline):null,
    query.cards?.length?details("证据目录",query.cards.map(c=>({id:c.card_id,title:c.title,source:c.source_name,date:c.event_date}))):null,
    el("h3",{},"查询路径"),
    (query.trace||[]).length?query.trace.map((step,index)=>el("div",{class:"trace"},
      el("strong",{},(index+1)+". "+step.tool),details("调用参数与返回信息",step))):
      el("p",{class:"muted"},"暂无查询轨迹。"),
    details("覆盖范围与缺口",{coverage:query.coverage,gaps:query.gaps,stop_reason:query.stop_reason}),
    details("自动核验与生成结果",result),details("本次任务配置快照",j.input),actions));
  if(["queued","running"].includes(j.status))watchJob(id,live);
}
function watchJob(id,live) {
  setTimeout(async()=>{
    const attached=()=>live.isConnected&&$("#modal").open;
    if(!attached())return;
    try{
      const latest=await api("/jobs/"+id);
      if(!attached())return;
      if(!["queued","running"].includes(latest.status)){renderJob(latest);return;}
      const expanded=live.querySelector("details")?.open;
      clear(live,jobProgressView(latest));
      const recent=live.querySelector("details");
      if(expanded&&recent)recent.open=true;
    }catch(error){
      if(!attached())return;
      let note=live.querySelector(".error");
      if(!note){note=el("p",{class:"error",role:"status"});live.append(note);}
      note.textContent="进度刷新失败，正在重试。";
    }
    watchJob(id,live);
  },4000);
}
async function skills() {
  const {document}=await loadConfig();
  return el("div",{},el("div",{class:"panel-header"},el("div",{},el("h2",{},"研究方法库"),el("p",{},"修改方法需更新版本号；已提交任务保留自己的方法快照。")),button("＋ 新建 Skill",()=>skillEditor(),"primary")),
    el("div",{class:"skill-grid"},document.skills.map(s=>el("article",{class:"rule-card"},
      el("div",{class:"rule-top"},el("span",{class:"skill-id"},s.id),badge("v"+s.version)),
      el("h3",{},s.questions[0]),el("p",{},s.questions.slice(1).join(" · ")||"基础研究与证据核查"),
      el("div",{class:"rule-meta"},el("span",{},s.sections.length+" 个正文环节"),el("span",{},s.evidence_requirements.length+" 项证据要求"),el("span",{},"至少 "+s.min_cards+" 张卡片")),
      button("查看与编辑",()=>skillEditor(s.id),"text-button")))));
}
function skillEditor(id) {
  const old=configState.document.skills.find(s=>s.id===id);
  const skill=old||{id:"",version:"1.0.0",keywords:[],questions:[],evidence_requirements:[],followups:[],sections:[],publication_rules:[],min_cards:1};
  const arrays={keywords:"匹配关键词",questions:"必答研究问题",evidence_requirements:"证据要求",followups:"扩展查询方向",sections:"正文结构",publication_rules:"发布与质量要求"};
  const form=el("form",{},el("div",{class:"notice info"},"每行填写一项。规则会进入查询与写作上下文，指导寻找证据和组织分析。"),
    el("div",{class:"form-grid"},field("Skill 编号","id",skill.id,{required:true,disabled:!!old,maxlength:80}),
      field("版本号","version",skill.version,{required:true,maxlength:40}),
      Object.entries(arrays).map(([key,title])=>field(title,key,skill[key].join("\n"),{textarea:true,required:["questions","sections"].includes(key),maxlength:16000})),
      field("最少引用卡片数","min_cards",skill.min_cards,{type:"number",min:1,max:20,required:true})),
    el("p",{class:"inline-error",role:"alert"}),el("div",{class:"form-actions"},el("button",{type:"submit",class:"primary"},"保存 Skill")));
  form.onsubmit=event=>{event.preventDefault();submitForm(form,async()=>{
    const f=form.elements;const updated={id:old?old.id:f.id.value.trim(),version:f.version.value.trim(),min_cards:Number(f.min_cards.value)};
    for(const key of Object.keys(arrays))updated[key]=f[key].value.split("\n").map(s=>s.trim()).filter(Boolean);
    const doc=structuredClone(configState.document);const index=doc.skills.findIndex(s=>s.id===id);
    if(index<0)doc.skills.push(updated);else doc.skills[index]=updated;
    await saveConfig(doc);$("#modal").close();toast("Skill 已保存");await renderPage();
  });};
  modal(old?"编辑研究方法":"新建研究方法",form);
}
function deepSeekTest(credentials,revision) {
  let version=0;
  const result=el("span",{role:"status"});
  const test=button("测试连接",async()=>{
    const f=test.form.elements;
    const key=f.deepseek_api_key.value.trim();
    if(!key && !credentials.deepseek_api_key_set){
      result.textContent="请先填写 DeepSeek 专用 API Key";
      f.deepseek_api_key.focus();
      return;
    }
    const request=++version;
    const model=f.deepseek_model.value;
    result.textContent="正在测试 "+model+"…";
    try {
      const data=await post("/configuration/test-deepseek",{model,expected_revision:revision,...(key?{api_key:key}:{})});
      if(request===version)result.textContent=data.model+" 连接成功，JSON 回复正常，耗时 "+data.elapsed_ms+" ms";
    } catch(error) {
      if(request===version)result.textContent="测试失败 · "+error.message;
    }
  });
  const row=el("div",{class:"wide",id:"deepseekTest"},test," ",result,
    el("p",{class:"muted"},"发送一次简短请求，可能产生少量费用。测试不会保存配置或切换线上模型。"));
  row.invalidate=()=>{version++;result.textContent="";};
  return row;
}

function setupModelProvider(form,credentials) {
  const f=form.elements;
  const profiles={
    deepseek:{llm_model:"deepseek-flash",llm_base_url:"https://api.deepseek.com",llm_tokenize_url:"",
      llm_context_window:1000000,llm_work_tokens:131072,llm_output_tokens:16384,llm_json_mode:"json_object"},
    compatible:{llm_model:"",llm_base_url:"",llm_tokenize_url:"",
      llm_context_window:131072,llm_work_tokens:0,llm_output_tokens:16384,llm_json_mode:"json_schema"}
  };
  const mode=()=>f.llm_mode.value==="deepseek"?"deepseek":"compatible";
  let active=mode();
  const probe=form.querySelector("#deepseekTest");
  f.deepseek_api_key.addEventListener("input",probe.invalidate);
  f.deepseek_model.addEventListener("change",probe.invalidate);
  function update() {
    const next=mode(), official=next==="deepseek";
    if(next!==active){
      for(const key of Object.keys(profiles[active])) {
        profiles[active][key]=f[key].value;
        f[key].value=profiles[next][key];
      }
      active=next;
    }
    for(const key of ["llm_model","llm_api_key","clear_llm_key","llm_tokenize_url"])
      f[key].closest("label").hidden=official;
    for(const key of ["deepseek_model","deepseek_api_key"])
      f[key].closest("label").hidden=!official;
    form.querySelector("#deepseekHelp").hidden=!official;
    probe.hidden=!official;
    probe.invalidate();
    f.deepseek_model.value=official?f.llm_model.value:profiles.deepseek.llm_model;
    f.deepseek_api_key.required=official && !credentials.deepseek_api_key_set;
    f.llm_model.required=!official;
    f.llm_base_url.readOnly=official;
    f.llm_json_mode.disabled=official;
    f.llm_context_window.max=official?"1000000":"";
    f.llm_output_tokens.max=official?"384000":"";
  }
  f.deepseek_model.onchange=()=>{f.llm_model.value=f.deepseek_model.value;};
  f.llm_mode.onchange=update;
  update();
}

async function settings() {
  const {document,credentials,revision}=await loadConfig();const c=document.connections,p=document.policy;
  const budgetFields={max_calls:"工具调用次数（0=按类型）",max_seconds:"查询时限秒数（0=按类型）",max_cards:"材料数量（0=按类型）",max_tool_chars:"结果分页字符数（0=自动，不丢弃原文）",no_progress_limit:"无进展停止阈值（0=按类型）"};
  const numberField=(title,name,value,min,max)=>field(title,name,value,{type:"number",min,...(max===undefined?{}:{max}),required:true});
  const form=el("form",{},
    el("div",{class:"notice info"},"配置存入 PostgreSQL，对后续任务生效。正在执行的任务保留提交时的配置。连接或凭据改变后，旧排队任务会失败并提示重试。"),
    panel("上游数据连接","所有业务数据从 MCP 获取。演示模式只用于验证流程。",el("div",{class:"form-grid"},
      el("div",{class:"wide"},el("strong",{},"问雷达与托管专题 · "),
        credentials.app_service_token_set ? "已配置服务凭据" : "尚未配置。请在服务器设置 BIORADAR_APP_SERVICE_TOKEN 并重启后端。"),
      selectField("MCP 模式","mcp_mode",[["fixture","演示数据"],["http","真实 MCP / Streamable HTTP"]],c.mcp_mode),
      field("MCP 服务地址","mcp_url",c.mcp_url,{placeholder:"https://upstream.example/mcp"}),
      el("div",{class:"wide"},field("当前生效的 MCP 认证头","effective_mcp_headers",credentials.mcp_headers||{},{textarea:true,readonly:true,hint:credentials.mcp_student_token_set?"Authorization 优先使用服务器的 BIORADAR_MCP_STUDENT_TOKEN；修改变量后重启后端生效。":"未设置 BIORADAR_MCP_STUDENT_TOKEN，使用已有认证头配置。"})),
      el("div",{class:"wide"},field("备用 MCP 认证头（JSON）","mcp_headers","",{textarea:true,placeholder:'{"Authorization":"Bearer ..."}',hint:"留空保持；填写 {} 清除备用配置。设置服务器 token 时，此处的 Authorization 不会覆盖它；其他请求头仍会保留。"})))),
    panel("大模型与上下文预算","支持 OpenAI 兼容接口和 DeepSeek 官方服务。两套密钥独立加密保存，页面不会回显。",el("div",{class:"form-grid"},
      selectField("模型模式","llm_mode",[["openai","OpenAI 兼容服务"],["deepseek","DeepSeek 官方服务"],["fixture","演示模型"]],c.llm_mode),
      field("模型名称","llm_model",c.llm_model,{required:true}),
      selectField("DeepSeek 模型","deepseek_model",[["deepseek-flash","DeepSeek Flash"],["deepseek-v4-pro","DeepSeek V4 Pro"]],c.llm_mode==="deepseek"?c.llm_model:"deepseek-flash"),
      el("div",{class:"wide notice info",id:"deepseekHelp"},"使用官方接口，关闭深度思考，按本地估算控制上下文。建议先用 131072 Token 工作窗口。Flash 支持配图审核，Pro 仅处理文本。切换后新任务的提示词和引用材料会发送给 DeepSeek。"),
      field("API Base URL","llm_base_url",c.llm_base_url,{required:true}),
      field("分词接口 URL","llm_tokenize_url",c.llm_tokenize_url),
      field("替换 API Key","llm_api_key","",{type:"password",autocomplete:"new-password",hint:"当前"+(credentials.llm_api_key_set?"已配置":"未配置")+"；留空保持。"}),
      el("label",{class:"check-label"},el("input",{name:"clear_llm_key",type:"checkbox"}),"清除现有 API Key"),
      field("DeepSeek API Key","deepseek_api_key","",{type:"password",autocomplete:"new-password",
        hint:credentials.deepseek_api_key_set?"已配置，留空保留当前 DeepSeek 密钥。":"首次启用需填写 DeepSeek 专用密钥。"}),
      deepSeekTest(credentials,revision),
      numberField("模型实际上下文容量","llm_context_window",c.llm_context_window,2048),
      numberField("工作窗口（0=使用模型完整上下文）","llm_work_tokens",c.llm_work_tokens,0),
      numberField("单次输出初始额度（不足时自动扩展）","llm_output_tokens",c.llm_output_tokens,256),
      numberField("模型请求读取超时秒数（0=不限）","llm_timeout_seconds",c.llm_timeout_seconds,0),
      selectField("结构化输出方式","llm_json_mode",[["json_schema","JSON Schema"],["json_object","JSON Object"]],c.llm_json_mode))),
    ...["brief","topic","compile"].map(b=>panel(({brief:"快讯",topic:"专题",compile:"专题配方编译"}[b])+"研究预算","填 0 使用任务默认值。快讯 6 次、普通专题 10 次、深度研报 16 次工具调用。",
      el("div",{class:"form-grid"},Object.entries(budgetFields).map(([key,title])=>numberField(title,b+"_"+key,p[b][key]??0,0))))),
    panel("推荐、缓存与重试","推荐分数结合新鲜度与关注标签；平台稿件在数据库中去重后分页。",
      el("div",{class:"form-grid"},
        selectField("医药语境词处理","review_medical_phrases",[["false","记录明确的医药用法，歧义转人工"],["true","医药用法也转人工"]],String(p.review_medical_phrases??false)),
        numberField("任务累计模型调用上限（0=按类型）","model_call_limit",p.model_call_limit??0,0),
        field("输入单价（元/百万 Token）","input_price_per_million",p.input_price_per_million??0,{type:"number",min:0,step:"any",required:true}),
        field("输出单价（元/百万 Token）","output_price_per_million",p.output_price_per_million??0,{type:"number",min:0,step:"any",required:true}),
        numberField("任务总时限秒数（0=按类型）","task_timeout_seconds",p.task_timeout_seconds??0,0),
        numberField("写作与复核轮数（0=3）","draft_attempts",p.draft_attempts??6,0),
        numberField("推荐时间范围（天）","feed_days",p.feed_days,1,365),
        field("关注标签权重","interest_weight",p.interest_weight,{type:"number",min:0,max:100,step:0.1,required:true}),
        field("新鲜度权重","freshness_weight",p.freshness_weight,{type:"number",min:0,max:100,step:0.1,required:true}),
        numberField("任务最大尝试次数","max_attempts",p.max_attempts,1,5),
        numberField("失败重试间隔（秒）","retry_delay_seconds",p.retry_delay_seconds,1,300),
        numberField("用户待处理任务上限","max_pending_per_user",p.max_pending_per_user,1,100),
        el("div",{class:"wide"},field("工具缓存有效期（JSON，单位秒）","cache_ttl_seconds",p.cache_ttl_seconds,{textarea:true})),
        el("div",{class:"wide"},details("其他运行策略（当前值）",{lease_seconds:p.lease_seconds,worker_poll_seconds:p.worker_poll_seconds,draft_attempts:p.draft_attempts})))),
    el("p",{class:"inline-error",role:"alert"}),
    el("div",{class:"form-actions"},el("span",{class:"muted"},"配置版本 "+configState.revision+" · "+date(configState.updated_at)),el("button",{class:"primary",type:"submit"},"保存系统配置")));
  setupModelProvider(form,credentials);
  form.onsubmit=event=>{event.preventDefault();submitForm(form,async()=>{
    const f=form.elements,doc=structuredClone(document),secrets={};
    for(const key of Object.keys(doc.connections))doc.connections[key]=typeof c[key]==="number"?Number(f[key].value):f[key].value.trim();
    for(const b of ["brief","topic","compile"])for(const key of Object.keys(budgetFields))doc.policy[b][key]=Number(f[b+"_"+key].value);
    doc.policy.review_medical_phrases=f.review_medical_phrases.value==="true";
    for(const key of ["model_call_limit","input_price_per_million","output_price_per_million","feed_days","interest_weight","freshness_weight","max_attempts","retry_delay_seconds","max_pending_per_user","task_timeout_seconds","draft_attempts"])doc.policy[key]=Number(f[key].value);
    doc.policy.cache_ttl_seconds=parseObject(f.cache_ttl_seconds.value,"缓存有效期");
    if(f.mcp_headers.value.trim())secrets.mcp_headers=parseObject(f.mcp_headers.value,"认证头");
    if(f.llm_mode.value==="deepseek") {
      if(f.deepseek_api_key.value.trim())secrets.deepseek_api_key=f.deepseek_api_key.value.trim();
    } else if(f.clear_llm_key.checked)secrets.llm_api_key="";
    else if(f.llm_api_key.value)secrets.llm_api_key=f.llm_api_key.value;
    await saveConfig(doc,secrets);toast("系统配置已保存");await renderPage();
  });};
  return form;
}
async function audit() {
  const data=await api("/audit?"+new URLSearchParams({offset}));
  const actions={"auth.login":"管理员登录","auth.logout":"退出所有会话","auth.password":"修改密码","auth.create":"创建管理员","configuration.save":"保存配置","preset.run":"生成平台内容","job.cancel":"停止任务","job.retry":"重试失败任务","content.publish":"发布内容","content.reject":"退回稿件","content.withdraw":"下架内容"};
  Object.assign(actions,{"publication.rule":"修改发布白名单","publication.held":"自动发布转人工审核","user_content.approve":"通过用户内容","user_content.reject":"退回用户内容","library.curate":"收录公共副本","library.archive":"停止主题推荐"});
  const rows=data.items.map(r=>[date(r.created_at),r.actor,actions[r.action]||r.action,
    el("span",{class:"skill-id"},r.object_id.length>30?r.object_id.slice(0,12)+"…":r.object_id),
    button("查看记录",()=>modal("操作记录",el("div",{},keyline("操作",actions[r.action]||r.action),keyline("操作者",r.actor),keyline("时间",date(r.created_at)),keyline("对象",r.object_id),el("pre",{},json(r.details)))),"text-button")]);
  return panel("可追溯的操作历史","配置记录包含修改前后的内容；凭据仅记录字段名，不保留明文。",
    el("div",{},rows.length?table(["时间","操作者","操作","对象","详情"],rows):empty("还没有操作记录","后台操作会在这里留下记录。"),pagination(data.total)));
}
function passwordDialog() {
  const form=el("form",{},el("p",{class:"muted"},"修改后所有管理员会话将失效，需要重新登录。"),
    field("当前密码","current","",{type:"password",autocomplete:"current-password",required:true,maxlength:200}),
    field("新密码（至少 12 位）","next","",{type:"password",autocomplete:"new-password",required:true,minlength:12,maxlength:200}),
    field("确认新密码","repeat","",{type:"password",autocomplete:"new-password",required:true,minlength:12,maxlength:200}),
    el("p",{class:"inline-error",role:"alert"}),el("div",{class:"form-actions"},el("button",{type:"submit",class:"primary"},"修改密码")));
  form.onsubmit=event=>{event.preventDefault();submitForm(form,async()=>{
    const f=form.elements;if(f.next.value!==f.repeat.value)throw new Error("两次输入的新密码不一致");
    await post("/auth/password",{current_password:f.current.value,new_password:f.next.value});signOut();toast("密码已修改，请重新登录");
  });};
  modal("修改管理员密码",form);
}
if(token)api("/auth/me").then(me=>enter(me.username)).catch(error=>{signOut();$("#login-error").textContent=error.message;});


function adminImages(items=[]) {
  const session=token, version=pageVersion;
  return el('div',{class:'source-gallery'},items.map(item=>{
    const holder=el('div',{class:'muted'},'正在加载原图…');
    const figure=el('figure',{},holder,el('figcaption',{},item.caption||'来源资料配图'),el('p',{class:'muted'},item.attribution||''));
    (async()=>{
      try{
        const response=await fetch(apiRoot+'/media/'+encodeURIComponent(item.handle||item.sha256),{headers:{Authorization:'Bearer '+session}});
        if(!response.ok)throw Error('原图暂不可用');
        const blob=await response.blob();
        const src=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob);});
        if(session!==token||version!==pageVersion)return;
        if(!String(src).startsWith('data:image/'))throw Error('原图格式不可用');
        const image=el('img',{src,alt:item.caption||'来源资料配图',loading:'lazy'});
        image.onerror=()=>clear(holder,'原图暂不可用');clear(holder,image);
      }catch{if(session===token&&version===pageVersion)clear(holder,'原图暂不可用，正文仍可阅读。');}
    })();
    return figure;
  }));
}

async function userContents(){
  const form=el('form',{class:'toolbar'},
    selectField('审核状态','status',[['all','全部'],['pending','待审核'],['published','已公开'],['rejected','已退回'],['withdrawn','已下架']],filters.status),
    selectField('内容类型','kind',[['all','全部类型'],['brief','快讯'],['topic_report','专题报告']],filters.kind),
    field('用户 ID','owner',filters.owner||'',{maxlength:128}),field('标题关键词','q',filters.q,{maxlength:200}),
    el('button',{type:'submit',class:'secondary'},'筛选'));
  form.onsubmit=event=>{event.preventDefault();filters={status:form.elements.status.value,kind:form.elements.kind.value,owner:form.elements.owner.value.trim(),q:form.elements.q.value.trim()};offset=0;renderPage();};
  const data=await api('/user-contents?'+new URLSearchParams({...filters,offset}));
  const rows=data.items.map(item=>[
    el('div',{},button(item.title,()=>showUserContent(item.id),'row-title'),el('div',{class:'sub'},item.summary)),
    el('div',{},item.user_name||item.user_id,el('div',{class:'sub'},item.user_id)),badge(item.kind),
    el('div',{},badge(item.status),item.source_status==='withdrawn'?el('div',{class:'sub'},'原稿已撤回'):null),date(item.published_at),
    el('div',{},button('预览与审核',()=>showUserContent(item.id),'text-button'),button('设置发布规则',()=>ruleDialog({user_id:item.user_id,kind:item.kind}),'text-button'))]);
  return panel('用户生成的快讯与专题','原稿保持私人所有；通过审核后发布独立公共副本。',el('div',{},form,
    rows.length?table(['内容','用户','类型','审核状态','生成时间','操作'],rows):empty('没有匹配的用户内容','可调整筛选条件。'),pagination(data.total)));
}
let userDialogVersion=0;
async function showUserContent(id){
  const session=token,version=pageVersion,dialog=++userDialogVersion;
  const item=await api('/user-contents/'+encodeURIComponent(id));
  if(!session||session!==token||version!==pageVersion||dialog!==userDialogVersion)return;
  const actions=el('div',{class:'dialog-actions'});
  if(item.public_id)actions.append(button('查看公开副本',()=>showContent(item.public_id)));
  if(item.source_status==='published'&&item.status!=='published'){
    actions.append(button('审核并公开',()=>userReviewDialog(item,'approve'),'primary'),button('退回',()=>userReviewDialog(item,'reject'),'danger'));
  }
  modal('用户内容预览',el('div',{},el('div',{},badge(item.kind),' ',badge(item.status)),
    el('p',{class:'muted'},'用户 ID：'+item.user_id),el('h2',{},item.title),el('p',{class:'article-summary'},item.summary),
    el('div',{class:'article-body'},item.body),adminImages(item.media),
    item.review_reason?el('p',{class:'notice'},item.review_reason):null,actions));
}
async function userReviewDialog(item,action){
  const session=token,version=pageVersion,dialog=++userDialogVersion;
  const themes=action==='approve'?await api('/library?kind='+item.kind+'&limit=100'):{items:[]};
  if(!session||session!==token||version!==pageVersion||dialog!==userDialogVersion)return;
  const target=selectField('公共主题','target',[['','新建公共主题'],...themes.items.map(t=>[t.topic_id,t.title])],'');
  const form=el('form',{},el('p',{class:'notice info'},action==='approve'?'通过后公开副本会出现在平台，原稿仍归用户所有。':'退回仅阻止公开，不删除用户原稿。'),
    action==='approve'?el('div',{},target,field('公共主题名称','title',item.title.slice(0,200),{required:true,maxlength:200}),
      field('面向读者的研究范围','prompt','持续关注“'+item.title.slice(0,200)+'”相关进展。',{textarea:true,required:true,maxlength:4000})):null,
    field('审核说明'+(action==='reject'?'（必填）':'（选填）'),'reason','',{textarea:true,required:action==='reject',maxlength:2000}),
    el('p',{class:'inline-error',role:'alert'}),el('div',{class:'form-actions'},button('返回原稿',()=>showUserContent(item.id)),
      el('button',{type:'submit',class:action==='approve'?'primary':'danger'},action==='approve'?'通过并公开':'确认退回')));
  if(action==='approve')form.elements.target.onchange=()=>{
    const selected=themes.items.find(t=>t.topic_id===form.elements.target.value);
    form.elements.title.value=selected?.title||item.title.slice(0,200);
    form.elements.prompt.value=selected?.prompt||'持续关注“'+item.title.slice(0,200)+'”相关进展。';
    form.elements.title.disabled=form.elements.prompt.disabled=Boolean(selected);
  };
  form.onsubmit=async event=>{
    event.preventDefault();const submit=form.querySelector('[type=submit]');submit.disabled=true;
    try{
      await post('/user-contents/'+item.id+'/review',{action,expected_revision:item.revision,expected_moderation_revision:item.moderation_revision,
        expected_review_revision:item.review_revision,reason:form.elements.reason.value,
        ...(action==='approve'?{title:form.elements.title.value,prompt:form.elements.prompt.value,target_topic_id:form.elements.target.value||null}:{})});
      if(session!==token||version!==pageVersion||dialog!==userDialogVersion)return;
      $('#modal').close();toast(action==='approve'?'已公开，原稿保持不变。':'已退回。');await renderPage();
    }catch(error){if(session===token&&version===pageVersion){form.querySelector('.inline-error').textContent=error.message;submit.disabled=false;}}
  };
  modal(action==='approve'?'审核并公开':'退回用户内容',form);
}
function segmentDialog(){
  const form=el("form",{},field("用户 ID","user_id","",{required:true,maxlength:128}),
    selectField("推荐偏好","segment",[["standard","默认"],["leader","管理决策"],["industry","产业"],["research","科研"]],"standard"),
    el("p",{class:"muted"},"仅影响快讯推荐顺序，不授予任何权限。"),
    el("button",{type:"submit",class:"primary"},"保存偏好"));
  const f=form.elements;
  const load=button("查询当前偏好",async()=>{
    const id=f.user_id.value.trim();
    if(!id)return;
    const data=await api("/reader-segment?"+new URLSearchParams({user_id:id}));
    if(id===f.user_id.value.trim())f.segment.value=data.segment;
  });
  f.user_id.oninput=()=>{f.segment.value="standard";};
  form.prepend(load);
  form.onsubmit=event=>{
    event.preventDefault();
    perform(form.querySelector('[type=submit]'),async()=>{
      await post("/reader-segment",{user_id:f.user_id.value.trim(),segment:f.segment.value});
      $("#modal").close();toast("已更新推荐偏好");
    });
  };
  modal("账号推荐偏好",form);
}
async function publicationRules(){
  const data=await api('/publication-rules?'+new URLSearchParams({q:filters.q,offset}));
  const search=el('form',{class:'toolbar'},field('按用户 ID 查找','q',filters.q,{maxlength:128}),el('button',{type:'submit',class:'secondary'},'查找'));
  search.onsubmit=event=>{event.preventDefault();filters.q=search.elements.q.value.trim();offset=0;renderPage();};
  return panel('按用户设置自动发布','未配置的用户默认人工审核。加入后只影响新任务，移出后不撤回已公开文章。',
    el('div',{},search,data.items.length?table(['用户','类型','发布方式','生效时间','修改人','操作'],data.items.map(r=>[
      el('div',{},r.user_name,el('div',{class:'sub'},r.user_id)),badge(r.kind),r.enabled?'自动发布':'人工审核',date(r.enabled_since),r.updated_by,
      button('修改',()=>ruleDialog(r),'text-button')])):empty('白名单为空','所有用户内容默认需人工审核。'),pagination(data.total)),
    el('div',{},button('账号推荐偏好',segmentDialog),button('添加用户规则',()=>ruleDialog(),'primary')));
}
async function ruleDialog(existing={}){
  const session=token,version=pageVersion,dialog=++userDialogVersion;
  const found=existing.user_id?await api('/publication-rules?'+new URLSearchParams({q:existing.user_id,limit:100})):{items:[]};
  if(!session||session!==token||version!==pageVersion||dialog!==userDialogVersion)return;
  const rules=found.items.filter(r=>r.user_id===existing.user_id);
  const form=el('form',{},field('用户 ID','user_id',existing.user_id||'',{required:true,maxlength:128}),
    selectField('内容类型','kind',[['brief','快讯'],['topic_report','专题报告']],existing.kind||'brief'),
    selectField('发布方式','enabled',[['false','人工审核'],['true','免人工审核，自动公开']],String(existing.enabled||false)),
    el('p',{class:'notice'},'启用后，该用户后续提交的此类内容可自动公开。历史文章和已排队任务不会批量公开；原有生成检查继续执行。'),
    el('p',{class:'inline-error',role:'alert'}),el('div',{class:'form-actions'},el('button',{type:'submit',class:'primary'},'保存发布规则')));
  if(existing.user_id)form.elements.user_id.disabled=true;
  const selected=()=>rules.find(r=>r.kind===form.elements.kind.value);
  form.elements.kind.onchange=()=>{form.elements.enabled.value=String(selected()?.enabled||false);};form.elements.kind.onchange();
  form.onsubmit=async event=>{
    event.preventDefault();const submit=form.querySelector('[type=submit]');submit.disabled=true;
    try{await post('/publication-rules',{user_id:form.elements.user_id.value.trim(),kind:form.elements.kind.value,
      enabled:form.elements.enabled.value==='true',expected_revision:selected()?.revision||0});
      if(session!==token||version!==pageVersion||dialog!==userDialogVersion)return;
      $('#modal').close();toast('发布规则已保存。');await renderPage();
    }catch(error){if(session===token&&version===pageVersion){form.querySelector('.inline-error').textContent=error.message;submit.disabled=false;}}
  };
  modal('用户发布规则',form);
}
