'use strict';

const facultyMetrics = [
  ['achievement', '标志性成果', '分'], ['undergrad', '本专科教学', '工作量'],
  ['graduate_hours', '研究生授课', '学时'], ['other', '学生指导与教学辅助', '工作量'],
  ['total_contract', '合同＋立项', '万元'], ['total_receipt', '到账合计', '万元'],
  ['h_contract', '横向合同', '万元'], ['h_receipt', '横向到账', '万元'],
  ['v_contract', '纵向立项', '万元'], ['v_receipt', '纵向到账', '万元']
];

function facultyNumber(value) {
  return value == null ? '—' : value.toLocaleString('zh-CN', {maximumFractionDigits:2});
}

// The API reports funding in 万元. Scale only the displayed value, never the radar or ranking.
function facultyDisplay(value, unit) {
  if (value == null) return ['—', ''];
  if (unit === '万元') {
    const amount = Math.abs(value);
    if (amount >= 10000) return [facultyNumber(value / 10000), '亿元'];
    if (amount >= 1000) return [facultyNumber(value / 1000), '千万元'];
    if (amount >= 100) return [facultyNumber(value / 100), '百万元'];
  }
  return [facultyNumber(value), unit];
}

function facultyCell(value, unit) {
  const [number, suffix] = facultyDisplay(value, unit);
  return [number, unit === '万元' && suffix && node('small','faculty-money-unit',suffix)];
}

function facultyAvatar(person) {
  const fallback = node('span','faculty-avatar',Array.from(person.name)[0] || '师');
  fallback.setAttribute('aria-hidden','true');
  if (!person.portrait) return fallback;
  const photo = node('img','faculty-avatar');
  photo.alt = '';
  photo.onerror = ()=>photo.replaceWith(fallback);
  photo.src = person.portrait;
  return photo;
}

function facultyRadar(people) {
  const blended = people.every(person=>person.radar_scores);
  if (!blended && people.some(person=>!person.percentiles)) return node('small','','六维图暂不可用');
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  function draw(tag, attrs, label) {
    const shape = document.createElementNS(svg.namespaceURI, tag);
    for (const [key,value] of Object.entries(attrs)) shape.setAttribute(key,value);
    if (label) shape.textContent = label;
    svg.append(shape);
  }
  svg.setAttribute('viewBox','0 14 320 232');
  svg.setAttribute('role','img');
  function point(i, r) {
    const angle = i * Math.PI / 3;
    return [160 + Math.sin(angle) * r, 130 - Math.cos(angle) * r];
  }
  const labels = ['成果','本专科','研究生','指导辅助','合同＋立项','到账'];
  const series = people.map((person,index)=>({
    color:index ? '#bb580d' : '#086da8',
    scores:labels.map((_,i)=>(blended ? person.radar_scores : person.percentiles)[facultyMetrics[i][0]])
  }));
  const descriptions = [];
  for (const radius of [84,63,42,21]) {
    draw('polygon',{points:labels.map((_,i)=>point(i,radius)).join(' '),stroke:'#d7e5ee',fill:'none'});
  }
  labels.forEach((label,i)=>{
    const [x2,y2] = point(i,84);
    const [x,y] = point(i,i % 3 === 0 ? 104 : 124);
    draw('line',{x1:160,y1:130,x2,y2,stroke:'#d7e5ee'});
    draw('text',{x,y:y+4,'text-anchor':'middle','font-size':12,fill:'#435c71'},label);
    series.forEach(({scores},index)=>{
      const score = scores[i];
      const text = score == null ? '—' : facultyNumber(score)+(blended ? '分' : '%');
      descriptions.push(people[index].name+label+text);
    });
  });
  svg.setAttribute('aria-label',(blended ? '六维图相对得分，' : '六维百分位排名，')+descriptions.join('，'));
  series.forEach(({color,scores})=>{
    const points = scores.map((score,i)=>point(i,84 * (score ?? 0) / 100));
    draw('polygon',{points:points.join(' '),stroke:color,'stroke-width':2,fill:color,'fill-opacity':0.09});
    points.forEach(([cx,cy],i)=>{
      draw('circle',{cx,cy,r:3,stroke:color,fill:scores[i] == null ? 'white' : color});
    });
  });
  return svg;
}

function facultyProfile(data, clear) {
  const people = data.selected;
  const identities = people.map(person=>{
    return node('div','faculty-person',facultyAvatar(person), node('div','',node('strong','',person.name),
      node('small','',[person.department,...person.majors].join(' · '))));
  });
  const table = node('table','',node('thead','',node('tr','',node('th','','指标'),
    ...people.map(p=>node('th','',p.name)))),
    node('tbody','',...facultyMetrics.map(([key,label,unit])=>node('tr','',
      node('th','',label,unit !== '万元' && node('small','',unit)),
      ...people.map(p=>node('td','',facultyCell(p.values[key],unit)))))));
  return node('section','faculty-panel faculty-profile',
    node('div','faculty-between',node('h3','',people.length === 2 ? '教师对比' : '教师画像'),button('清除选择',clear)),
    node('div','faculty-identities', ...identities),
    node('div','faculty-radar-title','六维表现'),facultyRadar(people),table,
    people.length === 1 && node('small','','可在下方搜索并选择第二位教师进行对比。'));
}

function openFaculty() {
  if (!showFacultyEntry()) return;
  const title = '教师教学科研全景';
  const serial = openContentPanel(title, {refreshOnClose:false});
  const target = $('contentBody');
  const query = {period:'all',department:'',major:'',search:'',metric:'achievement',page:1,selected:[]};
  const filters = node('div','faculty-filters');
  const summary = node('section','faculty-summary');
  const profile = node('div',''), rows = node('div','faculty-rows'), status = node('div','');
  const search = node('input');
  search.type = 'search';
  search.placeholder = '搜索教师姓名';
  search.setAttribute('aria-label',search.placeholder);
  search.autocomplete = 'off';
  let pending, delay, overview;
  const active = () => current('content',serial) && showFacultyEntry();
  $('contentOverlay').classList.add('faculty-open');
  contentBackHandler = () => {
    if (!active() || !query.selected.length || !overview) return false;
    // Ignore late detail or search responses after returning to the original ranking.
    clearTimeout(delay);
    pending?.abort();
    const {params, data, scrollTop, index} = overview;
    Object.assign(query, params);
    search.value = query.search;
    sort.setChoice(query.metric);
    status.replaceChildren();
    render(data);
    rows.querySelectorAll('.faculty-row')[index]?.focus({preventScroll:true});
    target.scrollTop = scrollTop;
    return true;
  };
  contentRefreshCleanup = () => {
    clearTimeout(delay);
    pending?.abort();
    $('contentOverlay').classList.remove('faculty-open');
    target.replaceChildren();
  };
  function picker(field,label,options) {
    const select = choiceButton(label, options, query[field]);
    select.onchange = () => {
      query[field] = select.value;
      if (field !== 'metric') {
        query.selected = [];
        profile.replaceChildren();
        summary.replaceChildren();
      }
      load(1);
    };
    return select;
  }
  const sort = picker('metric','排序指标',facultyMetrics.map(([key,label,unit])=>
    [key,unit === '万元' ? label : label+'（'+unit+'）']));
  const listPanel = node('section','faculty-panel',node('div','faculty-between',node('h3','','教师排名'),sort),search,rows);
  target.replaceChildren(node('div','faculty-dashboard',filters,summary,status,profile,listPanel));
  search.oninput = () => {
    clearTimeout(delay);
    pending?.abort();
    query.search = search.value.trim().slice(0,60);
    delay = setTimeout(()=>load(1),280);
  };
  function choose(selected, index) {
    if (!query.selected.length && selected.length && overview) {
      overview.scrollTop = target.scrollTop;
      overview.index = index;
    }
    query.selected = selected;
    load(query.page,selected.length ? profile : listPanel);
  }
  function render(data) {
    const options = (label,values)=>[['',label],...values.map(value=>[value,value])];
    filters.replaceChildren(picker('department','主属院部',options('全部院部',data.departments)),
      picker('major','专业',options('全部专业',data.majors)),
      picker('period','统计期间',[['all','全部日期'],['2021-2025','2021—2025'],['2026','2026 年']]));
    summary.replaceChildren(node('div','faculty-between',node('strong','',query.department||query.major||'全校概览'),
      node('span','',facultyNumber(data.count)+' 人')),
      node('div','faculty-grid',...facultyMetrics.slice(0,6).map(([key,label,unit])=>{
        const [number, suffix] = facultyDisplay(data.totals[key],unit);
        return node('div','',node('small','',label),node('b','',number),suffix && node('span','',suffix));
      })));
    query.selected = data.selected.map(p=>p.id);
    if (!query.selected.length) overview = {params:{...query}, data};
    $('contentTitle').textContent = query.selected.length === 2 ? '教师对比' : query.selected.length ? '教师画像' : title;
    profile.replaceChildren();
    if (data.selected.length) profile.append(facultyProfile(data,()=>choose([])));
    if (!data.departments.length) summary.replaceChildren(notice('教师统计数据尚未导入。'));
    const selected = query.selected;
    const metricUnit = facultyMetrics.find(([key])=>key === query.metric)[2];
    const items = data.items.map((person,index)=>{
      const chosen = selected.includes(person.id);
      const action = () => choose(chosen ? selected.filter(id=>id!==person.id) : [...selected.slice(0,1),person.id], index);
      const row = button('',action,'faculty-row');
      row.setAttribute('aria-pressed',String(chosen));
      row.append(node('span','',person.rank ?? '—'),facultyAvatar(person),node('div','',node('strong','',person.name),
        node('small','',person.department)),node('b','',facultyCell(person.values[query.metric],metricUnit)),
        node('span','',chosen ? '移除' : !selected.length ? '查看' : selected.length===1 ? '对比' : '替换'));
      return row;
    });
    const previous = button('上一页',()=>load(query.page-1,listPanel));
    const next = button('下一页',()=>load(query.page+1,listPanel));
    const pages = Math.max(1,Math.ceil(data.matches/20));
    previous.disabled = query.page <= 1;
    next.disabled = query.page >= pages;
    rows.replaceChildren(...items);
    if (!items.length) rows.append(notice('未找到符合条件的教师'));
    if (pages > 1) rows.append(node('div','faculty-between',previous,node('small','',query.page+' / '+pages),next));
  }
  async function load(page,focus) {
    if (!active()) return;
    clearTimeout(delay);
    query.page = page;
    pending?.abort();
    pending = new AbortController();
    const {signal} = pending;
    rows.replaceChildren(notice('正在加载教师数据…'));
    status.replaceChildren();
    try {
      const {data} = await mobileApi.request('/faculty/overview',{signal,params:{portraits:true},body:{...query}});
      if (!active() || signal.aborted) return;
      render(data);
      if (focus) focus.scrollIntoView({block:'start'});
    } catch (error) {
      if (!active() || signal.aborted) return;
      if (error.httpStatus === 403 || error.httpStatus === 404) {
        overview = null;
        const reason = error.httpStatus === 403
          ? '当前显示昵称不在查看名单中，请在“我的”中检查已保存的昵称。'
          : '教师数据服务尚未上线，请稍后再试。';
        target.replaceChildren(notice(reason,'',openFaculty));
        return;
      }
      summary.replaceChildren();
      profile.replaceChildren();
      rows.replaceChildren();
      status.replaceChildren(notice(message(error),'',()=>load(page)));
    }
  }
  load(1);
}
