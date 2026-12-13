"use strict";

async function featuredEditor() {
  const config = await api("/featured");
  const rows = config.items;
  const covers = ["研判", "前沿", "代谢", "偶联药物", "区域"];
  const list = el("div");
  const automatic = el("input", {type:"checkbox", checked:config.automatic});
  const state = el("span", {class:"muted", role:"status"});
  const publish = button("保存并发布", async () => {
    const payload = {revision:config.revision, automatic:automatic.checked, items:rows};
    const section = list.closest("section");
    section.inert = true;
    try {
      const result = await api("/featured", {method:"PUT", body:json(payload)});
      config.revision = result.revision;
      toast("官方精选已发布");
      if (list.isConnected) await renderPage();
    } finally {
      section.inert = false;
    }
  }, "primary");
  function dirty() {
    state.textContent = "有未发布的修改";
    publish.disabled = false;
  }
  automatic.onchange = dirty;

  function edit(index) {
    const item = rows[index] || {source:"upstream", enabled:true, pinned:false, cover:0, labels:[]};
    const label = el("input",{required:true,maxlength:80,value:item.label || ""});
    const description = el("input",{maxlength:200,value:item.description || ""});
    const labels = el("input",{value:item.labels.join("、"),placeholder:"用顿号或逗号分隔，最多 12 项"});
    const source = el("select",{},el("option",{value:"upstream"},"上游专题"),el("option",{value:"local"},"本地平台专题"));
    source.value = item.source;
    const key = el("input",{maxlength:128,placeholder:"例如 adc_global",value:item.source==="upstream" ? item.topic_id || "" : ""});
    const local = el("select",{},el("option",{value:""},"选择已启用的平台专题"),
      config.choices.map(row=>el("option",{value:row.topic_id},row.label)));
    if (item.source==="local") local.value = item.topic_id;
    local.onchange = () => { if (!label.value.trim() && local.value) label.value = local.selectedOptions[0].textContent; };
    const upstreamField = el("label",{},"上游专题编号",key);
    const localField = el("label",{},"平台专题",local);
    source.onchange = () => {
      const upstream = source.value === "upstream";
      localField.hidden = local.disabled = key.required = upstream;
      upstreamField.hidden = key.disabled = local.required = !upstream;
    };
    source.onchange();
    const cover = el("select",{},covers.map((name,i)=>el("option",{value:i},name)));
    cover.value = String(item.cover);
    const enabled = el("input",{type:"checkbox",checked:item.enabled});
    const warning = el("div",{class:"inline-error",role:"alert"});
    const form = el("form",{},el("div",{class:"form-grid"},
      el("label",{},"来源",source),upstreamField,localField,
      el("label",{},"展示名称",label),el("label",{},"封面插图",cover),
      el("label",{class:"wide"},"简介",description),el("label",{class:"wide"},"筛选标签",labels),
      el("label",{},enabled,"上架")), warning,
      el("div",{class:"dialog-actions"},button("取消",()=>$("#modal").close()),
        el("button",{class:"primary",type:"submit"},"确定")));
    form.onsubmit = event => {
      event.preventDefault();
      const id = source.value==="local" ? local.value : key.value.trim();
      const tags = [...new Set(labels.value.split(/[,，、]/).map(value=>value.trim()).filter(Boolean))];
      if (!label.value.trim() || !id) { warning.textContent="请填写展示名称并关联专题"; return; }
      if (rows.some((row,i)=>i!==index && row.topic_id===id)) { warning.textContent="该专题已经添加"; return; }
      if (tags.length>12 || tags.some(tag=>tag.length>32)) { warning.textContent="最多 12 个标签，每个不超过 32 字"; return; }
      rows[index] = {...item,source:source.value,topic_id:id,label:label.value.trim(),
        description:description.value.trim(),labels:tags,cover:Number(cover.value),enabled:enabled.checked};
      $("#modal").close();
      draw(); dirty();
    };
    modal(rows[index] ? "编辑精选" : "新增精选",form);
  }

  function draw() {
    rows.sort((a,b)=>Number(b.pinned)-Number(a.pinned));
    const body = el("tbody");
    rows.forEach((row,index)=>{
      const stats = config.stats[row.topic_id];
      const actions = el("div",{class:"row-actions"});
      function action(text,work) {
        actions.append(button(text,()=>{work();draw();dirty();},"text-button"));
      }
      actions.append(button("编辑",()=>edit(index),"text-button"));
      action(row.pinned?"取消置顶":"置顶",()=>{row.pinned=!row.pinned;});
      for (const delta of [-1,1]) {
        const next = index + delta;
        if (rows[next]?.pinned === row.pinned) action(delta<0?"上移":"下移",()=>{
          [rows[index],rows[next]]=[rows[next],rows[index]];
        });
      }
      action(row.enabled?"下架":"上架",()=>{row.enabled=!row.enabled;});
      actions.append(button("删除",()=>{
        if (!confirm("从精选移除「"+row.label+"」？原专题和文章将保留。")) return;
        rows.splice(index,1); draw(); dirty();
      },"text-button"));
      body.append(el("tr",{},el("td",{},row.pinned && "置顶 · ",el("strong",{},row.label),
        el("div",{class:"sub",title:row.description},row.description || "—")),
        el("td",{},row.source==="local"?"平台专题":"上游专题",el("div",{class:"sub",title:row.topic_id},row.topic_id)),
        el("td",{},stats ? stats.count+" 篇" : "发布后统计",el("div",{class:"sub"},date(stats?.latest))),
        el("td",{},el("span",{class:row.enabled?"badge published":"badge"},row.enabled?"已上架":"已下架")),
        el("td",{},actions)));
    });
    clear(list, rows.length ? el("div",{class:"table-scroll"},el("table",{},
      el("thead",{},el("tr",{},["专题","关联来源","已发布 / 最近更新","状态","操作"].map(t=>el("th",{},t)))),body))
      : el("div",{class:"empty"},"还没有精选入口"));
  }

  draw();
  publish.disabled = true;
  return panel("精选入口","置顶项优先。保存后，用户下次进入专题页即可看到更新。",
    el("div",{},list,el("label",{class:"check-label"},automatic,"在精选入口下方自动列出其他已发布的平台专题"),
      el("div",{class:"form-actions"},state,publish)),
    button("新增精选",()=>edit(rows.length)));
}
