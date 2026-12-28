"use strict";

// Preserve small original JPEGs. Convert other images locally before publication.
async function editorialJPEG(file) {
  if (!["image/png","image/jpeg","image/webp"].includes(file.type) || file.size > 10 * 1024 * 1024)
    throw new Error("请选择 10 MB 以内的 JPG、PNG 或 WebP 图片");
  const image = await createImageBitmap(file);
  try {
    if (file.type === "image/jpeg" && file.size <= 600000 && Math.max(image.width,image.height) <= 2048) {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let raw = "";
      for (let i=0;i<bytes.length;i+=16384) raw += String.fromCharCode(...bytes.subarray(i,i+16384));
      if (/\xff[\xc0\xc2]\x00\x11\x08/.test(raw) && raw.endsWith("\xff\xd9")) return btoa(raw);
    }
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

const pictureMarker = /\[\[图片([1-9]\d{0,3})\]\]/g;
const inlineFormat = /\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|<(https?:\/\/[^\s>]+)>/g;
const imageSrc = data => "data:image/jpeg;base64,"+data;

async function embeddedJPEG(data) {
  const [prefix,content] = data.split(",");
  const bytes = Uint8Array.from(atob(content), c=>c.charCodeAt(0));
  return editorialJPEG(new Blob([bytes],{type:prefix.slice(5,-7)}));
}

// Construct preview nodes from text. Never inject HTML from imported articles.
function manualArticle({body,images}) {
  const article = el("div",{class:"manual-preview article-body"});
  function format(parent,text,allowBold=true) {
    let start = 0;
    for (const match of text.matchAll(inlineFormat)) {
      parent.append(text.slice(start,match.index));
      if (match[1] && allowBold) {
        const bold = el("strong");
        format(bold,match[1],false);
        parent.append(bold);
      } else if (match[3] || match[4]) {
        parent.append(el("a",{target:"_blank",rel:"noopener noreferrer",href:match[3]||match[4]},match[2]||match[4]));
      } else parent.append(match[0]);
      start = match.index+match[0].length;
    }
    parent.append(text.slice(start));
  }
  body.split(pictureMarker).forEach((part,i)=>{
    if (i%2) article.append(images[part]?el("img",{src:imageSrc(images[part]),alt:"图片"+part}):"配图缺失");
    else if (part.trim()) {
      const paragraph = el("p");
      format(paragraph,part.trim());
      article.append(paragraph);
    }
  });
  return article;
}

async function openManualBrief(item=null) {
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
  const file = el("input", {type:"file",accept:"image/jpeg,image/png,image/webp",multiple:"",hidden:true});
  const word = el("input", {type:"file",accept:".docx",hidden:true});
  const thumbnail = el("div", {class:"manual-thumbnail"});
  const feedback = el("div", {role:"status",class:"hint"});
  const tools = el("fieldset", {class:"manual-editor"});
  const form = el("form", {class:"manual-form"}, feedback, tools);
  const dialog = $("#modal");
  let images = {}, undo;
  const marker = key => "[[图片"+key+"]]";
  function replaceText(text,start=body.selectionStart,end=body.selectionEnd) {
    if (body.value.length+text.length-(end-start)>body.maxLength) throw Error("正文超过 30000 字");
    body.setRangeText(text,start,end,"end");
    body.focus();
  }
  function drawImages() {
    clear(thumbnail);
    for (const [key,data] of Object.entries(images)) {
      const remove = () => {
        body.value = body.value.replaceAll(marker(key),"");
        delete images[key];
        revert.hidden = true;
        drawImages();
      };
      const move = () => {
        const tag = marker(key), cursor = body.selectionStart;
        const before = body.value.slice(0,cursor).replaceAll(tag,"");
        const after = body.value.slice(cursor).replaceAll(tag,"");
        if (before.includes("[[图片") && before.lastIndexOf("[[图片")>before.lastIndexOf("]]")) return;
        body.value = before+tag+after;
        body.setSelectionRange(before.length+tag.length,before.length+tag.length);
        body.focus();
      };
      thumbnail.append(el("div",{},data?el("img",{src:imageSrc(data),alt:"图片"+key}):"原图缺失",
        el("div",{},"图片"+key,button("移到光标",move,"text-button"),button("移除",remove,"text-button"))));
    }
  }
  function insertImages(values,at) {
    if (Object.keys(images).length+values.length>20) throw Error("最多插入 20 张图片");
    const added = {};
    let n = 1;
    for (const value of values) {
      while (images[n] || added[n] || body.value.includes(marker(n))) n++;
      added[n++] = value;
    }
    replaceText("\n\n"+Object.keys(added).map(marker).join("\n\n")+"\n\n",at,at);
    Object.assign(images,added);
    revert.hidden = true;
    drawImages();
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
  const extract = button("提取原文", () => {
    if (!validURL()) return;
    return edit("正在提取公开内容…", async () => {
      const data = await post("/manual-briefs/import", {url:url.value});
      if (!title.value.trim()) title.value = data.title;
      if (!author.value.trim()) author.value = data.author;
      if (!body.value.trim()) body.value = data.body;
      if (data.image && !Object.keys(images).length) insertImages([await embeddedJPEG(data.image)],0);
      return "仅填充了空白字段。长文可能只返回摘要，请对照原文核对作者并补全正文。";
    });
  });
  file.onchange = () => {
    const files = [...file.files], at = body.selectionStart;
    file.value = "";
    if (files.length) edit("正在处理配图…",async()=>{
      if (Object.keys(images).length+files.length>20) throw Error("最多插入 20 张图片");
      const converted = [];
      for (const image of files) converted.push(await editorialJPEG(image));
      insertImages(converted,at);
      return "已插入 "+files.length+" 张配图";
    });
  };
  word.onchange = () => {
    const source = word.files[0];
    word.value = "";
    if (!source) return;
    edit("正在读取 Word 图文…",async()=>{
      if (!/\.docx$/i.test(source.name) || source.size>10*1024**2) throw Error("请选择 10 MB 以内的 .docx 文件");
      const data = await api("/manual-briefs/docx",{method:"POST",body:source,
        headers:{"Content-Type":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}});
      const converted = {};
      for (const [key,value] of Object.entries(data.images)) converted[key] = await embeddedJPEG(value);
      undo = {...copy(),images};
      revert.hidden = false;
      applyCopy({...data,title:data.title||title.value});
      images = converted;
      drawImages();
      return "已导入 "+Object.keys(images).length+" 张配图，请核对标题和正文。";
    });
  };
  const revert = button("撤销导入或 AI 编辑", () => {
    applyCopy(undo);
    images = undo.images;
    drawImages();
    revert.hidden = true;
    feedback.textContent = "";
  }, "text-button");
  revert.hidden = true;
  function rewrite(action) {
    return edit("正在处理正文…", async () => {
      const before = copy();
      if (!before.body) throw new Error("请先填写正文");
      const result = await post("/manual-briefs/rewrite", {...before,action});
      const markers = text => (text.match(pictureMarker)||[]).join();
      if (markers(result.body)!==markers(before.body)) throw Error("AI 改动了配图位置，已保留原稿");
      undo = {...before,images};
      revert.hidden = false;
      applyCopy(result);
      return "已更新标题、摘要和正文，请核对数字、专有名词和原文含义。";
    });
  }
  const actions = (...children) => el("div", {class:"manual-actions"}, children);
  const selection = () => body.value.slice(body.selectionStart,body.selectionEnd);
  const linkURL = el("input",{type:"url",placeholder:"https://…","aria-label":"链接地址"});
  const linkTools = actions(linkURL,button("插入链接",()=>{
    const href = new URL(linkURL.value);
    if (!/^https?:$/.test(href.protocol) || href.username || href.password) throw Error("请填写有效的网页地址");
    const target = href.href.replaceAll("(","%28").replaceAll(")","%29");
    replaceText(selection()?"["+selection()+"]("+target+")":"<"+target+">");
    linkTools.hidden = true;
    linkURL.value = "";
  }),button("取消",()=>{linkTools.hidden=true;linkURL.value="";},"text-button"));
  linkTools.hidden = true;
  tools.append(word,file,
    actions(button("导入 Word",()=>word.click()),el("span",{class:"hint"},".docx · 10 MB 以内，导入将替换图文和摘要，可撤销"),revert),
    el("label", {}, "原文链接", actions(url, item?null:extract)),
    el("div",{class:"hint"},item?"原文链接和发布时间保持不变。":"可提取公开的 X 帖子和微信文章。其他来源请手动填写。"),
    el("div",{class:"manual-pair"},el("label",{},"原作者",author),el("label",{},"所属栏目",column)),
    el("label",{},"标题",title), el("label",{},"摘要",summary),
    actions(el("strong",{},"正文"),button("加粗",()=>{
      const value = selection();
      if (!value.trim() || value.includes("[[图片")) throw Error("请先选中要加粗的文字");
      replaceText(value.split("\n").map(line=>line.trim()?line.replace(line.trim(),()=>"**"+line.trim()+"**"):line).join("\n"));
    }),button("链接",()=>{linkTools.hidden=false;linkURL.focus();}),button("插入图片",()=>file.click()),
      button("翻译为中文",()=>rewrite("translate"),"text-button"),button("AI 润色",()=>rewrite("polish"),"text-button")),
    linkTools,body,el("div",{class:"hint"},"在正文中放好光标后插图，第一张图用作封面。可剪切图片标记调整位置，发布前请预览。"),thumbnail,
    actions(el("label",{class:"manual-pin"},pinned,"在首页和所属栏目置顶"),
      el("button",{type:"submit",class:"primary"},"预览快讯")));

  function show(node, heading) {
    modal(heading,node);
    dialog.scrollTop = 0;
    $("#modal-content").scrollTop = 0;
  }
  const back = () => show(form,item?"编辑快讯":"手动发布快讯");
  form.onsubmit = event => {
    event.preventDefault();
    if (tools.disabled) return;
    try {
      if (!validURL()) return;
      const draft = {...copy(),url:url.value,author:author.value.trim(),column:column.value,pinned:pinned.checked,images};
      const ids = Array.from(draft.body.matchAll(pictureMarker),m=>m[1]);
      if (ids.length!==Object.keys(images).length || new Set(ids).size!==ids.length || ids.some(id=>!images[id]) ||
          draft.body.replace(pictureMarker,"").includes("[[图片")) throw Error("配图标记缺失或重复，请移除多余图片或把图片移回正文");
      const article = manualArticle(draft);
      const plain = [...article.querySelectorAll("p")].map(p=>p.textContent).join(" ").trim();
      if (!draft.title || !draft.author || !plain) throw new Error("请填写标题、原作者和正文");
      if (!draft.summary) draft.summary = Array.from(plain.replace(/\s+/g," ")).slice(0,120).join("");
      if (item) draft.expected_revision = item.moderation_revision;
      const error = el("p",{role:"alert",class:"inline-error"});
      const controls = el("fieldset",{class:"manual-actions"});
      const preview = el("article",{class:"manual-preview"},
        el("div",{class:"muted"},column.selectedOptions[0].textContent,draft.pinned?" · 置顶":""),
        el("h2",{class:"article-title"},draft.title),
        actions(draft.author,el("a",{href:draft.url,rel:"noopener noreferrer",target:"_blank"},"查看原文 ↗")),
        el("p",{class:"article-summary"},"列表摘要 · "+draft.summary),
        article,
        el("p",{class:"hint"},"请确认署名、内容及配图使用权限。发布后所有 App 读者可见。"),error,controls);
      controls.append(button("返回编辑",back),button(item?"确认更新":"确认发布",async()=>{
        controls.disabled = true;
        try { await post(item?"/manual-briefs/"+item.id+"/edit":"/manual-briefs",draft); }
        catch (e) { controls.disabled = false; error.textContent = e.message; return; }
        if (session !== token) return;
        if (preview.isConnected) dialog.close();
        toast(item?"快讯已更新":"快讯已发布");
        if (version === pageVersion) {
          if (!item) { offset = 0; filters = {status:"all",kind:"brief",q:""}; }
          await renderPage();
        }
      },"primary"));
      show(preview,"快讯预览");
    } catch (e) { feedback.className = "inline-error"; feedback.textContent = e.message; }
  };
  if (item) {
    url.value=item.editor.url;
    url.readOnly=true;
    author.value=item.editor.author;
    column.value=item.editor.column;
    pinned.checked=item.pinned;
    applyCopy({...item,body:item.editor.body});
    images=item.editor.images;
    drawImages();
  }
  body.setAttribute("aria-label","正文");
  back();
}
