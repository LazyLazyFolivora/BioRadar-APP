import { createDailyApi } from './daily-api.mjs';
import { mountWorkbench } from './workbench.mjs?v=20261220-portal';
import { cardEvidenceIds, collectIssues, organizeReport, periodBounds, reportPeriods, summarizeReport } from './report-periods.mjs';
import { createReportWizard } from './report-wizard.mjs?v=20261220-portal';

const params = new URLSearchParams(location.search);
const demo = params.get('demo') === '1' ||
  document.querySelector('meta[name="bioradar-hosted-preview"]')?.content === '1';
let api = demo ? (await import('./daily-fixture.mjs')).fixtureApi : null;
const daily = document.querySelector('#daily');
const meta = document.querySelector('#issue-meta');
const archive = document.querySelector('#archive');
const reportModes = document.querySelector('#report-modes');
const reportHistory = document.querySelector('#report-history');
const reportHistoryLabel = reportHistory.closest('details').querySelector('summary');
const reportWizard = createReportWizard(document.querySelector('#report-wizard'), document.querySelector('#page-app .ctx'));
const compactHistory = window.matchMedia('(max-width: 800px)');
function syncHistoryRail() { reportHistory.closest('details').open = !compactHistory.matches; }
compactHistory.addEventListener('change', syncHistoryRail);
syncHistoryRail();

const historyExpansion = new Map();
const modeLabels = new Map([['week', '周报'], ['month', '月报'], ['journal', '智库月报']]);
const drawer = document.querySelector('#drawer');
const drawerTitle = document.querySelector('#drawerTitle');
const drawerBody = document.querySelector('#drawerBody');
const drawerFoot = document.querySelector('#drawerFoot');
const briefingStatus = {
  partial_coverage: '覆盖不全', unresolved: '对象没认准', ambiguous: '多个候选'
};
const storageKey = 'bioradar.daily.favorites' + (demo ? '.demo' : '');
const referenceKey = storageKey + '.issues';
let dates = [];
let selected = '';
let mode = modeLabels.has(params.get('period')) ? params.get('period') : 'week';
let issueIndexLoading = false;
let issueIndexError;
let pdfUrl;
let journalRequest;
let loadingIssue;
let loadingEvidence;
let favorites = readFavorites();
let favoriteReferences = {};
try { favoriteReferences = JSON.parse(localStorage.getItem(referenceKey)) ?? {}; } catch { /* session only */ }

function node(tag, classes = '', ...children) {
  const element = document.createElement(tag);
  element.className = classes;
  element.append(...children.filter(child => child != null && child !== false));
  return element;
}

function button(text, classes, action) {
  const element = node('button', classes, text);
  element.type = 'button';
  element.addEventListener('click', action);
  return element;
}

function message(text, retry) {
  const box = node('div', 'callout', node('p', '', text));
  box.setAttribute('role', 'status');
  if (retry) box.append(button('重试', 'btn', retry));
  return box;
}

function coverage(envelope) {
  const label = briefingStatus[envelope.status];
  return label || envelope.coverageStatement
    ? message([label, envelope.coverageStatement].filter(Boolean).join(' · ')) : null;
}

function readFavorites() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    return new Set(Array.isArray(saved) ? saved : []);
  } catch { return new Set(); }
}

function refreshBookmarks(id) {
  try {
    localStorage.setItem(storageKey, JSON.stringify([...favorites]));
    localStorage.setItem(referenceKey, JSON.stringify(favoriteReferences));
  } catch { /* session only */ }
  for (const mark of daily.querySelectorAll('[data-bookmark]')) {
    if (mark.dataset.bookmark === id) reflectBookmark(mark, id);
  }
}

function removeDailyFavorite(id) {
  favorites.delete(id);
  delete favoriteReferences[id];
  refreshBookmarks(id);
}

function bookmark(card, issueDate) {
  const { id } = card;
  const element = button('', 'bookmark', () => {
    if (favorites.has(id)) removeDailyFavorite(id);
    else {
      favorites.add(id);
      favoriteReferences[id] = { title: card.title, date: issueDate };
      refreshBookmarks(id);
    }
  });
  element.dataset.bookmark = id;
  element.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5h8v11l-4-2.8-4 2.8z"/></svg>';
  reflectBookmark(element, id);
  return element;
}

function reflectBookmark(element, id) {
  const saved = favorites.has(id);
  element.setAttribute('aria-pressed', String(saved));
  element.setAttribute('aria-label', saved ? '取消收藏' : '收藏情报');
}

function badges(card) {
  const state = { passed: ['ok', 'BioCheck 已核'], pending: ['pending', '待核验'], flagged: ['flagged', '差异提醒'] };
  const check = state[card.biocheck];
  return [
    card.nature && node('span', 'tag ' + (card.nature === '事实' ? 'tag--ok' : 'tag--warn tag--dash'), card.nature),
    check && node('span', 'feed__bc ' + check[0], check[1]),
    card.tier && node('span', 'tag tag--info', card.tier),
    card.signal && node('span', 'sigchip', card.signal)
  ].filter(Boolean);
}

function asDate(date) { return new Date(date + 'T00:00:00Z'); }

function reportCoverDate(period) {
  const withWeekday = value => value + ' · 星期' + '日一二三四五六'[asDate(value).getUTCDay()];
  return withWeekday(period.start) + ' 至 ' + withWeekday(period.end);
}

function sourceLine(card) {
  return [card.source, card.eventDate, card.objectId].filter(Boolean).join(' · ');
}

function reportIntro(fields, issue, period) {
  const summary = summarizeReport(fields, issue);
  const metrics = [[summary.total, '条收录资讯'], [summary.withEvidence + ' / ' + summary.total, '有原件引用'],
    [period.loaded, '个收录日']];
  const stats = node('ul', 'report-stats', ...metrics.map(([value, label]) =>
    node('li', '', node('strong', '', value), node('span', '', label))));
  stats.setAttribute('aria-label', '本期统计');
  const guide = node('section', 'report-guide', node('h3', '', '本期导读'));
  if (summary.highlights.length) {
    guide.append(node('ul', '', ...summary.highlights.map(card =>
      node('li', '', button(card.title, 'report-card-title', () => openCard(card))))));
  } else guide.append(node('p', '', '本期暂无可概括的资讯。'));
  return [stats, guide];
}

function renderIssue(envelope, period) {
  const issue = envelope.issue;
  const notice = coverage(envelope);
  if (!issue) {
    daily.replaceChildren(notice ?? message('本期暂无可展示内容。'));
    return;
  }
  const { fields, uncategorized } = organizeReport(issue.sections);
  const cards = fields.flatMap(field => field.cards);
  for (const card of cards) {
    if (favorites.has(card.id) && !favoriteReferences[card.id]) {
      favoriteReferences[card.id] = { title: card.title, date: card.issueDate ?? issue.date };
      refreshBookmarks(card.id);
    }
  }
  const page = document.createDocumentFragment();
  meta.replaceChildren('已收录 ' + period.loaded + ' 个数据日');
  const coverCredit = linkToSource('NIH NCATS / Daniel Soñé',
    'https://commons.wikimedia.org/wiki/File:Biology_Lab_Equipment_(46805967884).jpg');
  coverCredit.className = 'report-photo-credit';
  const image = node('img');
  image.src = './report-lab-blue.webp';
  image.alt = '';
  page.append(node('header', 'card report-cover report-glass',
    node('div', 'report-cover-content',
      node('h2', '', node('span', 'report-cover-cycle', mode === 'week' ? '周度' : '月度'), '洞察报告'),
      node('p', 'report-cover-date', reportCoverDate(period)),
      ...reportIntro(fields, issue, period)),
    node('figure', 'report-photo', image,
      node('figcaption', 'report-cover-credit', '生物医药研发示意图 · ', coverCredit))));
  if (notice) page.append(notice);
  const panels = new Map();
  const references = new Map();
  for (const field of fields) {
    const id = 'report-section-' + field.key;
    const section = node('section', 'report-field', node('header', 'report-field-heading',
      node('h2', '', field.label), node('span', 'prov', field.cards.length + ' 条')));
    section.id = id;
    section.tabIndex = -1;
    for (const card of field.cards) {
      const open = () => openCard(card);
      const evidenceRefs = cardEvidenceIds(card);
      const citations = [...evidenceRefs].map(id => {
        if (!references.has(id)) references.set(id, { card, number: references.size + 1 });
        const { number } = references.get(id);
        const link = button('[' + number + ']', 'askcite', () => openEvidence(id, card));
        link.setAttribute('aria-label', '查看参考文献 ' + number);
        return link;
      });
      const firstNumber = evidenceRefs.size ? references.get([...evidenceRefs][0]).number : null;
      const row = node('section', 'report-passage',
        node('div', 'report-card-top', node('h3', '', card.title), bookmark(card, card.issueDate ?? issue.date)),
        card.summary && node('p', 'report-analysis', card.summary, ...citations),
        node('p', 'prov', sourceLine(card), card.issueDate ? ' · 收录 ' + card.issueDate : '',
          ...(card.summary ? [] : citations)),
        button(firstNumber != null ? '[' + firstNumber + ']' : '查看证据', 'report-card-title', open));
      section.append(row);
    }
    if (!field.cards.length) section.append(node('p', 'report-empty prov', '本期暂无收录'));
    panels.set(field.key, section);
  }
  const manuscript = reportWizard.mount(panels);
  if (references.size) manuscript.append(node('section', 'report-references', node('h2', '', '参考文献与原件'),
    node('ol', '', ...[...references].map(([id, { card }]) => node('li', '',
      button(card.title, 'report-card-title', () => openEvidence(id, card)),
      node('span', 'prov', [sourceLine(card), id].filter(Boolean).join(' · ')))))));
  page.append(manuscript);
  if (uncategorized.length) page.append(node('p', 'prov', '另有 ' + uncategorized.length + ' 条待归入上述领域。'));
  if (demo) page.append(node('p', 'prov', '联调样例 · 来源于业务截图和移动端离线材料，期次与证据编号仅用于演示。'));
  daily.replaceChildren(page);
}

async function selectIssue(date, force = false) {
  if (!date || !dates.includes(date) || (!force && selected === date)) return;
  selected = date;
  updateReportHistory();
  reportWizard.clear();
  const url = new URL(location.href);
  url.searchParams.set('date', date);
  if (url.searchParams.has('period')) url.searchParams.set('period', mode);
  history.replaceState(history.state, '', url);
  loadingIssue?.abort();
  const task = loadingIssue = new AbortController();
  meta.replaceChildren();
  daily.replaceChildren(message('正在汇集本期资讯…'));
  try {
    await loadPeriod(date, task);
  } catch (error) {
    if (!task.signal.aborted) daily.replaceChildren(message(error.message, () => selectIssue(date, true)));
  }
}

function periodLabel(period) {
  return mode === 'month' ? period.start.slice(0, 7) : period.start + ' 至 ' + period.end;
}

function historyPeriodLabel(period) {
  if (mode !== 'week') return periodLabel(period);
  const [, startMonth, startDay] = period.start.split('-').map(Number);
  const [, endMonth, endDay] = period.end.split('-').map(Number);
  return `${startMonth}-${startDay}~${endMonth}-${endDay}`;
}

function requestedIssueDate() {
  const date = new URLSearchParams(location.search).get('date');
  if (dates.includes(date)) return date;
  if (date && /^\d{4}-\d{2}-\d{2}$/.test(date)) {
    const parsed = asDate(date);
    if (!Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === date) {
      const [start, end] = periodBounds(date, mode);
      const inPeriod = dates.findLast(issue => issue >= start && issue <= end);
      if (inPeriod) return inPeriod;
    }
  }
  return dates.at(-1);
}

function updateReportHistory() {
  const activeAnchor = reportHistory.contains(document.activeElement) ? document.activeElement.dataset.period : '';
  for (const group of reportHistory.querySelectorAll('details[data-month]')) {
    historyExpansion.set(group.dataset.mode + ':' + group.dataset.month, group.open);
  }
  if (mode === 'journal' || !dates.length) {
    reportHistory.replaceChildren(node('p', 'prov', mode === 'journal' ? '暂无已发布月刊' : '暂无往期数据'));
    return;
  }
  const months = new Map();
  for (const period of reportPeriods(dates, mode).reverse()) {
    const month = period.start.slice(0, mode === 'month' ? 4 : 7);
    if (!months.has(month)) months.set(month, []);
    months.get(month).push(period);
  }
  const activeDate = selected || requestedIssueDate();
  reportHistory.replaceChildren(...[...months].map(([month, periods]) => {
    const [year, monthNumber] = month.split('-');
    const current = periods.some(period => period.dates.includes(activeDate));
    const group = node('details', 'report-history-group',
      node('summary', 'report-history-month', node('span', '', monthNumber ? year + ' 年 ' + Number(monthNumber) + ' 月' : year + ' 年'),
        node('span', 'report-history-count', periods.length + ' 期')),
      node('div', 'report-history-issues', ...periods.map(period => {
        const control = button(historyPeriodLabel(period), 'report-nav-item',
          () => selectIssue(period.dates.at(-1), true));
        control.dataset.period = period.start;
        if (mode === 'week') control.setAttribute('aria-label', periodLabel(period));
        if (period.dates.includes(selected)) control.setAttribute('aria-current', 'date');
        return control;
      })));
    group.dataset.month = month;
    group.dataset.mode = mode;
    group.open = historyExpansion.get(mode + ':' + month) ?? current;
    return group;
  }));
  if (activeAnchor) reportHistory.querySelector('[data-period="' + activeAnchor + '"]')?.focus({ preventScroll: true });
}

function periodBar(period, count) {
  const groups = reportPeriods(dates, mode);
  const index = groups.findIndex(group => group.start === period.start);
  const step = (offset, label, caption) => {
    const destination = groups[index + offset];
    const control = button(label, 'dbar__nav', () => selectIssue(destination.dates.at(-1)));
    control.disabled = !destination;
    control.setAttribute('aria-label', caption);
    return control;
  };
  return node('div', 'dbar report-period', step(-1, '←', '上一期汇总'), step(1, '→', '下一期汇总'),
    node('div', '', node('b', '', mode === 'week' ? '周度汇总' : '月度汇总'),
      node('div', 'w', periodLabel(period))),
    node('div', 'cnt', period.loaded + '/' + period.dates.length + ' 个收录日 · ' + count + ' 条'));
}

async function loadPeriod(date, task) {
  const [start] = periodBounds(date, mode);
  const period = reportPeriods(dates, mode).find(item => item.start === start);
  const loaded = [];
  let incomplete = false;
  for (let index = 0; index < period.dates.length && !task.signal.aborted; index += 5) {
    const requests = period.dates.slice(index, index + 5).map(key => api.issue(key, task.signal));
    for (const result of await Promise.allSettled(requests)) {
      if (result.status === 'fulfilled' && result.value.issue) {
        loaded.push(result.value.issue);
        incomplete ||= result.value.status !== 'normal';
      } else incomplete = true;
    }
  }
  if (task.signal.aborted) return;
  if (!loaded.length) {
    daily.replaceChildren(periodBar({ ...period, loaded: 0 }, 0),
      message('本期的收录资讯暂时无法读取。', () => selectIssue(date, true)));
    return;
  }
  const envelope = { status: incomplete ? 'partial_coverage' : 'normal',
    coverageStatement: incomplete ? '部分收录日或条目覆盖有限，本期展示已成功读取的内容。' : '',
    issue: { date, sections: collectIssues(loaded) } };
  renderIssue(envelope, { ...period, loaded: loaded.length });
}

function clearPdfPreview() {
  if (pdfUrl) URL.revokeObjectURL(pdfUrl);
  pdfUrl = undefined;
}

async function renderJournal() {
  archive.disabled = true;
  meta.replaceChildren();
  journalRequest?.abort();
  const indexRequest = journalRequest = new AbortController();
  daily.replaceChildren(message('正在读取智库月报目录…'));
  const title = node('h2', '', '智库月报');
  const period = node('p', 'report-journal-period');
  const actions = node('div', 'report-journal-actions');
  const viewer = node('div', 'report-journal-viewer');
  const readerPanel = node('section', 'card report-journal',
    node('header', 'report-journal-header', node('div', '', period, title), actions), viewer);
  async function open(issue) {
    journalRequest?.abort();
    const task = journalRequest = new AbortController();
    clearPdfPreview();
    for (const entry of reportHistory.querySelectorAll('[data-journal]')) {
      if (entry.dataset.journal === issue.id) entry.setAttribute('aria-current', 'date');
      else entry.removeAttribute('aria-current');
    }
    const url = new URL(location.href);
    url.searchParams.set('journal', issue.id);
    history.replaceState(history.state, '', url);
    const [year, month] = issue.month.split('-');
    title.textContent = issue.title;
    period.textContent = year + ' 年 ' + Number(month) + ' 月';
    actions.replaceChildren();
    viewer.replaceChildren(message('正在加载月刊 PDF…'));
    viewer.setAttribute('aria-busy', 'true');
    if (!readerPanel.isConnected) daily.replaceChildren(readerPanel);
    try {
      const pdf = await api.journalPdf(issue.id, task.signal);
      if (task.signal.aborted) return;
      pdfUrl = URL.createObjectURL(pdf);
      const reader = node('iframe', 'report-pdf-reader');
      reader.title = issue.title + ' PDF 阅读器'; reader.src = pdfUrl;
      const link = node('a', 'btn', '在新标签页打开 PDF');
      link.href = pdfUrl; link.target = '_blank'; link.rel = 'noopener noreferrer';
      const download = node('a', 'btn', '下载 PDF');
      download.href = pdfUrl;
      download.download = issue.id + '.pdf';
      actions.replaceChildren(link, download);
      viewer.replaceChildren(reader);
    } catch (error) {
      if (!task.signal.aborted) viewer.replaceChildren(message(error.message, () => open(issue)));
    } finally {
      if (!task.signal.aborted) viewer.setAttribute('aria-busy', 'false');
    }
  }
  try {
    const envelope = await api.journals(indexRequest.signal);
    if (indexRequest.signal.aborted) return;
    const issues = [...envelope.issues].sort((a, b) => b.month.localeCompare(a.month));
    if (!issues.length) {
      daily.replaceChildren(node('section', 'card report-journal', node('h2', '', '智库月报'),
        coverage(envelope) ?? node('p', '', '尚无已发布月刊。')));
      return;
    }
    reportHistory.replaceChildren(...issues.map(issue => {
      const entry = button(issue.month + ' · ' + issue.title, 'report-nav-item', () => open(issue));
      entry.dataset.journal = issue.id;
      return entry;
    }));
    const requested = new URLSearchParams(location.search).get('journal');
    await open(issues.find(issue => issue.id === requested) ?? issues[0]);
  } catch (error) {
    if (!indexRequest.signal.aborted) daily.replaceChildren(message(error.status === 404
      ? '当前网关未找到智库月报目录接口。' : error.message, renderJournal));
  }
}

function renderReportModes() {
  reportModes.style.setProperty('--report-slide', [...modeLabels.keys()].indexOf(mode) * 100 + '%');
  reportModes.replaceChildren(...[...modeLabels].map(([key, label]) => {
    const control = button(label, 'report-mode', () => {
      if (mode === key) return;
      loadingIssue?.abort();
      journalRequest?.abort();
      clearPdfPreview();
      mode = key;
      const url = new URL(location.href);
      url.searchParams.set('period', mode);
      history.replaceState(history.state, '', url);
      refreshReport();
      reportModes.querySelector('[aria-pressed="true"]')?.focus();
    });
    control.setAttribute('aria-pressed', String(mode === key));
    return control;
  }));
}

async function refreshReport() {
  renderReportModes();
  const historyLabel = mode === 'journal' ? '往期月报' : '往期报告';
  reportHistoryLabel.textContent = historyLabel;
  reportHistory.setAttribute('aria-label', historyLabel);
  updateReportHistory();
  reportWizard.clear();
  archive.disabled = mode === 'journal' || !dates.length;
  if (mode === 'journal') { renderJournal(); return; }
  if (!dates.length) {
    meta.replaceChildren();
    daily.replaceChildren(issueIndexError ? message(issueIndexError, initialize) :
      message(issueIndexLoading ? '正在加载报告索引…' : '暂无已发布的洞察报告。'));
    return;
  }
  await selectIssue(requestedIssueDate(), true);
}

function showDrawer(title, ...content) {
  drawerTitle.textContent = title;
  drawerBody.replaceChildren(...content.filter(Boolean));
  drawerFoot.replaceChildren();
  drawer.scrollTop = 0;
  drawerBody.scrollTop = 0;
  if (!drawer.open) drawer.showModal();
  drawer.classList.add('in');
}

function linkToSource(text, href) {
  if (!href) return null;
  const url = new URL(href, location.href);
  if (!['http:', 'https:'].includes(url.protocol)) return null;
  const link = node('a', 'btn btn--accent', text);
  link.href = url.href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}

function detailList(title, labels) {
  return labels?.length ? node('section', 'evidence-section', node('h4', '', title),
    node('ul', '', ...labels.map(label => node('li', '', label)))) : null;
}

function openCard(card) {
  loadingEvidence?.abort();
  const changes = card.differences ?? [];
  const compare = node('section', 'evidence-section', node('h4', '', '版本对照'));
  if (changes.length) {
    const table = node('table', 'kvt evidence-diff', node('thead', '',
      node('tr', '', ...['字段', '上一版', '当前版'].map(text => node('th', '', text)))),
    node('tbody', '', ...changes.map(change => node('tr', '', node('th', '', change.field),
      node('td', '', change.before ?? '未提供'), node('td', '', change.after ?? '未提供')))));
    compare.append(table);
  } else compare.append(node('p', 'prov', '该卡目前没有逐字段差异明细。'));
  const references = node('div', 'evidence-links');
  if (card.priorEvidenceId) references.append(button('查看上一版原件', 'btn', () => openEvidence(card.priorEvidenceId, card)));
  if (card.currentEvidenceId) references.append(button('查看当前版原件', 'btn', () => openEvidence(card.currentEvidenceId, card)));
  if (references.childElementCount) compare.append(references);

  const facts = card.facts?.length ? node('section', 'evidence-section', node('h4', '', '登记事实'),
    node('ul', '', ...card.facts.map(fact => node('li', '', fact.text,
      ...[...new Set(fact.evidenceIds ?? [])].map((id, index) =>
        button('依据 ' + (index + 1), 'askcite', () => openEvidence(id, card))))))) : null;
  showDrawer('证据卷宗 · 洞察报告', node('div', 'feed__meta', ...badges(card)),
    node('h4', 'evidence-title', card.title), node('p', 'daily-source', sourceLine(card)),
    card.summary && node('p', 'evidence-lead', card.summary),
    compare,
    card.reason && node('section', 'evidence-section', node('h4', '', '为什么值得看'), node('p', '', card.reason)),
    facts,
    card.context && node('section', 'evidence-section', node('h4', '', '解释与边界'), node('p', '', card.context)),
    detailList('证据缺口', card.gaps));
  if (card.currentEvidenceId) drawerFoot.append(button('原件入口 →', 'btn btn--accent', () => openEvidence(card.currentEvidenceId, card)));
  drawerFoot.append(button('关闭', 'btn', () => drawer.close()));
}

async function openEvidence(id, card) {
  loadingEvidence?.abort();
  const task = loadingEvidence = new AbortController();
  showDrawer('原件溯源', message('正在加载证据版本…'));
  const back = button('返回证据卷宗', 'btn', () => openCard(card));
  drawerFoot.append(back);
  try {
    const envelope = await api.evidence(id, task.signal);
    if (task.signal.aborted) return;
    const evidence = envelope.evidence;
    if (!evidence) {
      drawerBody.replaceChildren(coverage(envelope) ?? message('当前服务没有返回该版本的原件。'));
      return;
    }
    const details = [
      ['版本编号', demo ? evidence.label : evidence.id], ['披露时间', evidence.disclosedAt],
      ['采集时间', evidence.capturedAt], ['原文定位', evidence.locator], ['SHA-256', evidence.sha256]
    ].filter(([, value]) => value != null);
    drawerBody.replaceChildren(...[coverage(envelope), node('h4', 'evidence-title', evidence.label ?? evidence.id),
      evidence.excerpt && node('p', '', evidence.excerpt),
      node('table', 'kvt', node('tbody', '', ...details.map(([label, value]) =>
        node('tr', '', node('td', 'k', label), node('td', '', value)))))].filter(Boolean));
    const snapshot = linkToSource('打开存证版本 ↗', evidence.snapshotUrl);
    const original = linkToSource('打开官方来源 ↗', evidence.url);
    if (snapshot) drawerFoot.insertBefore(snapshot, back);
    if (original) drawerFoot.insertBefore(original, back);
    if (!snapshot) drawerBody.append(node('p', 'prov', '当前记录未提供独立的存证快照链接。'));
  } catch (error) {
    if (!task.signal.aborted) drawerBody.replaceChildren(message(error.message, () => openEvidence(id, card)));
  }
}

drawer.addEventListener('close', () => {
  drawer.classList.remove('in');
  loadingEvidence?.abort();
});
document.querySelector('#drawerClose').addEventListener('click', () => drawer.close());
let pressedBackdrop = false;
function isDrawerBackdrop(event) {
  if (event.target !== drawer) return false;
  const { left, right, top, bottom } = drawer.getBoundingClientRect();
  return event.clientX < left || event.clientX >= right || event.clientY < top || event.clientY >= bottom;
}
drawer.addEventListener('pointerdown', event => { pressedBackdrop = isDrawerBackdrop(event); });
drawer.addEventListener('click', event => {
  if (pressedBackdrop && isDrawerBackdrop(event)) drawer.close();
  pressedBackdrop = false;
});
archive.addEventListener('click', () => {
  const groups = reportPeriods(dates, mode);
  const list = node('div', 'archive-list', ...groups.reverse().map(period =>
    button(periodLabel(period) +
      (period.dates.includes(selected) ? ' · 当前期' : ''), 'btn', () => {
      drawer.close();
      selectIssue(period.dates.at(-1), true);
    })));
  showDrawer('往期报告', list);
});
daily.tabIndex = -1;

async function initialize() {
  issueIndexLoading = true;
  issueIndexError = undefined;
  refreshReport();
  try {
    const envelope = await api.issues();
    dates = [...new Set(envelope.issues.map(item => item.date).filter(date =>
      /^\d{4}-\d{2}-\d{2}$/.test(date) && !Number.isNaN(asDate(date).getTime())))].sort();
    if (!dates.length) issueIndexError = envelope.coverageStatement;
  } catch (error) {
    issueIndexError = error.message;
  } finally {
    issueIndexLoading = false;
  }
  if (mode !== 'journal') await refreshReport();
}

function getDailyFavorites() {
  return [...favorites].flatMap(id => {
    const ref = favoriteReferences[id];
    if (!ref) return [];
    return [{
      ...ref,
      remove: () => removeDailyFavorite(id),
      async open() {
        showDrawer('证据卷宗', message('正在加载收藏条目…'));
        const controller = new AbortController();
        drawer.addEventListener('close', () => controller.abort(), { once: true, signal: controller.signal });
        try {
          const { issue } = await api.issue(ref.date, controller.signal);
          const card = issue?.sections.flatMap(section => section.cards ?? []).find(item => item.id === id);
          if (!controller.signal.aborted && card) openCard(card);
          else if (!controller.signal.aborted) drawerBody.replaceChildren(message('该期日报已找不到这条收藏。'));
        } catch (error) {
          if (!controller.signal.aborted) drawerBody.replaceChildren(message(error.message));
        } finally { controller.abort(); }
      }
    }];
  });
}

mountWorkbench({ demo, node, button, message, showDrawer, drawer, drawerBody, drawerFoot, linkToSource,
  configureDaily: gateway => { api ??= createDailyApi(gateway); },
  startDaily: initialize, getDailyFavorites });
