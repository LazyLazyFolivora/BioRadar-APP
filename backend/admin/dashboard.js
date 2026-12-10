"use strict";

// Operator-only draft. Nothing is published until the explicit publish action.
window.DashboardEditor = (() => {
  let saved, draft, dirty = false, selected = 0, host, status, busy = false;
  let epoch = 0, draftVersion = 0;
  const kinds = {bar:"柱状图",stack:"堆叠柱状图",group:"分组柱状图",percent:"百分比构成",line:"折线图",
    rank:"排名",donut:"环形图",map:"地区地图",network:"靶点网络",records:"药品名单"};
  const changed = () => {dirty = true; draftVersion++; updateStatus();};
  function updateStatus() {
    if (!status || !saved) return;
    const cache = saved.cache.backend === 'redis' ? 'Redis' : '开发进程内存';
    status.textContent = `${dirty ? '有未发布修改' : '与已保存版本一致'} · ${cache}：${saved.cache.status === 'ready' ? '已同步' : '待同步'} · `
      + `最近修改：${saved.updated_by} ${saved.updated_at ? date(saved.updated_at) : ''}`;
    status.className = saved.cache.status === 'ready' ? 'muted' : 'error';
  }
  function edit(label, value, update, type = 'text') {
    const input = el(type === 'textarea' ? 'textarea' : 'input',
      {type: type === 'textarea' ? undefined : type, value: value ?? '', 'aria-label': label});
    if (type === 'number') input.step = 'any';
    input.addEventListener('input', () => {
      const next = type === 'number' ? input.value === '' ? NaN : Number(input.value) : input.value;
      input.setCustomValidity(type === 'number' && !Number.isFinite(next) ? '请输入有效数值' : '');
      update(next); changed();
    });
    return el('label', {}, label, input);
  }
  function select(label, value, choices, update) {
    const control = el('select', {'aria-label': label}, choices.map(([key, text]) => el('option', {value:key}, text)));
    control.value = String(value);
    control.addEventListener('change', () => {update(control.value); changed();});
    return el('label', {}, label, control);
  }
  function download() {
    const url = URL.createObjectURL(new Blob([json(draft)], {type:'application/json'}));
    const link = el('a', {href:url,download:'dashboard.json'}); document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function receive(data) {draftVersion++;saved = data; draft = structuredClone(data.publication); dirty = false; selected = Math.min(selected, draft.boards.length - 1);}
  async function publish() {
    if (busy) return;
    if (!host.reportValidity()) return;
    const lifetime = epoch, originalHost = host;
    busy = true;
    // Lock the entire draft while awaiting publication, so late edits are not discarded.
    host.querySelectorAll('input,select,textarea,button').forEach(n => n.disabled = true);
    try {
      const result = await api('/dashboard', {method:'PUT', body:json({expected_revision:saved.revision, publication:draft})});
      if (lifetime !== epoch) return;
      receive(result); draw();
      toast(result.cache.status === 'ready' ? '看板已发布。重新加载数据的客户端将取得新版。' : '配置已保存，但 Redis 未同步。请点击“同步缓存”重试。', result.cache.status !== 'ready');
    } finally {
      if (lifetime === epoch) {
        busy = false;
        host?.querySelectorAll('input,select,textarea,button').forEach(n => n.disabled = false);
      }
      originalHost.querySelectorAll('input,select,textarea,button').forEach(n => n.disabled = false);
    }
  }
  function records(board) {
    const list = el('div'), search = el('input', {type:'search',placeholder:'搜索药名或字段内容', 'aria-label':'搜索看板药品'});
    let page = 0;
    const update = () => {
      const needle = search.value.trim().toLowerCase();
      const rows = board.records.filter(r => (r.name + ' ' + r.fields.map(f => f[1]).join(' ')).toLowerCase().includes(needle));
      const total = Math.max(1, Math.ceil(rows.length / 20)); page = Math.min(page, total - 1);
      clear(list, table(['编号','药品','操作'], rows.slice(page*20, page*20+20).map(r => [r.id,r.name,
        button('编辑字段', () => {
          const content = el('div', {class:'dashboard-form'}, edit('药品名称',r.name,v=>r.name=v),
            r.fields.map((pair,i) => edit(pair[0], pair[1], v=>r.fields[i][1]=v, 'textarea')),
            el('p',{class:'muted'},'这里编辑展示字段。图表统计独立维护，不会自动根据药品字段重新计算。'),
            button('完成编辑',()=>{$('#modal').close(); update();}));
          modal(r.name,content);
        })])), el('div',{class:'toolbar'},
          button('上一页',()=>{page=Math.max(0,page-1); update();}),
          el('span',{},`共 ${rows.length} 条 · 第 ${page+1}/${total} 页`),
          button('下一页',()=>{page=Math.min(total-1,page+1); update();})));
    };
    search.addEventListener('input',()=>{page=0;update();}); update();
    return el('div',{},search,list);
  }
  function panelEditor(p) {
    const form = el('div',{class:'dashboard-form'},
      edit('图表标题',p.title,v=>p.title=v), edit('单位',p.unit,v=>p.unit=v),
      edit('数据来源',p.source,v=>p.source=v),edit('图表说明',p.note,v=>p.note=v,'textarea'),
      select('电脑端占用列数',p.desktop_span || 1,[[1,'1 列'],[2,'2 列'],[3,'整行']],v=>p.desktop_span=Number(v)));
    if (!['network','records'].includes(p.kind)) {
      form.append(select('图表类型',p.kind,Object.entries(kinds).filter(([k])=>!['network','records'].includes(k)
        && (p.series.length===1 || !['bar','donut','rank','map'].includes(k))),v=>p.kind=v));
      const rows = p.categories.map((category,i) => [
        edit(`分类 ${i+1}`,category,v=>p.categories[i]=v),
        ...p.series.map(s=>edit(`${category} · ${s.name}`,s.values[i],v=>s.values[i]=v,'number'))]);
      form.append(el('p',{class:'muted'},'数值和逐药明细相互独立，请同时核对统计口径。数据表展示直接使用下列序列。'));
      p.series.forEach((s,i)=>form.append(edit(`系列 ${i+1} 名称`,s.name,v=>s.name=v)));
      form.append(table(['分类',...p.series.map(s=>s.name)],rows));
      if (p.percentLabels) form.append(table(['分类','补充百分比'],p.categories.map((c,i)=>[c,edit(c+' 百分比',p.percentLabels[i],v=>p.percentLabels[i]=v,'number')])));
      // Legacy source tables may have extra columns. They remain editable and
      // explicitly labeled; never silently override series with stale table data.
      if (p.table) form.append(el('details',{},el('summary',{},'原表补充字段（独立维护）'),
        table(p.table.headers,p.table.rows.map((row,i)=>row.map((v,j)=>edit(`${i+1} 行 ${p.table.headers[j]}`,v,
          next=>p.table.rows[i][j]=next,typeof v==='number'?'number':'text'))))));
    } else if (p.kind === 'network') {
      form.append(table(['靶点 A','靶点 B','共现数量','关联药品编号'],p.edges.map(e=>[e.source,e.target,e.count,e.ids.join('、')])));
      form.append(el('p',{class:'muted'},'网络节点与连线须成套保持一致；复杂结构请通过下方完整配置导入修改。'));
    } else form.append(el('p',{},`关联药品：${p.ids.join('、')}`));
    return form;
  }
  function draw() {
    const lifetime = epoch;
    const b = draft.boards[selected], props = draft.presentation;
    status = el('p'); updateStatus();
    const theme = el('select',{'aria-label':'选择看板主题'},draft.boards.map((item,i)=>el('option',{value:i},item.title)));
    theme.value = String(selected); theme.onchange = () => {selected=Number(theme.value); draw();};
    const toolbar = el('div',{class:'toolbar'},status,
      button('发布修改',publish,'primary'), button('导出当前配置',download),
      button('重新加载',async()=>{if(dirty && !confirm('放弃未发布修改并加载服务端版本？'))return;
        const version=draftVersion;const result=await api('/dashboard');if(lifetime!==epoch)return;
        if(version!==draftVersion)throw Error('加载期间有新的编辑，已保留当前草稿。请再次加载。');receive(result);draw();}),
      button('同步缓存',async()=>{const result=await post('/dashboard/sync');if(lifetime!==epoch)return;
        saved.cache=result.cache;updateStatus();toast('已从持久化配置同步缓存');}));
    const common = el('div',{class:'dashboard-form'},
      edit('资料快照日期',draft.snapshot_date,v=>draft.snapshot_date=v,'date'),
      select('电脑端列数',props.desktop_columns,[[1,'1'],[2,'2'],[3,'3']],v=>props.desktop_columns=Number(v)),
      select('宽屏列数',props.wide_columns,[[1,'1'],[2,'2'],[3,'3']],v=>props.wide_columns=Number(v)),
      select('轻量动效',props.motion?'on':'off',[['on','开启'],['off','关闭']],v=>props.motion=v==='on'),
      edit('图表配色（逗号分隔的 #RRGGBB）',props.palette.join(', '),v=>props.palette=v.split(',').map(s=>s.trim())),
      el('p',{class:'muted'},'手机端固定每张图独占一行。修改后，已缓存的 App 继续显示旧版，重新加载时取得新版。'));
    const properties = el('div',{class:'dashboard-form'},theme,
      edit('主题标题',b.title,v=>b.title=v),edit('副标题',b.subtitle,v=>b.subtitle=v),edit('统计期间',b.period,v=>b.period=v),
      edit('总数',b.total,v=>b.total=v,'number'),edit('总数单位',b.unit,v=>b.unit=v),edit('来源文件',b.workbook,v=>b.workbook=v),
      edit('口径提示',b.coverage_note,v=>b.coverage_note=v,'textarea'),
      edit('数据说明（每行一条）',b.notes.join('\n'),v=>b.notes=v.split('\n'),'textarea'),
      table(['指标名称','值'],b.metrics.map((m,i)=>[edit(`指标 ${i+1}`,m[0],v=>m[0]=v),edit(`指标 ${i+1} 数值`,m[1],v=>m[1]=v,typeof m[1]==='number'?'number':'text')])));
    const charts = el('div',{},b.panels.map((p,i)=>el('details',{class:'dashboard-panel-editor'},
      el('summary',{},`${i+1}. ${p.title} · ${kinds[p.kind]}`),panelEditor(p),
      el('div',{class:'toolbar'},button('上移',()=>{if(i>0){[b.panels[i-1],b.panels[i]]=[b.panels[i],b.panels[i-1]];changed();draw();}}),
        button('下移',()=>{if(i<b.panels.length-1){[b.panels[i+1],b.panels[i]]=[b.panels[i],b.panels[i+1]];changed();draw();}})))));
    const jsonInput = el('textarea',{'aria-label':'完整看板配置',rows:14,value:json(draft)});
    const file = el('input',{type:'file',accept:'.json,application/json','aria-label':'导入看板 JSON'});
    file.onchange = async () => {
      try {if(file.files[0]?.size>7*1024*1024)throw Error('文件不能超过 7 MiB'); if(file.files[0])jsonInput.value=await file.files[0].text();}
      catch(error){toast(error.message,true);}
    };
    const advanced = el('details',{},el('summary',{},'完整配置导入 / 复杂结构编辑'),
      el('p',{class:'muted'},'导入 Excel 转换生成的 JSON，可新增主题、图表、药品或网络关系。先应用到草稿，再点击发布。'),file,jsonInput,
      button('应用完整配置到草稿',async()=>{
        const value=JSON.parse(jsonInput.value);
        if(value.schema_version!==1 || !value.boards?.length || !value.presentation)throw Error('配置缺少主题或展示属性');
        // Detailed validation happens server-side before any publication is written.
        value.boards.forEach(b=>{if(!b.metrics||!b.panels||!b.records||!b.notes)throw Error('主题结构不完整');});
        const version=draftVersion;
        const checked=await post('/dashboard/validate',{expected_revision:saved.revision,publication:value});
        if(lifetime!==epoch)return;
        if(version!==draftVersion)throw Error('校验期间有新的编辑，已保留当前草稿，请重新导入。');
        draft=checked.publication;selected=0;changed();draw();
      }));
    clear(host,toolbar,panel('展示属性','数据和图表属性一起下发，前端按配置渲染。',common),
      panel('主题与指标',`${b.records.length} 条药品 · ${b.panels.length} 个图表`,properties),
      panel('图表数据','展开图表可以修改数值、展示类型和说明。',charts),
      panel('药品明细','支持搜索和逐条修改展示字段。',records(b)),panel('完整配置','',advanced));
    if(busy)host.querySelectorAll('input,select,textarea,button').forEach(n=>n.disabled=true);
  }
  window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
  return {
    async render() {
      const lifetime=epoch;
      if (!saved) {
        const result=await api('/dashboard');
        if(lifetime!==epoch)return el('div');
        if(!saved)receive(result);
      }
      host=el('form',{class:'dashboard-editor',onsubmit:event=>event.preventDefault()});draw();return host;
    },
    reset() {epoch++;saved=draft=host=status=null;dirty=busy=false;selected=0;}
  };
})();
