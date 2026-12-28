"use strict";

// Re-encode selected images locally. Neither the reader nor the preview contacts a third-party image host.
async function editorialJPEG(file) {
  if (!["image/png","image/jpeg","image/webp"].includes(file.type) || file.size > 10 * 1024 * 1024)
    throw new Error("请选择 10 MB 以内的 JPG、PNG 或 WebP 图片");
  const image = await createImageBitmap(file);
  try {
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 1600 / Math.max(image.width, image.height));
    canvas.width = Math.max(1, Math.round(image.width * scale));
    canvas.height = Math.max(1, Math.round(image.height * scale));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    for (const quality of [0.88, 0.74, 0.56, 0.4]) {
      const encoded = canvas.toDataURL("image/jpeg", quality).split(",")[1];
      if (encoded && encoded.length <= 800000) return encoded;
    }
    throw new Error("图片压缩后仍过大，请选择更小的图片");
  } finally { image.close(); }
}

async function openManualBrief() {
  const session = token, version = pageVersion;
  const columns = await api("/manual-briefs/columns");
  if (session !== token || version !== pageVersion) return;
  const url = el("input", {type:"url",required:true,placeholder:"https://x.com/… 或 https://mp.weixin.qq.com/…",maxlength:2083});
  const author = el("input", {required:true,placeholder:"原作者或公众号名称",maxlength:120});
  const column = el("select", {}, columns.map(c => el("option", {value:c.column_code}, c.label)));
  const title = el("input", {required:true, maxlength:300, placeholder:"输入快讯标题"});
  const summary = el("textarea", {rows:2, maxlength:500,placeholder:"选填，留空将使用正文开头"});
  const body = el("textarea", {required:true,rows:10, maxlength:30000,placeholder:"粘贴或编辑正文，空行分段"});
  const pinned = el("input", {type:"checkbox"});
  const file = el("input", {type:"file",accept:"image/jpeg,image/png,image/webp"});
  const thumbnail = el("div", {class:"manual-thumbnail"});
  const feedback = el("div", {role:"status",class:"hint"});
  const tools = el("fieldset", {class:"manual-editor"});
  const form = el("form", {}, tools, feedback);
  const dialog = $("#modal");
  let cover = "", undo;
  function setCover(value) {
    cover = value;
    file.value = "";
    clear(thumbnail);
    if (cover) thumbnail.append(el("img",{src:"data:image/jpeg;base64,"+cover,alt:"快讯配图"}),
      button("移除配图",()=>setCover(""),"text-button"));
  }
  function copy() { return {title:title.value.trim(), summary:summary.value.trim(), body:body.value.trim()}; }
  function applyCopy(value) {
    title.value = value.title;
    summary.value = value.summary;
    body.value = value.body;
  }
  async function edit(message, task) {
    if (tools.disabled) return;
    tools.disabled = true;
    feedback.className = "hint";
    feedback.textContent = message;
    try { feedback.textContent = await task(); }
    catch (error) { feedback.className = "inline-error"; feedback.textContent = error.message; }
    finally { tools.disabled = false; }
  }
  function validURL() {
    if (!url.reportValidity()) return false;
    const parsed = new URL(url.value);
    if (parsed.protocol !== "https:" || parsed.username || parsed.password || parsed.port)
      throw new Error("请填写不含账号密码的 HTTPS 原文链接");
    return true;
  }
  const extract = button("提取原文", () => edit("正在提取公开内容…", async () => {
    if (!validURL()) return "";
    const data = await post("/manual-briefs/import", {url:url.value});
    if (!title.value.trim()) title.value = data.title;
    if (!author.value.trim()) author.value = data.author;
    if (!body.value.trim()) body.value = data.body;
    if (data.image && !cover) {
      const [prefix, content] = data.image.split(",");
      const bytes = Uint8Array.from(atob(content), c => c.charCodeAt(0));
      setCover(await editorialJPEG(new Blob([bytes], {type:prefix.slice(5,-7)})));
    }
    return "仅填充了空白字段。长文可能只返回摘要，请对照原文核对作者并补全正文。";
  }));
  file.onchange = () => {
    const image = file.files[0];
    if (image) edit("正在处理配图…", async () => { setCover(await editorialJPEG(image)); return ""; });
  };
  const revert = button("撤销上次 AI 编辑", () => {
    applyCopy(undo);
    revert.hidden = true;
    feedback.textContent = "";
  }, "text-button");
  revert.hidden = true;
  function rewrite(action) {
    return edit("正在处理正文…", async () => {
      const before = copy();
      if (!before.body) throw new Error("请先填写正文");
      const result = await post("/manual-briefs/rewrite", {...before,action});
      undo = before;
      revert.hidden = false;
      applyCopy(result);
      return "已更新标题、摘要和正文，请核对数字、专有名词和原文含义。";
    });
  }
  const actions = (...children) => el("div", {class:"manual-actions"}, children);
  tools.append(el("label", {}, "原文链接", actions(url, extract)),
    el("div",{class:"hint"},"可提取公开的 X 帖子和微信文章。其他来源请手动填写。"),
    el("div",{class:"manual-pair"},el("label",{},"原作者",author),el("label",{},"所属栏目",column)),
    el("label",{},"标题",title), el("label",{},"摘要",summary),
    el("label",{},"正文",body),
    actions(button("翻译为中文",()=>rewrite("translate")),button("AI 润色",()=>rewrite("polish")),revert),
    el("label",{},"配图（可选）",file), thumbnail,
    actions(el("label",{class:"manual-pin"},pinned,"在首页和所属栏目置顶"),
      el("button",{type:"submit",class:"primary"},"预览快讯")));

  function show(node, heading) {
    modal(heading,node);
    dialog.scrollTop = 0;
    $("#modal-content").scrollTop = 0;
  }
  const back = () => show(form,"手动发布快讯");
  form.onsubmit = event => {
    event.preventDefault();
    if (tools.disabled) return;
    try {
      if (!validURL()) return;
      const draft = {...copy(),url:url.value,author:author.value.trim(),column:column.value,pinned:pinned.checked,cover};
      if (!draft.title || !draft.author || !draft.body) throw new Error("请填写标题、原作者和正文");
      if (!draft.summary) draft.summary = Array.from(draft.body.replace(/\s+/g," ")).slice(0,120).join("");
      const error = el("p",{role:"alert",class:"inline-error"});
      const controls = el("fieldset",{class:"manual-actions"});
      const preview = el("article",{class:"manual-preview"},
        el("div",{class:"muted"},column.selectedOptions[0].textContent,draft.pinned?" · 置顶":""),
        el("h2",{class:"article-title"},draft.title),
        actions(draft.author,el("a",{href:draft.url,rel:"noopener noreferrer",target:"_blank"},"查看原文 ↗")),
        el("p",{class:"article-summary"},"列表摘要 · "+draft.summary),
        el("div",{class:"article-body"},draft.body),
        cover && el("img",{src:"data:image/jpeg;base64,"+cover,alt:"快讯配图"}),
        el("p",{class:"hint"},"请确认署名、内容及配图使用权限。发布后所有 App 读者可见。"),error,controls);
      controls.append(button("返回编辑",back),button("确认发布",async()=>{
        controls.disabled = true;
        try { await post("/manual-briefs",draft); }
        catch (e) { controls.disabled = false; error.textContent = e.message; return; }
        if (session !== token) return;
        if (preview.isConnected) dialog.close();
        toast("快讯已发布");
        if (version === pageVersion) {
          offset = 0;
          filters = {status:"all",kind:"brief",q:""};
          await renderPage();
        }
      },"primary"));
      show(preview,"快讯预览");
    } catch (e) { feedback.className = "inline-error"; feedback.textContent = e.message; }
  };
  back();
}
