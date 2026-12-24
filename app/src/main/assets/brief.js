// Render upstream report text without inserting HTML.
globalThis.renderRadarBrief = function renderRadarBrief(result, title, openRef) {
  const el=(tag, value='', cls='')=>{
    const n=document.createElement(tag);
    n.textContent=value??'';
    n.className=cls;
    return n;
  };
  const card=el('article','','radar-brief');
  const bar=el('header','决策参考 · 专报','brief-bar');
  const date=String(result.as_of_date||result.as_of||'').slice(0,10);
  if(date)bar.append(el('span','截至 '+date));
  const root=el('div','','brief-body');
  card.append(bar,root);
  const appendix=el('details','','brief-appendix');
  appendix.append(el('summary','内部附录 · 数据口径、查询范围与证据核查索引'));
  const refs=Array.isArray(result.citations)?result.citations:[];
  const anchors=new Map();
  const web=new Map((Array.isArray(result.internet_context)?result.internet_context:[]).map(x=>[x.id,x]));
  function link(url,label) {
    try {
      const u=new URL(url);
      if(['http:','https:'].includes(u.protocol)&&!u.username&&!u.password){
        const a=el('a',label);a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a;
      }
    } catch { /* Unavailable source. */ }
    return el('span',label);
  }
  const refsList=el('div');
  refs.forEach((ref,index)=>{
    const code=String(ref.ref_id||ref.id||ref.citation_id||index+1).replace(/[\[\]]/g,'');
    const p=el('p','['+code+'] ');
    const online=web.get(code);
    const label=online?.title||ref.label||ref.title||ref.version_id||'查看原文';
    if(ref.version_id && ref.provenance_proof){
      const b=el('button',label); b.onclick=()=>openRef(ref);p.append(b);
    } else p.append(link(online?.url||ref.source_url||ref.url,label));
    const excerpt=online?.quote||ref.excerpt;
    if(ref.record_id)p.append(el('small',ref.record_id));
    if(typeof excerpt==='string'&&!/^[\s]*[\[{]/.test(excerpt))p.append(el('small',excerpt));
    anchors.set(code,p);refsList.append(p);
  });
  function citation(token) {
    const btn=el('button',token,token.startsWith('[W')?'cite-web':'cite-source');
    btn.onclick=()=>{
      appendix.open=true;
      (anchors.get(token.slice(1,-1))||appendix).scrollIntoView({block:'center'});
    };
    return btn;
  }
  function citationGroup(tokens) {
    const wrap=el('div','','brief-cites');
    if(tokens.length<=2){
      for(const token of tokens)wrap.append(citation(token));
      return wrap;
    }
    wrap.classList.add('brief-cites-fold');
    const fold=el('details');
    fold.append(el('summary','依据 '+tokens.length+' 条'));
    const list=el('div','','brief-cite-list');
    for(const token of tokens)list.append(citation(token));
    fold.append(list);
    wrap.append(fold);
    return wrap;
  }
  function rich(n,str) {
    for(const part of String(str).split(/(\[[A-Z]+\d+(?:\.\d+)*\]|【联网】|（推断[^）]*）|（据媒体）|（继承自起始卡）|https?:\/\/[^\s）。，、<>")]+|\bP[012]\b)/g)){
      if(!part)continue;
      if(/^\[[A-Z]+\d+(?:\.\d+)*\]$/.test(part)){
        n.append(citation(part));
      } else if(/^https?:/.test(part)) n.append(link(part,part));
      else if(/^(【联网】|（推断|（据媒体|（继承|P[012]$)/.test(part)) n.append(el('span',part,'mark '+(/^P\d$/.test(part)?part:'')));
      else n.append(part);
    }
    return n;
  }
  function table(rows,header,caption) {
    const wrap=el('div','','table-scroll'), t=el('table');
    const columns=Array.isArray(header)?header:[];
    if(caption)t.append(rich(el('caption'),caption));
    if(columns.length){
      const tr=el('tr');
      for(const col of columns){
        const th=rich(el('th'),col?.label??col?.title??col?.text??col?.key??col??'');
        th.scope='col';tr.append(th);
      }
      t.append(tr);
    }
    for(const row of rows){
      if(!row || typeof row!=='object')continue;
      const cells=Array.isArray(row)?row:columns.map(col=>row[col?.key??col]);
      const tr=el('tr');
      for(const cell of cells)tr.append(rich(el('td'),cell?.text??cell??''));
      t.append(tr);
    }
    wrap.append(t);return wrap;
  }
  function figure(block) {
    const f=el('figure','','report-chart');
    if(block.title)f.append(rich(el('figcaption'),block.title));
    const slot=el('article-cover','','report-chart-slot');
    f.append(slot);
    if(block.caption)f.append(rich(el('div','','chart-caption'),block.caption));
    const path=block.image_url;
    if(typeof path!=='string'||!/^\/custom-topics\/charts\/[a-f0-9]{64}\.png$/.test(path)||!block.image_proof){
      slot.textContent='图表暂不可用';
      return f;
    }
    const account=mobileApi.accountId;
    slot.loadChart=async signal=>{
      slot.textContent='正在加载图表…';
      try {
        const src=await mobileApi.request(path,{params:{proof:block.image_proof},signal});
        if(typeof src!=='string'||!src.startsWith('data:image/png;base64,'))throw Error();
        const img=el('img');
        img.alt=block.title||block.caption||'专题数据图表';
        img.src=src;
        await img.decode();
        if(signal.aborted || account!==mobileApi.accountId || !slot.isConnected)return;
        const zoom=el('button');
        zoom.type='button';
        zoom.setAttribute('aria-label','放大图表');
        zoom.onclick=()=>{
          const full=zoom.classList.toggle('full-size');
          zoom.setAttribute('aria-label',full?'缩小图表':'放大图表');
        };
        zoom.append(img);
        slot.replaceChildren(zoom);
      } catch {
        if(signal.aborted)return;
        const retry=el('button','图表加载失败，点击重试','chart-retry');
        retry.onclick=()=>{slot.ready=false;slot.enqueue();};
        slot.replaceChildren(retry);
      }
    };
    return f;
  }
  function chart(c) {
    const labels=c.labels||c.x, data=c.series;
    const kind=c.chart_type||c.type;
    if(!['bar','grouped_bar','funnel'].includes(kind)||!Array.isArray(labels)||!Array.isArray(data))return null;
    const sets=data.every(v=>typeof v==='number')?[{values:data}]:data;
    const max=Math.max(1,...sets.flatMap(s=>s.values||s.data||[]).map(Math.abs));
    if(!Number.isFinite(max))return null;
    const f=el('figure');f.append(el('figcaption',c.title||'数据对比'));
    labels.forEach((label,i)=>{
      f.append(el('strong',label));
      sets.forEach((s,j)=>{
        const val=(s.values||s.data||[])[i];
        if(!Number.isFinite(val))return;
        const h=c.highlight_zone;
        const hot=[h].flat().some(v=>v===i||v===label||(i>=v?.start&&i<=v?.end));
        const line=el('div','','series');
        const bar=el('i');
        bar.style.width=(Math.abs(val)*100/max)+'%';
        bar.style.background=hot?'#b91c1c':j%2?'#0f766e':'#1e3a5f';
        if(kind==='funnel')bar.style.margin='auto';
        const track=el('div');track.append(bar);
        line.append(track,el('span',[s.name,val,c.unit].filter(x=>x!=null).join(' ')));f.append(line);
      });
    });
    if(c.source)f.append(rich(el('small'),c.source));
    return f;
  }
  root.append(rich(el('h2'),result.title||title||'决策参考 · 专报'));
  if(result.subtitle)root.append(el('small',result.subtitle));
  function summary(text) {
    const box=el('blockquote');
    box.append(el('strong','核心提要','brief-label'),rich(el('div'),text.replace(/^【核心提要】/,'').trim()));
    root.append(box);
    return box;
  }
  const structured=Array.isArray(result.answer_blocks)&&result.answer_blocks.length>0;
  if(!structured&&result.summary)summary(result.summary);
  let section=root;
  function markdown(value) {
    const lines=String(value).split('\n');
    for(let i=0;i<lines.length;i++){
      const line=lines[i].trim().replace(/^#+\s*/,'').replace(/\*\*/g,'');
      if(!line)continue;
      if(line.startsWith('【内部附录')||line.startsWith('内部附录'))section=appendix;
      if(/^```chart-json/.test(line)){
        const data=[];
        while(++i<lines.length&&!lines[i].trim().startsWith('```'))data.push(lines[i]);
        try {const f=chart(JSON.parse(data.join('\n')));if(f){section.append(f);continue;}}catch{}
        section.append(el('pre',data.join('\n')));continue;
      }
      if(line.startsWith('|') && lines[i+1]?.match(/^\s*\|[\s:|-]+\|/)){
        const cells=s=>s.trim().slice(1,-1).split('|').map(x=>x.trim());
        const rows=[];i++;
        while(lines[i+1]?.trim().startsWith('|'))rows.push(cells(lines[++i]));
        section.append(table(rows,cells(line)));continue;
      }
      if(line.startsWith('【核心提要】'))summary(line);
      else section.append(rich(el(/^#/.test(lines[i])?'h3':'p'),line));
    }
  }
  const blocks=structured?result.answer_blocks:result.blocks;
  let previous='';
  let previousCitations='';
  if(Array.isArray(blocks)&&blocks.length)for(const b of blocks){
    if(!b)continue;
    const text=typeof b==='string'?b:b.text||b.content||b.title||'';
    const heading=b.heading||'';
    if(!structured&&/^【?(内部附录|证据附录)/.test(heading||text))section=appendix;
    const isSummary=heading==='核心提要';
    if(heading && heading!==previous && !isSummary && (b.type==='paragraph'||heading!==b.title)) section.append(el('h3',heading));
    if(heading && heading!==previous) previousCitations='';
    if(heading)previous=heading;
    let target=section;
    if(b.type==='figure'){
      target=figure(b);section.append(target);
    } else if(b.type==='table'&&Array.isArray(b.rows)) section.append(table(b.rows,b.columns||b.headers,b.caption));
    else if(['chart','chart-json','bar','grouped_bar','funnel'].includes(b.type)){
      const c=b.chart||b.data||b;
      section.append(chart(c)||el('pre',JSON.stringify(c)));
    } else if(isSummary && text)target=summary(text);
    else if(structured&&text)section.append(rich(el('p','','report-paragraph'),text));
    else if(text)markdown(text);
    const ids=[b.citation_ids,b.cites].filter(Array.isArray).flat();
    if(ids.length){
      const tokens=[], seen=new Set();
      for(const id of ids.map(value=>String(value).replace(/[\[\]]/g,''))){
        if(!id||seen.has(id))continue;
        seen.add(id);
        const token='['+id+']';
        if(!String(text).includes(token)&&!String(b.caption||'').includes(token))tokens.push(token);
      }
      const signature=[...tokens].sort().join('|');
      if(tokens.length&&signature!==previousCitations){
        previousCitations=signature;
        target.append(citationGroup(tokens));
      }else if(!tokens.length)previousCitations='';
    } else previousCitations='';
  } else markdown(result.markdown||result.report_markdown||result.body||result.content||'');
  if(result.coverage_statement)appendix.append(el('p',result.coverage_statement));
  appendix.append(refsList);root.append(appendix);
  return card;
};
