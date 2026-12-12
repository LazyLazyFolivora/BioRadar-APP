const stages = [
  ['采集原件', '每条蓝线对应交底文件列出的一条来源或采集栏目。白色光点代表原件记录。'],
  ['关联对象', '以试验登记号为线索，将分散的记录关联到同一项试验。'],
  ['识别变化', '以同一登记号对照两版原件，定位发生变化的字段。'],
  ['整理成刊', '将字段差异与原件引用写入资讯卡。']
];
const mechanismStages = [
  ['采集原件', '收录一条研究声明及其附带的实验材料。'],
  ['关联对象', '将声明、研究对象和实验材料关联到同一条线索。'],
  ['评估机制证据', 'BioCheck 核对出处后，MechEvidence 判断材料能支持哪一部分声明，并记录证据缺口。'],
  ['整理成刊', '将声明、支撑材料和证据缺口整理为一张带出处的情报卡。']
];
export const mechanismExample = {
  title: '一条机制声明能被证据支持到什么程度？',
  claim: '样例论文提出，候选药 A 的表型变化由通路 B 介导。',
  support: '样例材料记录了表型变化与通路 B 的指标变化同时出现。',
  gap: '材料未提供能区分通路 B 与其他解释的对照，因果关系仍待验证。'
};

const sources = [
  ['临床登记', '试验登记号、申办方、分期、招募状态和计划日期。登记更新可按编号关联前后版本。'],
  ['监管公告', '药品审评、批准、风险通告和监管名单等文件。可按机构、产品和公告日期追溯。'],
  ['企业披露', '公司公告、管线进展和交易披露等材料。保留发布主体及材料出处。'],
  ['研究文献', '期刊论文和预印本的公开信息。保留文献标识与出处，明确区分材料类型。']
];
const sourceLevels = [.18, .39, .61, .82];
// Count collection channels in the briefing, grouping filings and company/media under disclosures.
const streamLabels = [
  ['ClinicalTrials.gov', 'AACT 历史快照', 'ChiCTR', 'CDE 临床试验登记', 'WHO ICTRP'],
  ['CDE 信息公开', 'CDE 化学药目录集', 'CDE 品种公示', 'CDE 附条件批准', 'CDE 指导原则', 'CDE 工作动态',
    ...Array.from({ length: 6 }, (_, i) => 'NMPA 药品栏目 ' + (i + 1)),
    'FDA 说明书', 'FDA 橙皮书', 'Drugs@FDA', 'FDA 召回', 'FDA 完整回应函', 'FDA 警告信',
    'FDA 新闻稿', 'FDA 安全通讯', 'EMA 药品总表', 'EMA 新闻'],
  ['巨潮资讯', '港交所公告', '港交所定期报告', 'SEC 临时公告', 'SEC 财报', '江苏药企官网',
    ...Array.from({ length: 4 }, (_, i) => '中国医药创新促进会栏目 ' + (i + 1)),
    '医药魔方', '动脉网', '罗氏新闻稿', '药企新闻 RSS'],
  ['PubMed', 'Europe PMC', 'bioRxiv', 'medRxiv', 'arXiv']
];
const sourceStreams = streamLabels.map(labels => labels.length);
const sourceBundleHeight = 28;
const dataflowWidth = 1.1;
const signalOrange = '#eb4425';
const atlasLinks = [
  [-.35, -.45], [.41, -.36], [.24, .47], [-.36, .25],
  [-.72, -.31], [-.52, -.72], [.72, -.6], [.78, -.12],
  [.53, .71], [-.39, .69], [-.76, .22]
];
const systems = [
  ['Fabric', '存原件与版本', 0], ['Atlas', '关联研究对象', 1],
  ['BioRadar', '识别变化与成刊', 3],
  ['BioCheck', '核对事实与出处', 2], ['MechEvidence', '评估机制证据', 2]
];
const radarData = Array.from({ length: 23 }, (_, index) => ({
  distance: .16 + (index * 31 % 76) / 100,
  direction: index * 2.39996,
  selected: [3, 10, 17].includes(index)
}));

export function createAboutFlow({ node, button, signal, onReport }) {
  const canvas = node('canvas', 'evidence-flow-canvas');
  canvas.setAttribute('aria-hidden', 'true');
  const stage = node('div', 'evidence-flow-stage', canvas);
  const tooltip = node('div', 'evidence-flow-tooltip');
  tooltip.hidden = true;
  let pointer;
  stage.addEventListener('pointermove', event => {
    const rect = stage.getBoundingClientRect();
    pointer = event.target === canvas ? [event.clientX - rect.left, event.clientY - rect.top] : undefined;
    draw();
  });
  stage.addEventListener('pointerleave', () => { pointer = undefined; draw(); });
  const note = node('p', 'evidence-flow-note');
  const noteText = node('span');
  const noteTitle = node('strong');
  note.append(noteTitle, noteText);
  const sourceGroups = sources.map(([title], index) => node('details', '',
      node('summary', '', title + ' · ' + streamLabels[index].length + ' 条'),
      node('ul', '', ...streamLabels[index].map(label => node('li', '', label)))));
  const sourceDirectory = node('details', 'evidence-source-list',
    node('summary', '', '查看信息源'), ...sourceGroups);
  const staticSteps = node('ol', 'evidence-flow-static');
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const compact = window.matchMedia('(max-width: 640px)');
  let playing = !reduced.matches;
  let tracing = false;
  let showEvidence = false;
  let complete = false;
  let selectedSource = 0;
  let exploring = false;
  let index = 0;
  let elapsed = 0;
  let lastFrame;
  let frame;
  let visible = false;
  let width = 0;
  let height = 0;
  let mechanism = false;
  let caseReady = false;

  const systemsMap = node('div', 'evidence-flow-systems', ...systems.map(([name, role]) =>
    node('div', '', node('strong', '', role), node('span', '', name), node('small', 'about-system-status'))));
  const inputs = sources.map(([title], value) => {
    const source = button(title, 'evidence-flow-input', () => {
      selectedSource = value; exploring = true; tracing = showEvidence = complete = false; index = 0; elapsed = 0;
      sourceDirectory.open = true;
      sourceGroups.forEach((group, index) => { group.open = index === value; });
      reflect(); syncPlayback(); draw();
    });
    source.style.top = (sourceLevels[value] * 100) + '%';
    return source;
  });
  const atlasLabel = node('span', 'evidence-flow-atlas-label', '同一试验 · NCT07028268');
  const changeTitle = node('strong', '', '发现变更');
  const changeSummary = node('span', '', '预计完成 2025-12 → 2026-12');
  const change = node('div', 'evidence-flow-change', changeTitle, changeSummary);
  change.hidden = true;
  const output = button('', 'evidence-flow-result', () => {
    if (!complete) return;
    if (showEvidence || mechanism) { onReport(mechanism ? 'mechanism' : undefined); return; }
    showEvidence = true; tracing = !reduced.matches; elapsed = 0;
    reflect(); draw(); syncPlayback();
  });
  output.setAttribute('aria-label', '资讯卡，查看成卡与证据卷宗');
  const cardIcon = node('span', 'evidence-flow-card-icon', node('i'), node('i'), node('i'));
  cardIcon.setAttribute('aria-hidden', 'true');
  output.append(cardIcon);
  stage.append(...inputs, atlasLabel, change, output, tooltip);
  const reportTitle = node('h2');
  const reportSummary = node('p');
  const reportActions = node('div', 'about-case-actions');
  const reportPreview = node('article', 'about-case-report', reportTitle, reportSummary, reportActions);
  const caseButtons = ['临床登记变更', '机制证据评估'].map((label, value) =>
    button(label, '', () => {
      if (mechanism === Boolean(value)) return;
      mechanism = Boolean(value);
      index = elapsed = 0;
      exploring = showEvidence = tracing = complete = caseReady = false;
      sourceDirectory.open = false;
      updateCase(); reflect(); draw(); syncPlayback();
    }));
  const caseSelector = node('div', 'pilltab pilltab--slide about-case-selector', ...caseButtons);
  caseSelector.setAttribute('role', 'group');
  caseSelector.setAttribute('aria-label', '演示案例');

  function updateCase() {
    caseButtons.forEach((control, value) => control.setAttribute('aria-pressed', String(Boolean(value) === mechanism)));
    atlasLabel.textContent = mechanism ? '同一机制声明 · 演示样例' : '同一试验 · NCT07028268';
    changeTitle.textContent = mechanism ? '评估机制证据' : '发现变更';
    changeSummary.textContent = mechanism ? '有相关性线索 · 因果待验证' : '预计完成 2025-12 → 2026-12';
    staticSteps.replaceChildren(...(mechanism ? mechanismStages : stages).map(([title, description]) =>
      node('li', '', node('strong', '', title), node('p', '', description))));
    caseReady ||= reduced.matches || compact.matches;
    renderPreview();
  }

  function renderPreview() {
    reportTitle.textContent = mechanism ? mechanismExample.title : 'NCT07028268 预计完成日期推迟';
    reportSummary.textContent = caseReady ? (mechanism ? mechanismExample.gap :
      '主要完成日期由 2025 年 12 月调整至 2026 年 12 月。登记未说明推迟原因。') :
      '雷达命中后，情报卡将在这里展示结论和证据入口。';
    reportActions.replaceChildren(...(mechanism ? [
      button('查看声明与证据缺口', 'btn btn--accent', () => onReport('mechanism'))
    ] : [
      button('发生了什么', 'btn btn--accent', () => onReport()),
      button('上一版原件摘录', 'btn', () => onReport('trial-07028268-prior')),
      button('当前版原件摘录', 'btn', () => onReport('trial-07028268-current'))
    ]));
    reportActions.hidden = !caseReady;
  }
  const details = node('div', 'evidence-flow-details');
  const references = [
    ['上一版', '2025 年 12 月'],
    ['当前版', '2026 年 12 月']
  ];

  function reflect() {
    stage.dataset.step = String(index);
    stage.dataset.exploring = String(exploring);
    stage.dataset.evidence = String(showEvidence);
    stage.dataset.complete = String(complete);
    inputs.forEach((input, value) => input.setAttribute('aria-pressed', String(exploring && value === selectedSource)));
    [noteTitle.textContent, noteText.textContent] = exploring ? sources[selectedSource] : (mechanism ? mechanismStages : stages)[index];
    if (exploring) noteText.textContent += ' 图中展示 ' + sourceStreams[selectedSource] + ' 条采集通道。';
    if (showEvidence) {
      noteTitle.textContent = '证据回溯';
      noteText.textContent = '沿引用回到同一试验的两版原件。登记材料未说明推迟的原因。';
    }
    output.title = showEvidence ? '打开证据卷宗' : complete ? '回溯证据' : '查看成卡';
    output.setAttribute('aria-label', output.title);
    output.setAttribute('aria-disabled', String(!complete));
    details.replaceChildren(...(showEvidence ?
      references.map(([label, value]) => node('div', '', node('span', '', label), node('strong', '', value))) :
      exploring ? [node('div', '', node('span', '', 'Fabric'), node('strong', '', '保存原件与版本')),
        node('div', '', node('span', '', 'Atlas'), node('strong', '', '识别对象与关联记录'))] :
      complete ? [node('div', '', node('span', '', '命中原因'), node('strong', '', '登记版本差异')),
        node('div', '', node('span', '', '证据状态'), node('strong', '', '可对照两版登记'))] : []));
    details.hidden = !details.childElementCount;
  }

  const ctx = canvas.getContext('2d');
  function draw() {
    if (!ctx || !width || !height) return;
    ctx.clearRect(0, 0, width, height);
    const atlasX = width * .43;
    const atlasY = height * .35;
    const radX = atlasX;
    const radY = atlasY;
    const joining = index === 1 && !exploring;
    const joinTime = playing && !reduced.matches ? elapsed : 2800;
    const reveal = joining ? Math.max(0, Math.min(1, (joinTime - 950) / 600)) : 1;
    const radius = Math.min(height * .50, width * .235);
    const tilt = .59;
    const scanning = index === 2 && !exploring && !showEvidence;
    const moving = scanning && playing && !reduced.matches;
    const wave = scanning ? (moving ? elapsed / 1930 : .80) : -1;
    const hit = scanning && radarData.some(point => point.selected && wave >= point.distance);
    systems.forEach(([name, , step], value) => {
      const unused = name === 'MechEvidence' && !mechanism;
      const active = !unused && !exploring && (name === 'BioRadar' ? index === 3 || scanning || joining && reveal > 0 :
        name === 'MechEvidence' ? hit && wave >= .57 : step === 2 ? hit && (!mechanism || wave < .57) : index === step);
      const item = systemsMap.children[value];
      const finished = name === 'BioCheck' && mechanism && scanning && wave >= .57 ||
        index > Math.min(step, 2) && name !== 'BioRadar';
      const status = unused ? '本案例未使用' : active ? '进行中' : finished ? '已完成' : '待执行';
      if (item.dataset.active !== String(active)) item.dataset.active = String(active);
      const label = item.lastElementChild;
      if (label.textContent !== status) label.textContent = status;
    });
    stage.dataset.hit = String(hit);
    change.hidden = !hit;
    stage.dataset.atlasLabel = String(joining && joinTime >= 2260);
    const arrivals = [3, 10, 17].map(n => n * 24 + 1700);
    const arrived = index === 3 && !showEvidence && elapsed >= arrivals[0];
    stage.dataset.arrival = String(arrived && arrivals.some(time => elapsed <= time + 300 && elapsed >= time));
    if (arrived && !caseReady) { caseReady = true; renderPreview(); }

    function dot(x, y, color, size, glow) {
      ctx.fillStyle = ctx.shadowColor = color;
      ctx.shadowBlur = glow;
      ctx.beginPath(); ctx.arc(x, y, size, 0, Math.PI * 2); ctx.fill();
      ctx.shadowBlur = 0;
    }

    function curve(startX, startY, endX, endY, t) {
      const u = 1 - t;
      return [u ** 3 * startX + 3 * u * t * (startX + endX) / 2 + t ** 3 * endX,
        u * u * (1 + 2 * t) * startY + t * t * (3 - 2 * t) * endY];
    }

    function strokeFlow([startX, startY, endX, endY], color) {
      const mid = (startX + endX) / 2;
      ctx.strokeStyle = color; ctx.lineWidth = dataflowWidth;
      ctx.beginPath(); ctx.moveTo(startX, startY);
      ctx.bezierCurveTo(mid, startY, mid, endY, endX, endY);
      ctx.stroke();
    }

    let nearest;
    function trace(path, color, lit, offset = 0, label) {
      const [startX, startY, endX, endY] = path;
      strokeFlow(path, color);
      if (pointer && label && pointer[0] >= startX && pointer[0] < endX - 12) {
        let lower = 0, upper = 1;
        for (let step = 0; step < 12; step++) {
          const middle = (lower + upper) / 2;
          if (curve(startX, startY, endX, endY, middle)[0] < pointer[0]) lower = middle;
          else upper = middle;
        }
        const distance = Math.abs(curve(startX, startY, endX, endY, (lower + upper) / 2)[1] - pointer[1]);
        if (distance < (nearest?.distance ?? 5)) nearest = { path, label, distance };
      }
      if (!lit) return;
      const progress = reduced.matches ? .65 : (elapsed / 1800 + offset) % 1;
      const t = showEvidence ? 1 - progress : progress;
      const [x, y] = curve(startX, startY, endX, endY, t);
      dot(x, y, '#ffffff', 1.75, 7);
    }

    sourceLevels.forEach((level, source) => {
      const lit = showEvidence ? source === 0 : exploring ? source === selectedSource :
        (!mechanism || source === 3) && (index === 0 || joining && joinTime < 950);
      for (let lane = 0; lane < sourceStreams[source]; lane++) {
        const offset = (lane / (sourceStreams[source] - 1) - .5) * sourceBundleHeight;
        trace([width * .11, height * level + offset, atlasX, atlasY],
          lit ? 'rgba(103,137,190,.86)' : 'rgba(103,137,190,.24)', lit, source / 5 + lane / 7, streamLabels[source][lane]);
      }
    });
    const reportX = width * .88;
    const reportY = height * .5;
    trace([radX, radY, reportX, reportY], showEvidence ? signalOrange : 'rgba(103,137,190,.62)',
      showEvidence, 0, '汇聚数据流 · 流向资讯卡');
    tooltip.hidden = !nearest;
    if (nearest) {
      tooltip.textContent = nearest.label;
      tooltip.style.left = Math.min(pointer[0] + 10, width * .67) + 'px';
      tooltip.style.top = Math.max(pointer[1] - 34, 0) + 'px';
    }
    if (index === 0 || exploring || reveal === 0) {
      if (nearest) strokeFlow(nearest.path, signalOrange);
      return;
    }

    function project(x, y) {
      const gap = Math.hypot(x, y) - wave;
      const lift = moving ? Math.exp(-gap * gap * 70) * Math.sin(gap * 20) * 8 : 0;
      return [radX + x * radius, radY + y * radius * tilt - lift];
    }
    ctx.lineWidth = .85;
    if (index < 3) for (const flip of [false, true]) {
      for (let line = -6; line <= 6; line++) {
        const fixed = line / 7;
        const end = Math.sqrt(1 - fixed * fixed);
        let previous;
        for (let step = 0; step <= 24; step++) {
          const along = -end + end * step / 12;
          const point = flip ? project(along, fixed) : project(fixed, along);
          if (previous) {
            const distance = Math.hypot(fixed, along - end / 24);
            const fade = Math.max(0, Math.min(1, (1 - distance) / .43));
            const visibility = Math.max(0, Math.min(1, (reveal * 1.15 - distance) / .15));
            if (visibility > 0) {
              ctx.strokeStyle = 'rgba(103,137,190,' + (.72 * fade * fade * visibility) + ')';
              ctx.beginPath(); ctx.moveTo(...previous); ctx.lineTo(...point); ctx.stroke();
            }
          }
          previous = point;
        }
      }
    }
    if (joining) {
      const growth = Math.max(0, Math.min(1, (joinTime - 1420) / 700));
      const fade = Math.max(0, Math.min(1, (2800 - joinTime) / 380));
      ctx.save();
      ctx.globalAlpha = playing && !reduced.matches ? fade : 1;
      const points = atlasLinks.map(([x, y]) => project(x * (1.55 - .55 * growth), y * (1.55 - .55 * growth)));
      ctx.strokeStyle = 'rgba(103,137,190,.84)'; ctx.lineWidth = 1.15;
      if (growth >= 1) for (const point of points) {
        ctx.beginPath(); ctx.moveTo(...point); ctx.lineTo(atlasX, atlasY); ctx.stroke();
      }
      if (growth > 0) for (const point of points) dot(...point, '#ffffff', 2.4, 7);
      if (growth >= 1) dot(atlasX, atlasY, '#eb4425', 5, 15);
      ctx.restore();
    }
    if (scanning) {
      ctx.save();
      ctx.translate(radX, radY); ctx.scale(1, tilt);
      const outer = (wave + .14) * radius;
      const inner = Math.max(0, (wave - .17) * radius);
      const glow = ctx.createRadialGradient(0, 0, inner, 0, 0, outer);
      const opacity = moving ? Math.max(0, 1 - wave / 1.45) ** 1.2 : .55;
      glow.addColorStop(0, 'rgba(235,68,37,0)');
      glow.addColorStop(.46, 'rgba(235,68,37,' + opacity * .78 + ')');
      glow.addColorStop(1, 'rgba(235,68,37,0)');
      ctx.fillStyle = glow;
      ctx.fillRect(-outer, -outer, outer * 2, outer * 2);
      ctx.restore();
    }

    if (nearest) strokeFlow(nearest.path, signalOrange);
    if (index >= 2) for (const [n, point] of radarData.entries()) {
      if (index === 3 && !point.selected) continue;
      const [x, y] = project(Math.cos(point.direction) * point.distance, Math.sin(point.direction) * point.distance);
      const swept = scanning && Math.abs(wave - point.distance) < .10;
      const selected = point.selected && (index === 3 || scanning && wave >= point.distance);
      if (selected && index === 3 && !showEvidence) {
        const t = Math.max(0, Math.min(1, (elapsed - n * 24) / 1700));
        if (t < .25) {
          const merge = 1 - (1 - t / .25) ** 2;
          dot(x + (radX - x) * merge, y + (radY - y) * merge, '#ffff00', 3.2, 15);
        } else {
          dot(...curve(radX, radY, reportX, reportY, (t - .25) / .75), '#ffff00', 3.2, 15);
        }
      } else {
        dot(x, y, selected ? '#ffff00' : swept ? '#ffffff' : 'rgba(255,255,255,.77)',
          selected || swept ? 2.85 : 1.55, selected || swept ? 12 : 0);
      }
    }
  }

  function measure() {
    ({ width, height } = stage.getBoundingClientRect());
    if (!ctx || !width || !height) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0); draw();
  }
  function tick(now) {
    frame = undefined;
    const delta = lastFrame == null ? 0 : now - lastFrame;
    if (lastFrame == null || delta >= 32) {
      lastFrame = now;
      elapsed += Math.min(delta, 100);
      if (tracing && elapsed >= 1500) { tracing = false; elapsed = 0; }
      if (playing && elapsed >= (complete ? 4000 : 2800)) {
        elapsed = 0;
        exploring = showEvidence = tracing = false;
        index = (index + 1) % stages.length;
        complete = index === stages.length - 1;
        reflect();
      }
      draw();
    }
    syncPlayback();
  }
  function syncPlayback() {
    if ((playing || tracing) && visible && !document.hidden && !signal.aborted) {
      frame ??= requestAnimationFrame(tick);
    } else {
      if (frame != null) cancelAnimationFrame(frame);
      frame = lastFrame = undefined;
    }
  }
  const resize = new ResizeObserver(measure);
  const intersection = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) stage.dataset.revealed = 'true';
    syncPlayback();
  });
  resize.observe(stage); intersection.observe(stage);
  document.addEventListener('visibilitychange', syncPlayback, { signal });
  reduced.addEventListener('change', () => {
    if (reduced.matches && !caseReady) { caseReady = true; renderPreview(); }
    playing = !reduced.matches;
    if (!playing) tracing = false;
    reflect(); syncPlayback(); draw();
  }, { signal });
  compact.addEventListener('change', () => {
    if (compact.matches && !caseReady) { caseReady = true; renderPreview(); }
  }, { signal });
  signal.addEventListener('abort', () => { resize.disconnect(); intersection.disconnect(); syncPlayback(); }, { once: true });
  updateCase();
  reflect();

  return node('section', 'about-workflow-section',
    node('div', 'about-flow', node('h1', '', '发现重要变化，把依据交给研究员'),
      caseSelector, reportPreview, systemsMap, stage, note, details, staticSteps, sourceDirectory));
}
