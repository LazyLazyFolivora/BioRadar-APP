import d3 from './d3.mjs';
import { loadDashboard } from './dashboard-api.mjs';

let animationLibrary;
function loadGsap(){
  return animationLibrary ??= new Promise(resolve=>{
    const script=document.createElement("script");
    script.src=new URL("./gsap.min.js",import.meta.url);
    script.onload=()=>resolve(globalThis.gsap);
    script.onerror=()=>resolve(null);
    document.head.append(script);
  });
}

async function readAsset(filename, signal, format) {
  const response = await fetch(new URL(filename, import.meta.url), { signal });
  if (!response.ok) throw new Error('加载态势总览资源失败，请重试。');
  return response[format]();
}

const graticule=d3.geoGraticule10();

function resolveLand(data) {
  if(!data||data.type!=="Topology")return data;
  const {scale,translate}=data.transform;
  const lines=data.arcs.map(arc=>{
    let x=0,y=0;
    return arc.map(([dx,dy])=>[(x+=dx)*scale[0]+translate[0],(y+=dy)*scale[1]+translate[1]]);
  });
  const ring=ids=>ids.flatMap((id,i)=>{
    const line=id<0?[...lines[~id]].reverse():lines[id];
    return i?line.slice(1):line;
  });
  const object=data.objects.land;
  const polygons=object.type==="GeometryCollection"?object.geometries:[object];
  return {type:"FeatureCollection",features:polygons.map(value=>({type:"Feature",properties:{},geometry:{
    type:value.type,coordinates:value.type==="Polygon"?value.arcs.map(ring):value.arcs.map(r=>r.map(ring))
  }}))};
}

function paintGlobeBase(ctx,x,y,r,closeView=0){
  const haloWidth=Math.max(13,Math.min(25+closeView*18,r*.11));
  const halo=ctx.createRadialGradient(x,y,r-haloWidth*.32,x,y,r+haloWidth);
  halo.addColorStop(0,"#b9d9ff00");
  halo.addColorStop(.24,"#b9d9ff48");
  halo.addColorStop(.54,"#92c1fa20");
  halo.addColorStop(1,"#92c1fa00");
  ctx.beginPath();ctx.arc(x,y,r+haloWidth,0,Math.PI*2);ctx.fillStyle=halo;ctx.fill();
  ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);
  const water=ctx.createRadialGradient(x-r*.38,y-r*.42,3,x,y,r);
  water.addColorStop(0,"#6789be");water.addColorStop(.7,"#355782");water.addColorStop(1,"#152b48");
  ctx.fillStyle=water;ctx.fill();ctx.clip();
}

function paintGeography(ctx,path,land,globe){
  ctx.beginPath();path(graticule);ctx.strokeStyle="#b8d3ff20";ctx.lineWidth=.6;ctx.stroke();
  if(land){ctx.beginPath();path(land);ctx.fillStyle=globe?"#8da9d655":"#405a80";ctx.fill();ctx.strokeStyle="#abc4e060";ctx.lineWidth=.7;ctx.stroke();}
}

const themeOrange = "#eb4425";

const coords = {
  北京:[116.4,39.9],天津:[117.2,39.2],河北:[114.5,38],山西:[112.6,37.9],内蒙古:[111.7,40.8],
  辽宁:[123.4,41.8],吉林:[125.3,43.8],黑龙江:[126.6,45.8],上海:[121.5,31.2],江苏:[118.8,32.1],
  浙江:[120.2,29.0],安徽:[117.2,31.8],福建:[119.3,26.1],江西:[115.9,28.7],山东:[117,36.7],
  河南:[113.6,34.7],湖北:[114.3,30.6],湖南:[112.9,28.2],广东:[113.3,23.1],广西:[108.3,22.8],
  海南:[110.4,19.2],重庆:[106.5,29.6],四川:[104.1,30.7],贵州:[106.6,26.6],云南:[102.7,25],
  西藏:[91.1,29.7],陕西:[108.9,34.3],甘肃:[103.8,36.1],青海:[101.8,36.6],宁夏:[106.2,38.5],
  新疆:[87.6,43.8],台湾:[120.9,24.0],香港:[114.2,22.3],澳门:[113.55,22.2],
  美国:[-99,37],英国:[-2,54],日本:[138.5,36.5],丹麦:[10,56],德国:[10.5,51],法国:[2.3,46.8],
  瑞士:[8.2,46.8],荷兰:[5.5,52],比利时:[4.7,50.5]
};

// Project a square prism whose axis is the surface normal of the globe.
function paintGlobeColumn(ctx, base, normal, height, width, active) {
  const [nx, ny, nz] = normal;
  const length = Math.hypot(nx, nz);
  const u = [nz / length, 0, -nx / length];
  const v = [ny * u[2], nz * u[0] - nx * u[2], -ny * u[0]];
  const corners = [[-1,-1],[1,-1],[1,1],[-1,1]].map(([a,b]) => [
    base[0] + (a*u[0]+b*v[0])*width/2,
    base[1] + (a*u[1]+b*v[1])*width/2
  ]);
  const cap = corners.map(([x,y]) => [x+nx*height,y+ny*height]);
  function face(vertices, color) {
    ctx.beginPath();
    ctx.moveTo(...vertices[0]);
    for (const vertex of vertices.slice(1)) ctx.lineTo(...vertex);
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
  }
  const shade=active?"#ad331d":"#b0b0b0";
  const light=active?themeOrange:"#e6e6e6";
  const sides = [[0,1,-v[2],shade],[1,2,u[2],light],[2,3,v[2],shade],[3,0,-u[2],light]];
  for (const [a,b,depth,color] of sides) {
    if (depth>0) face([corners[a],corners[b],cap[b],cap[a]],color);
  }
  face(cap,active?"#ff947f":"#fff");
  return [base[0]+nx*height,base[1]+ny*height];
}

function fullApprovalYears(board) {
  return board.years.map(([year]) => year).filter(year => typeof year === "number").slice(-5);
}

function approvalCounts(records, includesPeriod) {
  const counts = new Map();
  for (const record of records) {
    if (includesPeriod(record)) counts.set(record.area, (counts.get(record.area) ?? 0) + 1);
  }
  return counts;
}

function previewColumns(board) {
  const years = fullApprovalYears(board);
  const counts = approvalCounts(board.records, record => years.includes(record.y));
  const rows = board.geo.map(([name]) => ({ location: coords[name], count: counts.get(name) ?? 0 }))
    .filter(({ location, count }) => location && count > 0);
  const max = Math.max(1, ...rows.map(({ count }) => count));
  return rows.map(({ location, count }) => ({ location, ratio: count / max }));
}

export async function mountGlobePreview(canvas, signal, { gateway } = {}){
  const {world, one}=await readAsset('./data.json',signal,'json');
  signal.throwIfAborted();
  const land=resolveLand(world), ctx=canvas.getContext("2d");
  if(!ctx)return;
  const motion=matchMedia("(prefers-reduced-motion: reduce)");
  const projection=d3.geoOrthographic().precision(.7);
  const path=d3.geoPath(projection,ctx);
  let columns=previewColumns(one);
  let frame=0, last=0, longitude=110, visible=false;
  function tick(now){
    frame=0;
    if(signal.aborted||!visible)return;
    if(motion.matches||!last||now-last>=32){
      if(!motion.matches&&last)longitude=(longitude+Math.min(65,now-last)*.0026)%360;
      last=now;
      const {width,height}=canvas.getBoundingClientRect();
      const ratio=Math.min(devicePixelRatio||1,2);
      if(width>2&&height>2){
        const pixelsWide=Math.round(width*ratio),pixelsHigh=Math.round(height*ratio);
        if(canvas.width!==pixelsWide||canvas.height!==pixelsHigh){
          canvas.width=pixelsWide;canvas.height=pixelsHigh;
        }
        ctx.setTransform(ratio,0,0,ratio,0,0);
        ctx.clearRect(0,0,width,height);
        const x=width*.51,y=height*.5,r=Math.min(width,height)*.42;
        const center=[longitude,21];
        projection.translate([x,y]).scale(r).rotate([-center[0],-center[1],0]);
        ctx.save();
        paintGlobeBase(ctx,x,y,r);
        paintGeography(ctx,path,land,true);
        ctx.restore();
        const visibleColumns = columns.map(({ location, ratio }) => ({
          point: projection(location), depth: Math.cos(d3.geoDistance(location,center)), ratio
        })).filter(({ depth }) => depth >= .035).sort((a,b) => a.depth-b.depth || a.point[1]-b.point[1]);
        for (const { point, depth, ratio } of visibleColumns) {
          const normal=[(point[0]-x)/r,(point[1]-y)/r,depth];
          const height=Math.max(2,r*.36*ratio*Math.sqrt(depth));
          paintGlobeColumn(ctx,point,normal,height,Math.max(1.6,r*.027),false);
        }
      }
    }
    if(!motion.matches)refresh();
  }
  function refresh(){if(visible&&!frame)frame=requestAnimationFrame(tick);}
  const resize=new ResizeObserver(refresh);
  const intersection=new IntersectionObserver(([entry])=>{
    visible=entry.isIntersecting;
    last=0;
    refresh();
  });
  resize.observe(canvas);
  intersection.observe(canvas);
  motion.addEventListener("change",refresh);
  if (gateway) {
    loadDashboard(gateway,signal).then(remote => {
      if (!remote || signal.aborted) return;
      columns=previewColumns(remote.one);
      last=0;
      refresh();
    }).catch(() => {
      // Keep the bundled dashboard preview if the live publication is unavailable.
    });
  }
  signal.addEventListener("abort",()=>{
    resize.disconnect();intersection.disconnect();
    motion.removeEventListener("change",refresh);
    if(frame)cancelAnimationFrame(frame);
  },{once:true});
}

export async function createSituation(signal, { gateway, refresh, initialView = 0, onViewChange } = {}) {
  const [snapshot, css, remote, gsap] = await Promise.all([
    readAsset('./data.json', signal, 'json'),
    readAsset('./view.css?v=20261214-review-fixes', signal, 'text'),
    gateway ? loadDashboard(gateway, signal) : null,
    loadGsap()
  ]);
  signal.throwIfAborted();
  const db = remote ? { world: snapshot.world, provinces: snapshot.provinces, ...remote } : snapshot;

  const host = document.createElement('div');
  const root = host.attachShadow({ mode: 'open' });
  root.innerHTML = `
    <section class="situation" aria-labelledby="situation-title">
      <header class="page-head">
        <h1 id="situation-title">态势总览</h1>
        <div id="views"></div>
      </header>
      <div class="source-status" id="source-status"></div>
      <div id="content"></div>
      <footer class="coverage" id="coverage"></footer>
      <dialog class="dialog" id="dialog" aria-labelledby="dialog-title">
        <div class="panel-head">
          <h2 id="dialog-title"></h2>
          <form method="dialog"><button class="subtle">关闭</button></form>
        </div>
        <div id="dialog-content"></div>
      </dialog>
    </section>
    <div id="chart-tip" class="chart-tip" role="tooltip" hidden></div>
  `;
  const style = document.createElement('style');
  style.textContent = css;
  root.prepend(style);

  const { one, two, fda, graph, publication } = db;
  const main = root.querySelector("#content");
  const viewNav = root.querySelector("#views");
  const footer = root.querySelector("#coverage");
  const dialog = root.querySelector("#dialog");
  const tooltip = root.querySelector("#chart-tip");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const initialMap = () => matchMedia("(max-width: 680px)").matches ? "flat" : "globe";
  const palette = ["#527bb2","#87a9d4","#31527f","#c0d1e7","#a5bbdb","#496691","#6a8fbd","#203f68","#d5e1f1","#8295b4","#aac3d8","#5f7693","#bccbe2","#3d6498","#9caec7","#708fbc","#dde8f5"];
  const names = ["1 类新药","2 类药品","FDA CDER","复方药物"];
  const years = [2021,2022,2023,2024,2025];
  const onePeriods = one.years.map(row => row[0]);
  const oneFullYears = fullApprovalYears(one);
  const twoYears = two.years ?? years;
  const fdaYears = publication ? fda[0].slice(1,-1).map(row=>row[0]) : years;
  const periodLabel = periods => periods.length>1 ? periods[0]+"–"+periods.at(-1) : String(periods[0]??"");
  const classOne = ["化学药","生物药","中药"];
  const num = new Intl.NumberFormat("zh-CN",{maximumFractionDigits:1});
  const format = (x, suffix="") => x == null ? "—" : num.format(x) + suffix;
  const sum = list => list.reduce((a,b) => a + (Number(b) || 0),0);
  const inOnePeriod = (record, period) =>
    period === "all" ? oneFullYears.includes(record.y) : record.y === period;
  const geographicForeign = new Set(one.foreign ?? one.geo.slice(-9).map(r => r[0]));
  const svgNS = "http://www.w3.org/2000/svg";
  let selectedView = 0;
  let cleanupScene = () => {};
  let cleanupReveal = () => {};

  function el(tag, cls="", ...children) {
    const elem = document.createElement(tag);
    if(cls) elem.className = cls;
    for(const child of children) if(child != null) elem.append(child instanceof Node ? child : String(child));
    return elem;
  }
  function control(label, handler, cls="") {
    const button = el("button",cls,label);
    button.type = "button";
    button.addEventListener("click",handler);
    return button;
  }
  const sourceStatus=root.querySelector("#source-status");
  sourceStatus.append(el("span","quiet",publication ? "后台发布快照 · "+publication.date :
    gateway ? "本地底表快照 · 当前网关未提供态势接口" : "本地底表快照"));
  if(publication&&refresh) sourceStatus.append(control("刷新数据",refresh,"subtle"));
  function pills(options, current, onSelect, extra="", label="选择") {
    const group=el("div","pill "+extra);
    group.setAttribute("role","group");
    group.setAttribute("aria-label",label);
    const buttons=options.map(([value,title]) => {
      const button=control(title,() => onSelect(value));
      group.append(button);
      return [value,button];
    });
    group.select = value => buttons.forEach(([key,button]) => button.setAttribute("aria-pressed",String(key===value)));
    group.select(current);
    return group;
  }
  function metric(title,value,detail) {
    return el("div","metric",el("span","",title),el("strong","",value),detail?el("small","",detail):null);
  }
  function panel(title,note,wide=false) {
    const head=el("div","panel-head",el("div","",el("h2","",title),note?el("p","quiet",note):null));
    return el("section","panel"+(wide?" wide":""),head);
  }
  function svg(tag, attrs={}, title) {
    const item=document.createElementNS(svgNS,tag);
    for(const [key,value] of Object.entries(attrs)) item.setAttribute(key,value);
    if(title) item.append(svg("title",{textContent:title}));
    if(attrs.textContent!=null){item.removeAttribute("textContent");item.textContent=attrs.textContent;}
    return item;
  }
  function graphSvg(label,viewBox="0 0 600 234") {
    return svg("svg",{viewBox,class:"plot",role:"img","aria-label":label});
  }
  function legend(names,colors=palette) {
    return el("ul","keys",...names.map((value,i)=>{
      const swatch=el("i");
      swatch.style.background=colors[i%colors.length];
      return el("li","",swatch,value);
    }));
  }
  function tipAction(mark,name,handler) {
    if (!handler) return;
    mark.setAttribute("tabindex", "0");
    mark.setAttribute("role","button");
    mark.setAttribute("aria-label",name);
    mark.style.cursor="pointer";
    mark.addEventListener("click",handler);
    mark.addEventListener("keydown",event=>{
      if(event.key==="Enter"||event.key===" "){event.preventDefault();handler();}
    });
  }
  function hideTip(){tooltip.hidden=true;}
  function showTip(text,x,y){
    tooltip.textContent=text;tooltip.hidden=false;
    tooltip.style.left=Math.max(8,Math.min(x+12,innerWidth-tooltip.offsetWidth-8))+"px";
    tooltip.style.top=Math.max(8,Math.min(y+12,innerHeight-tooltip.offsetHeight-8))+"px";
  }
  function markTip(mark,label){
    mark.classList.add("data-tip");
    mark.setAttribute("aria-label",label);
    const show=event=>showTip(label,event.clientX,event.clientY);
    mark.addEventListener("pointerenter",show);
    mark.addEventListener("pointermove",show);
    mark.addEventListener("pointerleave",hideTip);
    mark.addEventListener("focus",()=>{
      const bounds=mark.getBoundingClientRect();showTip(label,bounds.right,bounds.top);
    });
    mark.addEventListener("blur",hideTip);
    if(mark.matches("rect,path,circle,.bar-row")){
      mark.addEventListener("click",()=>{
        const chart=mark.closest(".plot,.barlist");
        if(!chart)return;
        chart.querySelector(".chart-mark-selected")?.classList.remove("chart-mark-selected");
        mark.classList.add("chart-mark-selected");
      });
    }
    return mark;
  }
  function displayTable(title, heads, values, note="") {
    root.querySelector("#dialog-title").textContent=title;
    const table=el("table","",
      el("thead","",el("tr","",...heads.map(h=>el("th","",h)))),
      el("tbody","",...values.map(row=>el("tr","",...row.map(v=>el("td","",v??"—"))))));
    root.querySelector("#dialog-content").replaceChildren(note?el("p","quiet",note):el("span"),el("div","table-wrap",table));
    if(!dialog.open) dialog.showModal();
  }
  dialog.addEventListener("click",event=>{
    if(event.target===dialog){
      const b=dialog.getBoundingClientRect();
      if(event.clientX<b.left||event.clientX>b.right||event.clientY<b.top||event.clientY>b.bottom) dialog.close();
    }
  });

  // Draw the Excel chart families using the original series and value columns.
  function columns(card,categories,series,matrix,options={}) {
    const { stacked=false, percent=false, suffix=percent?"%":"", line=null, lineMax=null, lineSuffix="",
      avg=null, cap=null, highlight=null, onYear=null, colors=palette, counts=null, denominator=null,
      clusters=null }=options;
    const wide=card.classList.contains("wide");
    const w=wide?930:600,h=234,left=44,right=lineMax?48:18,top=19,bottom=194;
    const area=w-left-right,slot=area/(clusters?clusters.length:categories.length);
    const clusterSize=clusters?categories.length/clusters.length:1;
    const centerAt = i => left+slot*(clusters?Math.floor(i/clusterSize)+.18+(i%clusterSize+.5)*.64/clusterSize:i+.5);
    const totals=matrix.map(row=>sum(row));
    const values=matrix.flat().filter(v=>v!=null);
    const largest=stacked?Math.max(...totals):Math.max(...values);
    const lower=Math.min(0, ...(stacked?[]:values));
    const ceiling=cap??(percent?100:Math.max(5,Math.ceil(largest/(largest>30?20:5))*(largest>30?20:5)));
    const minimum=lower<0?Math.floor(lower/25)*25:0;
    const valueY = value => bottom-(value-minimum)/(ceiling-minimum)*(bottom-top);
    const picture=graphSvg(card.querySelector("h2").textContent,`0 0 ${w} ${h}`);
    const ticks=minimum<0?[minimum,minimum/2,0,ceiling/2,ceiling]:[0,ceiling/4,ceiling/2,ceiling*.75,ceiling];
    for(const tick of ticks) {
      const y=valueY(tick);
      picture.append(svg("line",{x1:left,x2:w-right,y1:y,y2:y,stroke:tick===0?"#a8bbd5":"#dfE7f2","stroke-dasharray":tick===0?"0":"3 4"}),svg("text",{x:left-6,y:y+4,"text-anchor":"end",textContent:format(tick,suffix)}));
    }
    if (lineMax) for(const v of [0,lineMax/2,lineMax]) {
      picture.append(svg("text",{x:w-right+7,y:bottom-(v/lineMax)*(bottom-top)+4,textContent:format(v,lineSuffix)}));
    }
    const bw=Math.min(64,slot*(clusters ? .56/clusterSize : .62));
    matrix.forEach((row,i) => {
      const center=centerAt(i);
      const useColor=j=>highlight===null?colors[j%colors.length]:highlight(categories[i])?themeOrange:"#9eb4d2";
      let acc=0;
      row.forEach((value,j)=>{
        if(value==null||value===0) return;
        const amount=percent&&stacked ? value*100/totals[i] : value;
        const from=stacked?acc:0;
        const to=from+amount;
        if(stacked)acc=to;
        const width=stacked?bw:bw/series.length;
        const x=stacked?center-bw/2:center-bw/2+j*width;
        const y=Math.min(valueY(from),valueY(to)),height=Math.abs(valueY(to)-valueY(from));
        const count=counts?.(i,j);
        const n=denominator?.(i);
        const yearLabel=clusters?clusters[Math.floor(i/clusterSize)]+" "+categories[i]:categories[i];
        const label=yearLabel+" · "+series[j]+"  "+format(percent?amount:value,suffix)+(count!=null?" · "+count+(n?"/"+n:"")+" "+(clusters?"个":"条"):"");
        const fill=useColor(j);
        const rect=markTip(svg("rect",{x,y,width:Math.max(1,width-1),height,rx:stacked?0:2,fill}),label);
        tipAction(rect,label,onYear?()=>onYear(categories[i]):null);
        picture.append(rect);
        if(stacked && percent && height>22 && width>27) picture.append(svg("text",{x:center,y:y+height/2+4,"text-anchor":"middle",class:"mark-value",textContent:format(amount,"%")}));
      });
      picture.append(svg("text",{x:center,y:bottom+18,"text-anchor":"middle",textContent:categories[i],style:categories.length>12?"font-size:9px":""}));
      if(percent && denominator) {
        const n=denominator(i);
        picture.append(svg("text",{x:center,y:n===0?bottom-5:top-4,"text-anchor":"middle",style:"font-size:10px",textContent:n===0?"—":"n="+n}));
      }
      if(!percent && stacked && totals[i]) picture.append(svg("text",{x:center,y:valueY(totals[i])-5,"text-anchor":"middle",class:"value",textContent:totals[i]}));
    });
    if(clusters)clusters.forEach((value,i)=>picture.append(svg("text",{x:left+slot*(i+.5),y:bottom+33,
      class:"value","text-anchor":"middle",textContent:value})));
    if(avg!=null) {
      const y=valueY(avg);
      picture.append(svg("line",{x1:left,x2:w-right,y1:y,y2:y,stroke:themeOrange,"stroke-dasharray":"5 4","stroke-width":1.4},
        "五年均值 "+format(avg)),svg("text",{x:w-right-3,y:y-5,"text-anchor":"end",textContent:"均值 "+format(avg)}));
    }
    if(line) {
      const path=[];
      line.values.forEach((value,i)=>{
        if(value==null)return;
        const x=centerAt(i),y=lineMax?bottom-value/lineMax*(bottom-top):valueY(value);
        path.push([x,y,value,i]);
      });
      picture.append(svg("polyline",{points:path.map(([x,y])=>x+","+y).join(" "),stroke:themeOrange,"stroke-width":2.2,fill:"none"}));
      for(const [x,y,value,i] of path) {
        picture.append(svg("circle",{cx:x,cy:y,r:3.5,fill:"#fff",stroke:themeOrange,"stroke-width":2}),
          markTip(svg("circle",{cx:x,cy:y,r:10,fill:"transparent"}),
            categories[i]+" · "+line.name+" "+format(value,lineSuffix)));
      }
    }
    card.append(picture,legend(line?[...series,line.name]:series,line?[...colors.slice(0,series.length),themeOrange]:colors));
    return card;
  }
  function trends(card, allYears, series, table) {
    const w=600,h=225,left=40,right=24,top=18,bottom=184;
    const x=i=>left+i*(w-left-right)/(allYears.length-1), y=p=>bottom-p*(bottom-top)/100;
    const picture=graphSvg("审评效率百分比趋势",`0 0 ${w} ${h}`);
    for (const p of [0,25,50,75,100]) {
      picture.append(svg("line",{x1:left,x2:w-right,y1:y(p),y2:y(p),stroke:"#dce6f2","stroke-dasharray":"3 4"}),
        svg("text",{x:left-5,y:y(p)+4,"text-anchor":"end",textContent:p+"%"}));
    }
    table.forEach((_,i)=>picture.append(svg("text",{x:x(i),y:bottom+18,"text-anchor":"middle",textContent:allYears[i]})));
    const colors=["#31527f","#6789be",themeOrange];
    for(let j=0;j<series.length;j++) {
      picture.append(svg("polyline",{points:table.map((r,i)=>[x(i),y(r[j*2+1])].join(",")).join(" "),stroke:colors[j],"stroke-width":2.3,
        "stroke-dasharray":["0","5 3","2 3"][j],fill:"none"}));
      table.forEach((r,i)=>picture.append(svg("circle",{cx:x(i),cy:y(r[j*2+1]),r:3.8,fill:colors[j]}),
        markTip(svg("circle",{cx:x(i),cy:y(r[j*2+1]),r:9,fill:"transparent"}),
          `${allYears[i]} · ${series[j]} ${r[j*2]} 款 / ${r[j*2+1]}%`)));
    }
    card.append(picture,legend(series,colors));
    return card;
  }
  function bars(card,records,suffix="",onSelect) {
    const max=Math.max(1,...records.map(r=>Number(r[1])));
    const list=el("div","barlist",...records.map(([name,value,annotation],i)=>{
      const fill=el("i","bar-fill");
      fill.style.width=(Number(value)/max*100)+"%";
      if(i===0)fill.style.background=themeOrange;
      const label=onSelect?control(name,()=>onSelect(name)):el("span","",name);
      const current=el("div","bar-row",label,el("div","bar-track",fill),
        el("b","",format(value,suffix)+(annotation?" · "+annotation:"")));
      return markTip(current,name+" · "+format(value,suffix)+(annotation?" · "+annotation:""));
    }));
    card.append(list);
    return card;
  }
  function horizontalStructure(card,headers,rows) {
    const w=900,left=95,right=28,step=37,h=rows.length*step+15;
    const picture=graphSvg("分大类注册分类构成",`0 0 ${w} ${h}`);
    rows.forEach(([name,...values],i)=>{
      const cy=21+i*step;
      picture.append(svg("text",{x:left-8,y:cy+5,"text-anchor":"end",textContent:name}));
      let start=left;
      values.forEach((value,j)=>{
        const width=(w-left-right)*value;
        if(!width)return;
        const fill=palette[j%palette.length];
        picture.append(markTip(svg("rect",{x:start,y:cy-9,width:Math.max(1,width-1),height:20,fill}),
          name+" · "+headers[j]+" "+format(value*100,"%")));
        if(width>55) picture.append(svg("text",{x:start+width/2,y:cy+5,"text-anchor":"middle",class:"mark-value",textContent:format(value*100,"%")}));
        start+=width;
      });
    });
    card.append(picture,legend(headers));
    return card;
  }
  function ring(card,records,{pie=false,colors=palette}={}) {
    const total=sum(records.map(r=>r[1]));
    const picture=graphSvg(card.querySelector("h2").textContent,"0 0 260 205");
    const holder=svg("g",{transform:"translate(130 100)"});
    picture.append(holder);
    const arc=d3.arc().innerRadius(pie?0:57).outerRadius(82).padAngle(.025).cornerRadius(2);
    const sectors=d3.pie().sort(null).value(r=>r[1])(records);
    sectors.forEach((sector,i)=>{
      const [name,count]=sector.data;
      const percent=count*100/total;
      const slice=markTip(svg("path",{d:arc(sector),fill:colors[i]}),
        name+" · "+count+" 个 / "+format(percent,"%"));
      slice.setAttribute("tabindex","0");
      holder.append(slice);
      if(pie&&percent>=12){
        const [x,y]=arc.centroid(sector).map(value=>value*1.25);
        holder.append(svg("text",{x,y:y+4,"text-anchor":"middle",class:"mark-value",textContent:format(percent,"%")}));
      }
    });
    if(!pie) holder.append(svg("text",{x:0,y:11,"text-anchor":"middle",style:"font-size:38px;font-weight:650;fill:#16243a",textContent:total}),
      svg("text",{x:0,y:29,"text-anchor":"middle",textContent:"去重品种"}));
    const values=el("div","ring-values",...records.map(([key,value],i)=>{
      const dot=el("i");dot.style.background=colors[i];
      return el("div","",el("span","",dot,key),el("b","",pie?value+" · "+format(value*100/total,"%"):value));
    }));
    card.append(el("div",pie?"ring-layout pie-layout":"ring-layout",picture,values));
    return card;
  }

  const provinceName = value => String(value).replace(/(?:壮族自治区|维吾尔自治区|回族自治区|自治区|特别行政区|省|市)$/,"");
  const land=resolveLand(db.world);
  const provinces=db.provinces;

  function openOneRegion(name,year){
    const data=one.records.filter(r=>r.area===name&&inOnePeriod(r,year));
    displayTable(name+" · 1 类新药",["获批年份","药品名称","上市许可持有人","药品类型"],
      data.map(r=>[r.y,r.name,r.who,r.kind]),data.length?`共 ${data.length} 条记录，来源为「药品信息表格」。`:"该地区在当前统计范围内没有记录。");
  }
  function openTwoLookup(name,key) {
    const ids=two.lookup[key][name]??[];
    displayTable(name+" · 对应药品",["编号","药品名称","类别","获批年","受理号"],
      ids.map(id=>{const r=two.index[id];return r?[id,r.name,r.kind,r.years.join("、"),r.acceptance.join("、")]:[id];}),
      "按作图底表的药品编号回查逐号索引。");
  }

  function createScene(classTwo, onCleanup) {
    let scope="domestic", geography=initialMap(), period="all", region=null;
    let projection, frame=0, flash=0, drag=null, points=[], zoom=1, pan=[0,0], rendered=false, timeline;
    let displayedRows=[];
    // The close view looks across the surface with the far horizon still in frame.
    const focusAngle=54*Math.PI/180;
    const focusZoom=2.65;
    let view=classTwo?[108,33,0]:[111,30,0], destination=view.slice();
    let focused=false, focusProgress=0, destinationZoom=null, destinationPan=null;
    let visible=true, previousPaint=0;
    const rotateFor = ([longitude,latitude,roll]) => [-longitude,-latitude,roll];
    const angleDelta = (from,to) => ((to-from+540)%360)-180;
    const defaultView = () => scope==="foreign"?[6,37,0]:[110,30,0];
    const unitGlobe=d3.geoOrthographic().translate([0,0]).scale(1);
    const canvas=el("canvas","sphere");
    canvas.setAttribute("role","img");
    canvas.setAttribute("aria-label","获批药品地区分布。可用右侧地区列表定位。");
    const ctx=canvas.getContext("2d");
    const sceneTitle=el("h2","",classTwo?"省级地区分布":"累计省份与国家分布");
    const hint=el("p","scene-hint");
    const top=el("div","scene-head",el("div","",sceneTitle,hint));
    const detailName=el("h3");
    const detailValue=el("strong");
    const detailLabel=el("p","quiet");
    const ranking=el("div","region-list");
    const display=control("查看对应药品",()=>{
      if(region) classTwo ? openTwoLookup(region,"province"):openOneRegion(region,period);
    },"small-action");
    const inspector=el("aside","scene-inspect",el("div","region-top",el("div","",detailName,detailLabel),detailValue),ranking,display);
    const time=el("div","times");
    const regionControls = !classTwo ? pills([["domestic","国内省份"],["foreign","海外 TOP9"]],scope,value=>{
      if(scope===value)return;
      scope=value; region=null; geography=initialMap(); zoom=1; pan=[0,0];
      focused=false; focusProgress=0; destinationZoom=destinationPan=null; destination=defaultView();
      update(); restart();
    },"dark","地域范围") : null;
    const mapControls=pills([["globe","3D 地球"],["flat","平面地图"]],geography,value=>{
      geography=value; zoom=1; pan=[0,0];
      focused=false; focusProgress=0; destinationZoom=destinationPan=null;
      if(geography==="globe"&&coords[region]) focusRegion(coords[region]);
      update(); restart();
    },"dark","地图呈现");
    if(regionControls) top.append(regionControls);
    top.append(mapControls);
    const stage=el("div","scene-stage");
    const main=el("div","scene-main",top,stage,time);
    const scene=el("div","scene",canvas,main,inspector);

    function currentRows(){
      const counts = classTwo ? null : approvalCounts(one.records, record => inOnePeriod(record,period));
      const allowed = classTwo ? two.tables[1].slice(1) :
        one.geo.filter(([name])=>geographicForeign.has(name)===(scope==="foreign")).map(([name])=>[name,counts.get(name) ?? 0]);
      return allowed.slice().sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],"zh-CN"));
    }
    function uprightView([lon,lat],up){
      const [x,y]=unitGlobe.rotate([-lon,-lat,0])(up);
      return [lon,lat,Math.atan2(x,-y)*180/Math.PI];
    }
    function focusRegion(location){
      const currentCamera=view.slice(0,2);
      const distance=d3.geoDistance(location,currentCamera);
      // Keep the camera on the current approach, rolling it until the selected
      // surface normal points up in the viewport without tilting the column.
      const guide=distance>.14&&distance<3 ? currentCamera
        : unitGlobe.rotate(rotateFor(view)).invert([0,.5]);
      const center=d3.geoInterpolate(location,guide)(focusAngle/d3.geoDistance(location,guide));
      destination=uprightView(center,location);
      destinationZoom=Math.max(zoom,focusZoom);
      pan=[0,0];
      focused=true;
    }
    function resetRegion(){
      region=null; zoom=1; pan=[0,0]; focused=false;
      destinationZoom=destinationPan=null; destination=defaultView();
      update(); restart();
    }
    function select(name){
      if(region===name){resetRegion();return;}
      region=name;
      if(coords[name]){
        if(geography==="globe")focusRegion(coords[name]);
        else if(projection){
          const [x,y]=projection(coords[name]), [cx,cy]=projection.translate();
          destinationZoom=Math.max(zoom,1.65);
          destinationPan=[(cx-x)*destinationZoom/zoom,(cy-y)*destinationZoom/zoom];
        }
      }
      flash=performance.now();
      update();restart();
    }
    function chooseYear(value) {
      period=value;
      timeline?.select(period);update();restart();
    }
    function setTimeline(){
      const options=classTwo?[]:[["all","五年累计"],...onePeriods.map(y=>[y,String(y)])];
      if(!classTwo)timeline=pills(options,period,chooseYear,"dark","数据年份");
      time.replaceChildren(
        timeline??el("p","quiet",periodLabel(twoYears)+" 累计 · 同省同品种只计一次"),
        control("复位视角",()=>{
          resetRegion();
        },"reset"));
    }
    function update(){
      mapControls.select(geography);
      regionControls?.select(scope);
      const data=displayedRows=currentRows();
      const max=Math.max(1,...data.map(r=>r[1]));
      const row=data.find(r=>r[0]===region);
      const chartPeriod=period==="all"?periodLabel(classTwo?twoYears:oneFullYears)+" 累计":typeof period==="number"?period+" 年":period;
      hint.textContent=geography==="globe"
        ? focused?"拖拽旋转近景 · 滚轮缩放":"拖拽旋转 · 滚轮拉近显示数据柱"
        : "拖拽平移 · 滚轮缩放 · 点击定位";
      detailName.textContent=region||(scope==="foreign"?"海外国家 TOP9":"地区排名");
      detailLabel.textContent=chartPeriod+(scope==="foreign"?" · 九国名单沿用原图":" · 按底表归属地区");
      detailValue.textContent=row?format(row[1]):"";
      display.disabled=!region;
      const before=ranking.scrollTop;
      const focusedButton=ranking.contains(root.activeElement)?root.activeElement.dataset.region:null;
      ranking.replaceChildren(...data.map(([name,count])=>{
        const fill=el("i");
        fill.style.width=(count/max*100)+"%";
        const button=control("",()=>select(name));
        button.dataset.region=name;
        button.setAttribute("aria-pressed",String(region===name));
        button.append(el("span","",name),el("span","rail",fill),el("b","",count));
        return button;
      }));
      ranking.scrollTop=before;
      if(focusedButton) Array.from(ranking.children).find(button=>button.dataset.region===focusedButton)?.focus({preventScroll:true});
    }
    function measure(){
      const {width,height}=canvas.getBoundingClientRect(), ratio=Math.min(devicePixelRatio||1,2);
      if(width<2||height<2||!ctx)return null;
      const w=Math.round(width*ratio),h=Math.round(height*ratio);
      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
      ctx.setTransform(ratio,0,0,ratio,0,0);
      return [width,height];
    }
    function areaShapes(path){
      if(!provinces||scope!=="domestic")return;
      const data=new Map(displayedRows);
      const max=Math.max(1,...data.values());
      for(const feature of provinces.features){
        const name=provinceName(feature.properties.name);
        ctx.beginPath();path(feature);
        ctx.fillStyle=`rgba(103,137,190,${.08+(data.get(name)||0)/max*.38})`;
        ctx.strokeStyle="#afc9ed4d";ctx.lineWidth=.7;
        ctx.fill();ctx.stroke();
      }
    }
    function paint(now){
      const size=measure();
      if(!size)return;
      const [w,h]=size;
      const globe=geography==="globe";
      ctx.fillStyle=globe?"#172338":"#30486b";
      ctx.fillRect(0,0,w,h);
      const stageWidth=stage.clientWidth, stageHeight=stage.clientHeight, stageTop=stage.offsetTop;
      const closeView=globe?focusProgress:0;
      const orbitRadius=Math.min(stageWidth*.36,stageHeight*.43)*zoom;
      const horizonRadius=Math.max(stageHeight*2.35,stageWidth*.85)*zoom/focusZoom;
      const r=orbitRadius+(horizonRadius-orbitRadius)*closeView;
      const drift=!motion.matches&&!drag&&focused?Math.sin(now/1450)*5*closeView:0;
      const x=stageWidth*.5+pan[0]+drift;
      const y=stageTop+stageHeight*.51+pan[1]+closeView*(r*Math.sin(focusAngle)+stageHeight*.13);
      const rise=globe?Math.max(0,Math.min(1,(zoom-1.08)/.85)):1;
      const columnReveal=rise*rise*(3-2*rise);
      if(globe) {
        projection=d3.geoOrthographic().translate([x,y]).scale(r).rotate(rotateFor(view)).precision(.5);
      } else {
        const mainland=scope==="domestic";
        projection=d3.geoMercator().center(mainland?[104,35]:[18,43]).translate([x,y])
          .scale((mainland?Math.min(stageWidth*1.07,stageHeight*1.03):Math.min(stageWidth*.24,stageHeight*.93))*zoom);
      }
      const path=d3.geoPath(projection,ctx);
      ctx.save();
      if(globe)paintGlobeBase(ctx,x,y,r,closeView);
      paintGeography(ctx,path,land,globe);
      areaShapes(path);
      ctx.restore();
      points=[];
      const data=displayedRows, max=Math.max(1,...data.map(row=>row[1]));
      const mapped=data.map(([name,count],i)=>{
        const xy=coords[name];
        if(!xy||count===0&&name!==region)return null;
        const depth=globe?Math.cos(d3.geoDistance(xy,view)):1;
        if(depth<.035)return null;
        const [px,py]=projection(xy);
        if(px<10||px>stageWidth-10||py<stageTop+10||py>stageTop+stageHeight-10)return null;
        const t=flash&&!motion.matches&&(globe||name===region)
          ? Math.max(0,Math.min(1,(now-flash-(name===region?0:i%5*22))/650)) : 1;
        const growth=t*t*(3-2*t);
        const height=count/max*58*Math.sqrt(depth)*zoom**.72*columnReveal*(1+closeView*.34)*growth;
        return {name,count,index:i,depth,x:px,y:py,height};
      }).filter(Boolean).sort((a,b)=>a.depth-b.depth||a.y-b.y);
      for(const item of mapped) {
        const active=item.name===region;
        const {x:px,y:py,height}=item;
        let tip=[px,py];
        const dot=active?4.5:2.7;
        const normal=globe?[(px-x)/r,(py-y)/r,item.depth]:[0,-.92,.39];
        if(active){
          const scale=Math.min(28,17+zoom*3);
          const endX=px+normal[0]*height,endY=py+normal[1]*height;
          ctx.save();
          ctx.translate((px+endX)/2,(py+endY)/2);
          ctx.rotate(Math.atan2(endY-py,endX-px));
          ctx.scale(1+Math.hypot(endX-px,endY-py)/(2*scale),1);
          const glow=ctx.createRadialGradient(0,0,0,0,0,scale);
          glow.addColorStop(0,themeOrange+"55");
          glow.addColorStop(.54,themeOrange+"20");
          glow.addColorStop(1,themeOrange+"00");
          ctx.fillStyle=glow;
          ctx.fillRect(-scale,-scale,scale*2,scale*2);
          ctx.restore();
        }
        if(height>=2){
          const width=(active?6:4)*zoom**.58*columnReveal*(1+closeView*.42);
          tip=paintGlobeColumn(ctx,[px,py],normal,height,width,active);
        } else {
          ctx.beginPath();ctx.arc(px,py,dot,0,2*Math.PI);ctx.fillStyle=active?themeOrange:"#fff";ctx.fill();
        }
        if(active || item.index<3 && stageWidth>470){
          const label=active?item.name+" "+item.count:item.name;
          ctx.font="600 11px 'Microsoft YaHei', sans-serif";
          const labelWidth=ctx.measureText(label).width;
          const tx=Math.max(4,Math.min(stageWidth-labelWidth-14,tip[0]+8));
          const ty=Math.max(stageTop+13,Math.min(stageTop+stageHeight-6,tip[1]-2));
          ctx.fillStyle="#fff";ctx.fillText(label,tx,ty);
        }
        points.push({...item,tip});
      }
      if(closeView>0){
        const fadeHeight=stageHeight*.16, fadeBottom=stageTop+stageHeight+24;
        const fade=ctx.createLinearGradient(0,fadeBottom-fadeHeight,0,fadeBottom);
        fade.addColorStop(0,"transparent");
        fade.addColorStop(1,`rgb(23 35 56 / ${closeView*.72})`);
        ctx.save();
        ctx.fillStyle=fade;
        ctx.fillRect(0,fadeBottom-fadeHeight,w,fadeHeight);
        ctx.restore();
      }
    }
    function tick(now){
      frame=0;
      const dx=angleDelta(view[0],destination[0]);
      const dy=destination[1]-view[1];
      const roll=angleDelta(view[2],destination[2]);
      const targetFocus=focused?1:0;
      const moving=geography==="globe"&&Math.abs(dx)+Math.abs(dy)+Math.abs(roll)>.12;
      const settlingFocus=Math.abs(targetFocus-focusProgress)>.002;
      const settlingZoom=destinationZoom!=null&&Math.abs(destinationZoom-zoom)>.002;
      const settlingPan=destinationPan&&Math.hypot(destinationPan[0]-pan[0],destinationPan[1]-pan[1])>.25;
      const canTurn=!drag;
      const animate=!motion.matches&&visible;
      const idleTurn=animate&&geography==="globe"&&!focused&&zoom<=1.12&&canTurn&&!moving;
      const floating=animate&&geography==="globe"&&focused&&canTurn;
      const growing=animate&&flash&&now-flash<760;
      const transitioning=moving&&canTurn||settlingFocus||settlingZoom||settlingPan||growing;
      if ((idleTurn||floating)&&!transitioning&&previousPaint&&now-previousPaint<32) {
        restart();
        return;
      }
      if(moving&&!motion.matches&&canTurn) view=[view[0]+dx*.17,view[1]+dy*.17,view[2]+roll*.17];
      else if(canTurn) view=destination.slice();
      if(idleTurn&&previousPaint){
        view[0]=(view[0]+Math.min(now-previousPaint,60)*.0013+540)%360-180;
        destination=view.slice();
      }
      focusProgress=settlingFocus&&!motion.matches?focusProgress+(targetFocus-focusProgress)*.2:targetFocus;
      if(destinationZoom!=null){
        if(settlingZoom&&!motion.matches) zoom+=(destinationZoom-zoom)*.2;
        else { zoom=destinationZoom; destinationZoom=null; }
      }
      if(destinationPan){
        if(settlingPan&&!motion.matches)pan=pan.map((value,i)=>value+(destinationPan[i]-value)*.2);
        else {pan=destinationPan;destinationPan=null;}
      }
      paint(now);
      previousPaint=now;
      if(animate&&(idleTurn||floating||transitioning))restart();
    }
    function restart(){ if(!frame)frame=requestAnimationFrame(tick); }
    canvas.addEventListener("wheel",event=>{
      event.preventDefault();
      if(!event.deltaY)return;
      destinationZoom=destinationPan=null;
      const pixels=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?stage.clientHeight:1);
      const next=Math.max(.65,Math.min(geography==="flat"?9:3.5,zoom*Math.exp(-pixels*.0018)));
      if((geography==="flat"||focused)&&next!==zoom){
        const bounds=canvas.getBoundingClientRect();
        const x=event.clientX-bounds.left-stage.clientWidth*.5;
        const y=event.clientY-bounds.top-stage.offsetTop-stage.clientHeight*(.51+(focused?focusProgress*.13:0));
        const ratio=next/zoom;
        pan=[x-(x-pan[0])*ratio,y-(y-pan[1])*ratio];
      }
      zoom=next;hideTip();restart();
    },{passive:false});
    canvas.addEventListener("pointerdown",event=>{
      if(event.button!==0)return;
      destinationZoom=destinationPan=null;
      hideTip();
      drag={x:event.clientX,y:event.clientY,view:view.slice(),radius:projection?.scale()??1,pan:pan.slice(),moved:false};
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove",event=>{
      if(!drag)return;
      const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
      if(Math.hypot(dx,dy)>4)drag.moved=true;
      if(drag.moved){
        if(geography==="globe"){
          const yaw=-Math.atan2(dx,drag.radius)*180/Math.PI;
          const pitch=Math.atan2(dy,drag.radius)*180/Math.PI;
          const frame=d3.geoRotation(rotateFor(drag.view));
          const turn=d3.geoRotation([-yaw,-pitch,0]);
          // Apply drag in camera coordinates so the globe turns around its sphere,
          // including when a regional focus has rolled the camera.
          view=uprightView(frame.invert([yaw,pitch]),frame.invert(turn.invert([0,45])));
          destination=view.slice();
        } else {
          pan=[drag.pan[0]+dx,drag.pan[1]+dy];
        }
        restart();
      }
    });
    canvas.addEventListener("pointerup",event=>{
      if(drag&&!drag.moved){
        const rect=canvas.getBoundingClientRect(), x=event.clientX-rect.left,y=event.clientY-rect.top;
        const selected=points.reduce((best,item)=>{
          const dx=item.tip[0]-item.x,dy=item.tip[1]-item.y;
          const distanceSquared=dx*dx+dy*dy;
          const t=distanceSquared ? Math.max(0,Math.min(1,((x-item.x)*dx+(y-item.y)*dy)/distanceSquared)) : 0;
          const near=Math.hypot(item.x+dx*t-x,item.y+dy*t-y);
          return near<(best?.near??15)?{item,near}:best;
        },null);
        if(selected)select(selected.item.name);
        else if(geography==="flat"&&scope==="domestic"&&projection&&provinces){
          const xy=projection.invert([x,y]);
          const feature=provinces.features.find(f=>d3.geoContains(f,xy));
          const name=feature&&provinceName(feature.properties.name);
          if(name&&displayedRows.some(r=>r[0]===name))select(name);
        }
      }
      drag=null;
      restart();
    });
    canvas.addEventListener("pointercancel",()=>{drag=null;restart();});
    const observer=new ResizeObserver(()=>{if(rendered)restart();});
    observer.observe(canvas);
    observer.observe(stage);
    const visibility=new IntersectionObserver(([entry])=>{
      visible=entry.isIntersecting;
      if(visible){previousPaint=0;restart();}
    });
    visibility.observe(canvas);
    motion.addEventListener("change",restart);
    setTimeline();update();rendered=true;restart();
    onCleanup(()=>{
      observer.disconnect();visibility.disconnect();motion.removeEventListener("change",restart);
      if(frame)cancelAnimationFrame(frame);
    });
    return {element:scene,chooseYear,select};
  }

  function yearColumns(rows){
    return onePeriods.map((_,i)=>rows.map(r=>r[i+1]??0));
  }
  function renderOne() {
    const scene=createScene(false, fn=>{cleanupScene=fn;});
    const highlights=one.years.slice(-2).map(([year,...counts])=>
      metric(year+(typeof year==="number"?" 年获批":" 获批"),sum(counts)+" 条"));
    main.append(el("h2","section-caption","中国新药获批情况汇总"),
      el("div","metrics",metric("1 类获批记录",one.records.length+" 条",periodLabel(onePeriods)),
        ...highlights,
        metric("主流市场上市记录",one.markets.length+" 条","按美国、欧盟、日本记录展示")),
      scene.element);
    const charts=el("div","panel-grid");
    const diseaseRows=one.diseases.slice().sort((a,b)=>sum(b.slice(1))-sum(a.slice(1)));
    const diseaseTotals=onePeriods.map((_,i)=>sum(diseaseRows.map(row=>row[i+1])));
    charts.append(columns(panel("化生中年度获批数量",periodLabel(onePeriods)+" · 按药品类型堆积",true),
      onePeriods,one.drugTypes??classOne,one.years.map(r=>r.slice(1)),{stacked:true,onYear:scene.chooseYear}),
      columns(panel("疾病领域年度构成","按各期药品总数计算占比，堆积顺序按区间累计固定。"),onePeriods,
        diseaseRows.map(r=>r[0]),yearColumns(diseaseRows),{stacked:true,percent:true,
          colors:[themeOrange,...palette],counts:(i,j)=>diseaseRows[j][i+1]||0,denominator:i=>diseaseTotals[i]}),
      columns(panel("机制分类年度构成","100% 堆积柱 · 保留底表分类"),onePeriods,
        one.mechanisms.map(r=>r[0]),yearColumns(one.mechanisms),{stacked:true,percent:true,counts:(i,j)=>one.mechanisms[j][i+1]||0}));
    const markets=panel("主流市场上市药物","按 Excel 展示卡片。只展示已有欧美日记录的药物。",true);
    markets.append(el("div","market-grid",...one.markets.map(r=>{
      const name=r[1], destinations=String(r[9]).trim().split("、");
      return el("article","market",
        el("div","chips",el("span","chip",r[0]),...destinations.map(m=>el("span","chip",m))),
        el("h3","",name),
        el("p","quiet",[r[4],r[3],r[6]].filter(Boolean).join(" · ")),
        el("p","quiet",r[2]),
        control("查看记录",()=>displayTable(name,["字段","记录原文"],[
          ["获批年份",r[0]],["上市许可持有人",r[2]],["所属省份／国家",r[4]],
          ["疾病领域",r[6]],["作用机制",r[8]],["主流市场",r[9]],["特殊程序",r[10]]
        ],"来源：1 类药工作簿「作图参考」主流市场上市药物展示表。"),"subtle"));
    })));
    charts.append(markets);
    main.append(charts);
    footer.textContent="底表：2021-2025年获批1类新药数据-v5.xlsx。海外 TOP9 的九国名单来自「作图参考」。五年累计覆盖 2021–2025 年，2026H1 为单独一期。地图按底表归属地区聚合药品记录。";
  }

  function renderTwo(){
    const scene=createScene(true, fn=>{cleanupScene=fn;});
    const charts=el("div","panel-grid");
    const rows=two.tables;
    const annual=rows[2].slice(1);
    const annualTotals=annual.map(r=>sum(r.slice(1,two.metrics?undefined:-1)));
    const annualSeries=two.metrics?rows[2][0].slice(1):rows[2][0].slice(1,5);
    const currentMetrics=two.metrics?.map(([title,value])=>metric(title,String(value)))??[
      metric("2 类五年去重药品","176 个","按归并药品编号去重"),
      metric("2025 年获批","71 个","当年获批药品口径"),
      metric("2025 年同比",format(rows[2][5][5]/rows[2][4][5]*100-100,"%"),"较 2024 年"),
      metric("受理号","436 条","可由药品编号回查")
    ];
    main.append(el("h2","section-caption","中国新药获批情况汇总"),
      el("div","metrics",...currentMetrics),scene.element);
    charts.append(ring(panel("五年药品构成",periodLabel(twoYears)+" 年跨年去重"),rows[0].slice(1)),
      bars(panel("省级地区分布","同省同品种计一次，跨省可分别计入。"),rows[1].slice(1)," 个",
        name=>{scene.select(name);openTwoLookup(name,"province");}));
    charts.append(columns(panel("化生中年度获批药品数","分组柱为药品类别，折线为年度合计。",true),
      twoYears,annualSeries,annual.map(r=>r.slice(1,1+annualSeries.length)),
      {line:{name:"年度合计",values:annualTotals},cap:Math.max(10,Math.ceil(Math.max(...annualTotals)/20)*20)}));
    const leaderboards=[
      ["靶点 TOP10",3,"target","点击靶点查看底表中的关联药品。"],
      ["获批企业 TOP10",4,"company","按原清单列名主体归并。"],
      ["剂型 TOP8",5,"form","缓控释片剂并入片剂。"]
    ];
    leaderboards.forEach(([label,i,key,note])=>charts.append(bars(panel(label,note),rows[i].slice(1)," 个",name=>openTwoLookup(name,key))));
    const approval=panel("审批通道构成","同一年并列展示各药品类别。以每年每类药品数为分母，无样本留空。",true);
    const series=two.channels??rows[6][0].slice(1,7).map(label=>label.split("｜")[1]);
    const groups=two.groups??["化学药","生物药","中药"];
    const byPeriod=rows[6].slice(1);
    const fractions=two.approval?.map(row=>row.values)??byPeriod.map((r,i)=>r.slice(1+(i%3)*6,7+(i%3)*6));
    const ns=two.approval?.map(row=>two.denominators[row.year+" "+row.group]??0)??byPeriod.map(r=>two.denominators[r[0]]??0);
    const plot=el("div","approval-plot wide",el("h2","","审批通道构成"));
    columns(plot,fractions.map((_,i)=>groups[i%groups.length]),series,fractions,{
      stacked:true,percent:true,clusters:twoYears,denominator:i=>ns[i],
      counts:(i,j)=>Math.round((fractions[i][j]??0)*ns[i])
    });
    plot.firstElementChild.remove();
    approval.append(plot);
    charts.append(approval,
      horizontalStructure(panel("注册分类构成","按药品大类计算组内占比。",true),rows[7][0].slice(1),rows[7].slice(1)),
      columns(panel("分组年度同比","上年为零或无可比基期时留空。",true),
        two.metrics?rows[8].slice(1).map(r=>r[0]):years,rows[8][0].slice(1),
        rows[8].slice(1).map(r=>r.slice(1).map(v=>v==null?null:two.metrics?v:v*100)),{suffix:"%",cap:100}));
    main.append(charts);
    footer.textContent=two.workbook
      ? ["底表："+two.workbook,two.coverage_note,...two.notes].filter(Boolean).join(" · ")
      : "底表：2类药品获批截图原生图与数据.xlsx。省级视图可回查累计地区榜对应的药品编号。";
  }

  function miniShare(title,record,tag){
    const card=panel(title,"柱为款数，折线为占当年新药比例。");
    return columns(card,record.slice(1).map(r=>r[0]),[tag],record.slice(1).map(r=>[r[1]]),{colors:["#6789be"],line:{name:"占比",values:record.slice(1).map(r=>r[3])},lineMax:100,lineSuffix:"%"});
  }
  function renderFda(){
    const total=fda[0].at(-1);
    main.append(el("h2","section-caption","FDA 审评五年总览"),
      el("div","metrics",
        metric("新药批准",total[1]+" 款",periodLabel(fdaYears)),
        metric("同类首创",total[6]+" 款",format(total[6]/total[1]*100,"%")),
        metric("孤儿药",total[7]+" 款",format(total[7]/total[1]*100,"%")),
        metric("至少一种加速通道",total[8]+" 款",format(total[8]/total[1]*100,"%")),
        metric("生物类似药累计",total[10]+" 款","自 2015 年起累计")));
    const split=horizontalStructure(panel("肿瘤与非肿瘤构成",`肿瘤 ${total[2]} 款 · 非肿瘤 ${total[3]} 款`,true),
      ["肿瘤","非肿瘤"],[["本期合计",total[1]?total[2]/total[1]:0,total[1]?total[3]/total[1]:0]]);
    const grid=el("div","panel-grid",split);
    grid.append(
      columns(panel("历年新药批准数量",periodLabel(fdaYears)+" 为当前区间",true),
        fda[1].slice(1).map(r=>r[0]),["新药批准"],fda[1].slice(1).map(r=>[r[1]]),
        {avg:total[1]/fdaYears.length,highlight:y=>fdaYears.some(year=>String(year)===String(y))}),
      columns(panel("生物类似药批准","当年批准柱和自 2015 年起累计曲线。",true),
        fda[2].slice(1).map(r=>r[0]),["当年批准"],fda[2].slice(1).map(r=>[r[1]]),
        {line:{name:"累计批准",values:fda[2].slice(1).map(r=>r[2])},lineMax:Math.max(100,total[10])}),
      miniShare("同类首创数量与占比",fda[3],"同类首创"),
      miniShare("孤儿药数量与占比",fda[4],"孤儿药"),
      columns(panel("特殊审评通道","同一药品可计入多个通道。"),fda[5].slice(1).map(r=>r[0]),
        ["快速通道","突破性疗法","优先审评","加速批准"],fda[5].slice(1).map(r=>r.slice(1))),
      trends(panel("审评效率三项指标","悬停各年度点查看款数与比例。"),fda[6].slice(1).map(r=>r[0]),
        ["PDUFA 达标","首轮批准","美国首批"],fda[6].slice(1).map(r=>r.slice(1))),
      bars(panel("剂型构成","五年累计，保留底表剂型分类。"),fda[7].slice(1).map(r=>[r[0],r[1],format(r[2],"%")])," 款"),
      columns(panel("给药途径结构逐年分布","按各年款数堆积。"),publication?fda[8][0].slice(3):fdaYears,
        fda[8].slice(1).map(r=>r[0]),fda[8][0].slice(3).map((_,i)=>fda[8].slice(1).map(r=>r[3+i])),
        {stacked:true}),
      bars(panel("疾病领域数量 TOP10","保留第 10 位并列，实际展示 13 类。",true),
        fda[9].slice(1).map(r=>[r[1],r[2],format(r[3],"%")+(r[6]?" · 并列":"")])," 款")
    );
    main.append(grid);
    footer.textContent="底表：FDA审评五年纵览_图表底表-V1.xlsx。统计沿用 FDA 年报整理口径。通道类别可叠加。疾病细分领域沿用工作簿归类。";
  }

  function renderGraph(){
    const categories=[...new Set(graph.nodes.map(node=>node.group))];
    const nodes=graph.nodes.map(node=>({
      ...node,label:node.id,color:palette[categories.indexOf(node.group)],radius:4+Math.sqrt(node.count)*2.7
    }));
    const edges=graph.links.map(([source,target,count,products])=>({source,target,count,products:
      Array.isArray(products)?products:String(products||"").split("；").filter(Boolean)}));
    const width=920,height=540,center=[width*.5,height*.50];
    function centerOf(group){
      const a=categories.indexOf(group)*Math.PI*2/categories.length-Math.PI*.5;
      return [center[0]+Math.cos(a)*330,center[1]+Math.sin(a)*185];
    }
    d3.forceSimulation(nodes).randomSource(d3.randomLcg(83))
      .force("edge",d3.forceLink(edges).id(d=>d.id).distance(95).strength(.16))
      .force("x",d3.forceX(d=>centerOf(d.group)[0]).strength(.16))
      .force("y",d3.forceY(d=>centerOf(d.group)[1]).strength(.16))
      .force("charge",d3.forceManyBody().strength(-135).distanceMax(280))
      .force("collide",d3.forceCollide(d=>d.radius+12).iterations(4)).stop().tick(320);
    const left=Math.min(0,...nodes.map(node=>node.x-85));
    const top=Math.min(0,...nodes.map(node=>node.y-32));
    const right=Math.max(width,...nodes.map(node=>node.x+85));
    const bottom=Math.max(height,...nodes.map(node=>node.y+32));
    const picture=graphSvg("复方药物靶点共现图",`${left} ${top} ${right-left} ${bottom-top}`);
    const viewport=svg("g"),linkLayer=svg("g"),nodeLayer=svg("g");
    viewport.append(linkLayer,nodeLayer);picture.append(viewport);
    const zoom=d3.zoom().scaleExtent([.55,5])
      .filter(event=>event.type==="wheel" || !event.button && !event.target.closest(".graph-node"))
      .on("start",hideTip)
      .on("zoom",event=>viewport.setAttribute("transform",event.transform.toString()));
    d3.select(picture).call(zoom).on("dblclick.zoom",null);
    const listId="network-targets";
    const search=el("input");
    search.placeholder="搜索靶点";
    search.setAttribute("aria-label","搜索靶点");
    search.setAttribute("list",listId);
    const options=el("datalist");
    options.id=listId;
    for(const item of nodes){
      const option=el("option");option.value=item.label;options.append(option);
    }
    const side=el("aside","panel network-aside");
    let chosen=null;
    let chosenEdge=null;
    const choices=new Map(), lines=new Map();
    const offsets=new Map();
    let driftFrame=0, driftTime=0, driftPrevious=0, graphVisible=false, graphEngaged=false;
    const labelMeasure=el("canvas").getContext("2d");
    labelMeasure.font='12px Outfit, "Segoe UI", sans-serif';
    function placeLabels(activeItems) {
      const occupied=nodes.map(({x,y,radius:r})=>[x-r-2,y-r-2,x+r+2,y+r+2]);
      const ranked=[...nodes].sort((a,b)=>Number(activeItems.has(b))-Number(activeItems.has(a)) || b.count-a.count);
      for(const item of ranked){
        const {label}=choices.get(item);
        label.style.display="none";
        if(item.count<4&&!activeItems.has(item)) continue;
        const textWidth=Math.ceil(labelMeasure.measureText(item.label).width)+4;
        const gap=item.radius+6;
        const candidates=[
          [gap,4],[-gap-textWidth,4],[-textWidth/2,-gap],[-textWidth/2,gap+11]
        ];
        for(const [x,y] of candidates){
          const box=[item.x+x,item.y+y-12,item.x+x+textWidth,item.y+y+4];
          if(box[0]<left+4||box[1]<top+4||box[2]>right-4||box[3]>bottom-4) continue;
          if(occupied.some(([l,t,r,b])=>box[0]<r&&box[2]>l&&box[1]<b&&box[3]>t)) continue;
          label.setAttribute("x",x);
          label.setAttribute("y",y);
          label.style.display="";
          occupied.push(box);
          break;
        }
      }
    }
    function inspectNode(item){
      chosen=item;chosenEdge=null;updateGraph();
    }
    function inspectEdge(edge){
      chosen=null;chosenEdge=edge;updateGraph();
    }
    edges.forEach(edge=>{
      const line=svg("line",{x1:edge.source.x,y1:edge.source.y,x2:edge.target.x,y2:edge.target.y,
        stroke:"#8ca7cd","stroke-width":Math.max(1.5,edge.count*.78),"stroke-linecap":"round"});
      const hit=svg("line",{x1:edge.source.x,y1:edge.source.y,x2:edge.target.x,y2:edge.target.y,stroke:"transparent","stroke-width":11});
      const label=edge.source.label+" 与 "+edge.target.label+"，"+edge.count+" 个共现复方";
      markTip(hit,label);
      tipAction(hit,label,()=>inspectEdge(edge));
      hit.addEventListener("mouseenter",()=>{if(!chosenEdge) line.setAttribute("stroke",themeOrange);});
      hit.addEventListener("mouseleave",updateEdges);
      lines.set(edge,{line,hit});linkLayer.append(line,hit);
    });
    nodes.forEach(item=>{
      const {radius}=item;
      const group=svg("g",{class:"graph-node",transform:`translate(${item.x} ${item.y})`});
      const dot=svg("circle",{r:radius,fill:item.color,stroke:"#fff","stroke-width":1.4});
      const label=svg("text",{x:radius+4,y:4,textContent:item.label});
      group.append(dot,label);
      const description=item.label+" · "+item.group+" · "+item.count+" 个复方";
      markTip(group,description);
      tipAction(group,description,()=>inspectNode(item));
      d3.select(group).call(d3.drag().container(()=>viewport).subject(()=>position(item)).clickDistance(4)
        .on("start",()=>{graphEngaged=true;hideTip();}).on("drag",event=>{
          hideTip();
          const [dx,dy]=offsets.get(item)??[0,0];
          item.x=event.x-dx;item.y=event.y-dy;
          drawPositions();
        }).on("end",()=>{
          graphEngaged=false;
          placeLabels(activeNodes());
          startDrift();
        }));
      choices.set(item,{group,dot,label});nodeLayer.append(group);
    });
    function position(item){
      const [dx,dy]=offsets.get(item)??[0,0];
      return {x:item.x+dx,y:item.y+dy};
    }
    function drawPositions(){
      for(const [item,{group}] of choices){
        const {x,y}=position(item);
        group.setAttribute("transform",`translate(${x} ${y})`);
      }
      for(const [edge,{line,hit}] of lines){
        const a=position(edge.source), b=position(edge.target);
        for(const segment of [line,hit]){
          segment.setAttribute("x1",a.x);segment.setAttribute("y1",a.y);
          segment.setAttribute("x2",b.x);segment.setAttribute("y2",b.y);
        }
      }
    }
    function drift(now){
      driftFrame=0;
      if(!graphVisible||graphEngaged||motion.matches)return;
      if(now-driftPrevious>=38){
        driftTime+=Math.min(now-driftPrevious,50);
        driftPrevious=now;
        nodes.forEach((item,i)=>offsets.set(item,[
          (Math.sin(driftTime/1750+i*1.4)-Math.sin(i*1.4))*2,
          (Math.sin(driftTime/2150+i*2.6)-Math.sin(i*2.6))*2.5
        ]));
        drawPositions();
      }
      startDrift();
    }
    function startDrift(){
      if(!driftFrame&&graphVisible&&!graphEngaged&&!motion.matches)driftFrame=requestAnimationFrame(drift);
    }
    const graphVisibility=new IntersectionObserver(([entry])=>{
      graphVisible=entry.isIntersecting;
      startDrift();
    });
    graphVisibility.observe(picture);
    function updateGraphMotion(){
      if(motion.matches){offsets.clear();drawPositions();}
      else startDrift();
    }
    motion.addEventListener("change",updateGraphMotion);
    cleanupScene=()=>{
      graphVisibility.disconnect();
      motion.removeEventListener("change",updateGraphMotion);
      if(driftFrame)cancelAnimationFrame(driftFrame);
    };
    function visibleEdge(edge){
      return !chosen&&!chosenEdge || chosenEdge===edge || chosen&&(edge.source===chosen||edge.target===chosen);
    }
    function updateEdges(){
      lines.forEach(({line},edge)=>{
        line.setAttribute("opacity",visibleEdge(edge)?1:.16);
        line.setAttribute("stroke",chosenEdge===edge?themeOrange:"#8ca7cd");
      });
    }
    function activeNodes(){
      return new Set(chosenEdge?[chosenEdge.source,chosenEdge.target]:chosen?[chosen]:[]);
    }
    function updateGraph(){
      updateEdges();
      const neighbors=new Set(edges.filter(visibleEdge).flatMap(e=>[e.source,e.target]));
      const activeItems=activeNodes();
      choices.forEach(({group,dot},item)=>{
        const active=activeItems.has(item);
        group.setAttribute("opacity",!chosen&&!chosenEdge||active||neighbors.has(item)?1:.24);
        dot.setAttribute("fill",active?themeOrange:item.color);
      });
      placeLabels(activeItems);
      const item=chosenEdge??chosen;
      if(!item){
        side.replaceChildren(el("h2","","关联复方"),el("p","quiet","点击靶点或连线查看相应复方。"));
        return;
      }
      side.replaceChildren(el("h2","",chosenEdge?item.source.label+" × "+item.target.label:item.label),
        el("p","quiet",chosenEdge?item.count+" 个共现复方":item.group+" · "+item.count+" 个复方"),
        el("ol","",...item.products.map(name=>el("li","",name))));
    }
    search.addEventListener("input",()=>{
      const match=nodes.find(item=>item.label.toLowerCase()===search.value.trim().toLowerCase()||
        item.id.toLowerCase()===search.value.trim().toLowerCase());
      if(match)inspectNode(match);
    });
    const reset=control("复位视角",()=>{chosen=chosenEdge=null;search.value="";d3.select(picture).call(zoom.transform,d3.zoomIdentity);updateGraph();},"subtle");
    const card=panel("复方药物靶点关系图","拖拽节点移动，拖拽空白平移，滚轮缩放。节点大小表示频次，线宽表示共现复方数。");
    card.classList.add("network-main");
    card.querySelector(".panel-head").append(el("div","chips",search,options,reset));
    card.append(picture,legend(categories));
    updateGraph();
    const distribution=el("div","panel-grid",
      ring(panel("疾病领域分布","每种复方药物按底表归入一个疾病领域。"),graph.diseases,{pie:true,colors:[themeOrange,...palette]}),
      ring(panel("地区分布","国内含港澳台地区。占比按 "+sum(graph.regions.map(row=>row[1]))+" 条药品记录计算。"),graph.regions,{pie:true,colors:[palette[0],themeOrange]}));
    main.append(el("div","network",card,side),distribution);
    footer.textContent="底表：2021-2026中国获批上市复方药物-v6.xlsx。关系取自「靶点连线图示意图」，节点按关联复方最常见的疾病领域着色。共现关系不代表已证实的生物学因果。";
  }

  function revealCards(){
    if(motion.matches||!gsap)return ()=>{};
    const cards=main.querySelectorAll(".metric, .panel-grid > .panel, .network > .panel");
    const observer=new IntersectionObserver(entries=>{
      const entering=entries.filter(entry=>entry.isIntersecting).map(entry=>entry.target);
      if(!entering.length||motion.matches)return;
      gsap.killTweensOf(entering);
      gsap.fromTo(entering,{opacity:0,y:18},{
        opacity:1,y:0,duration:.48,ease:"power2.out",stagger:.08,clearProps:"opacity,transform"
      });
    },{threshold:.12});
    cards.forEach(card=>observer.observe(card));
    const clear=()=>{
      gsap.killTweensOf(cards);
      gsap.set(cards,{clearProps:"opacity,transform"});
    };
    function updateMotion(){if(motion.matches)clear();}
    motion.addEventListener("change",updateMotion);
    return ()=>{
      observer.disconnect();
      motion.removeEventListener("change",updateMotion);
      clear();
    };
  }
  function render(view){
    hideTip();
    cleanupScene();
    cleanupReveal();
    cleanupScene=()=>{};
    selectedView=view;
    selection.select(view);
    main.replaceChildren();
    [renderOne,renderTwo,renderFda,renderGraph][view]();
    cleanupReveal=revealCards();
    if(publication){
      const board=publication.boards[view];
      footer.textContent=["底表："+board.workbook,board.coverage_note,...(board.notes??[])].filter(Boolean).join(" · ");
    }
  }
  const selection=pills(names.map((name,i)=>[i,name]),selectedView,view=>{
    if(view===selectedView)return;
    render(view);
    onViewChange?.(view);
  },"","数据视图");
  viewNav.classList.remove("pill");
  viewNav.replaceWith(selection);
  render(names[initialView] ? initialView : 0);

  signal.addEventListener('abort', () => {
    cleanupScene();
    cleanupReveal();
    if (dialog.open) dialog.close();
  }, { once: true });
  return host;
}
