import { createDailyApi } from './daily-api.mjs';
import { mountWorkbench } from './workbench.mjs?v=20261220-calendar';
import { cardEvidenceIds, collectIssues, organizeReport, periodBounds, reportPeriods, summarizeReport } from './report-periods.mjs?v=20261220-session';
import { createReportWizard } from './report-wizard.mjs?v=20261220-insights';

const params = new URLSearchParams(location.search);
const localPreview = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
const demo = localPreview && (params.get('demo') === '1' ||
  document.querySelector('meta[name="bioradar-hosted-preview"]')?.content === '1');
let api = demo ? (await import('./daily-fixture.mjs')).fixtureApi : null;
const daily = document.querySelector('#daily');
const reportModes = document.querySelector('#report-modes');
const reportHistory = document.querySelector('#report-history');
const reportHistoryLabel = reportHistory.closest('details').querySelector('summary');
const reportWizard = createReportWizard(document.querySelector('#report-wizard'), document.querySelector('#page-app .ctx'));
const compactHistory = window.matchMedia('(max-width: 900px)');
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
let storageKey;
let favorites = new Map();
let dates = [];
let selected = '';
let mode = 'week';
let indexTask;
let issueIndexLoading = false;
let issueIndexError;
let pdfUrl;
let journalRequest;
let journalIssues = [];
let loadingIssue;
let loadingEvidence;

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

function loadingStatus(text) {
  const status = node('div', 'loading-status', text);
  status.setAttribute('role', 'status');
  return status;
}

function message(text, retry) {
  const box = node('div', 'callout', node('p', '', text));
  box.setAttribute('role', 'status');
  if (retry) box.append(button('重试', 'btn', retry));
  return box;
}

function coverage(envelope, retry) {
  const label = briefingStatus[envelope.status];
  return label || envelope.coverageStatement
    ? message([label, envelope.coverageStatement].filter(Boolean).join(' · '), retry) : null;
}

function setDailyAccount(accountId) {
  // Earlier live keys have no owner. Never assign them to the next account on this browser.
  const scope = demo ? 'demo' : accountId ? 'user:' + encodeURIComponent(accountId) : null;
  const key = scope && 'bioradar.daily.favorites.' + scope + '.issues';
  if (key === storageKey) return;
  storageKey = key;
  favorites = new Map();
  if (!key) return;
  try {
    const records = JSON.parse(localStorage.getItem(key)) ?? {};
    favorites = new Map(Object.entries(records).filter(([, ref]) => ref?.date && ref.title));
  } catch { /* session only */ }
}

function refreshBookmarks(id) {
  try {
    if (storageKey) localStorage.setItem(storageKey, JSON.stringify(Object.fromEntries(favorites)));
  } catch { /* session only */ }
  for (const mark of daily.querySelectorAll('[data-bookmark]')) {
    if (mark.dataset.bookmark === id) reflectBookmark(mark, id);
  }
}

function removeDailyFavorite(id) {
  favorites.delete(id);
  refreshBookmarks(id);
}

function bookmark(card, issueDate) {
  const { id } = card;
  const element = button('', 'bookmark', () => {
    if (favorites.has(id)) removeDailyFavorite(id);
    else {
      favorites.set(id, { title: card.title, date: issueDate, issueDates: card.issueDates });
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

function sourceLine(card) {
  return [card.source, card.eventDate, card.objectId].filter(Boolean).join(' · ');
}

function emptyReport() {
  const browse = node('a', 'btn', '浏览资讯');
  browse.href = '#/app/pulse';
  return node('section', 'report-empty', node('span', 'report-empty-icon'),
    node('h2', '', '暂无' + modeLabels.get(mode)),
    node('p', '', '本期有公开快讯发布后，将自动汇总到这里。'), browse);
}

function reportIntro(fields, issue, period) {
  const summary = summarizeReport(fields, issue);
  const metrics = [[summary.total, '收录事件'], [summary.withEvidence, '可查来源'], [summary.coveredFields, '覆盖栏目']];
  const stats = node('ul', 'report-stats', ...metrics.map(([value, label]) =>
    node('li', '', node('strong', '', value.toLocaleString('zh-CN')), node('span', '', label))));
  stats.setAttribute('aria-label', '本期统计');
  const credit = linkToSource('NIH NCATS / Daniel Soñé', 'https://commons.wikimedia.org/wiki/File:Biology_Lab_Equipment_(46805967884).jpg');
  credit.className = 'report-photo-credit';
  const image = node('img');
  image.src = './report-lab-blue.webp';
  image.alt = '';
  const cover = node('header', 'report-cover',
    node('div', 'report-cover-content', node('h2', '', '生物医药' + modeLabels.get(mode)),
      node('p', 'report-cover-date', period.start.replaceAll('-', '.') + ' — ' + period.end.replaceAll('-', '.')), stats),
    node('figure', 'report-photo', image, node('figcaption', 'report-cover-credit', credit)));
  const guide = node('section', 'report-guide', node('h3', '', '本期导读'));
  guide.append(node('ul', '', ...summary.highlights.map(card => {
    const field = fields.find(item => item.cards.includes(card));
    const label = card.nature && card.nature !== '事实' ? field.label + ' · ' + card.nature : field.label;
    return node('li', '', node('span', 'report-domain', label),
      button(card.title, 'report-card-title', () => openCard(card)));
  })));
  return [cover, guide];
}

function reportPassage(card, issueDate, references, bibliography) {
  const citations = [...cardEvidenceIds(card)].map(id => {
    if (!references.has(id)) {
      references.set(id, references.size + 1);
      const source = card.references?.find(ref => ref.id === id)?.source ?? card.source;
      bibliography.append(node('li', '', button([source, card.title].filter(Boolean).join(' · '),
        'report-card-title', () => openEvidence(id, card))));
    }
    const number = references.get(id);
    const link = button('[' + number + ']', 'askcite', () => openEvidence(id, card));
    link.setAttribute('aria-label', '查看参考文献 ' + number);
    return link;
  });
  return node('section', 'report-passage',
    node('div', 'report-card-top', node('h3', '', button(card.title, 'report-card-title', () => openCard(card))),
      bookmark(card, issueDate)),
    card.summary && node('p', 'report-analysis', card.summary),
    node('div', 'report-byline', ...badges(card), node('span', '', [sourceLine(card), '收录于 ' + issueDate].filter(Boolean).join(' · ')),
      ...citations));
}

function renderIssue(envelope, period) {
  const issue = envelope.issue;
  const notice = coverage(envelope, () => selectIssue(issue.date, true));
  const { fields, uncategorized } = organizeReport(issue?.sections ?? []);
  if (!fields.length) {
    daily.replaceChildren(notice ?? emptyReport());
    return;
  }
  const page = document.createDocumentFragment();
  page.append(...reportIntro(fields, issue, period));
  if (notice) page.append(notice);
  const panels = new Map();
  const references = new Map();
  const bibliography = node('ol');
  const appendix = node('details', 'report-references', node('summary', '', '参考文献与原件'), bibliography);
  for (const field of fields) {
    const section = node('section', 'report-field', node('header', 'report-field-heading',
      node('h2', '', field.label), node('span', 'prov', field.cards.length + ' 条')));
    section.id = 'report-section-' + field.key;
    section.tabIndex = -1;
    let visible = 0;
    const more = button('', 'report-more', () => appendBatch(20));
    section.append(more);
    function appendBatch(size) {
      const batch = field.cards.slice(visible, visible + size);
      for (const card of batch) {
        const date = card.issueDate ?? issue.date;
        more.before(reportPassage(card, date, references, bibliography));
      }
      visible += batch.length;
      more.hidden = visible >= field.cards.length;
      more.textContent = '查看更多' + field.label + '资讯（剩余 ' + (field.cards.length - visible) + ' 条）';
      appendix.hidden = !references.size;
    }
    appendBatch(5);
    panels.set(field.key, section);
  }
  const manuscript = reportWizard.mount(panels, fields);
  manuscript.append(appendix);
  page.append(manuscript);
  if (uncategorized.length) page.append(node('p', 'prov', '另有 ' + uncategorized.length + ' 条待归入上述领域。'));
  if (demo) page.append(node('p', 'prov', '联调样例 · 来源于业务截图和移动端离线材料，期次与证据编号仅用于演示。'));
  daily.replaceChildren(page);
}

async function selectIssue(date, preserveUrl = false) {
  if (!date || !dates.includes(date) || location.hash !== '#/app/daily') return;
  selected = date;
  updateReportHistory();
  reportWizard.clear();
  if (!preserveUrl) {
    const url = new URL(location.href);
    if (date === dates.at(-1)) url.searchParams.delete('date');
    else url.searchParams.set('date', date);
    history.replaceState(history.state, '', url);
  }
  loadingIssue?.abort();
  const task = loadingIssue = new AbortController();
  daily.replaceChildren(loadingStatus('正在汇集本期资讯…'));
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
  return startMonth + '月' + startDay + '日 — ' + endMonth + '月' + endDay + '日';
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
  reportHistory.closest('aside').hidden = mode === 'journal' || !dates.length;
  if (mode === 'journal' || !dates.length) {
    reportHistory.replaceChildren();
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
          () => selectIssue(period.dates.at(-1)));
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

async function fetchIssues(days, signal) {
  const loaded = [];
  let incomplete = false;
  for (let index = 0; index < days.length && !signal.aborted; index += 5) {
    const requests = days.slice(index, index + 5).map(key => api.issue(key, signal));
    for (const result of await Promise.allSettled(requests)) {
      if (result.status === 'fulfilled' && result.value.issue) {
        loaded.push(result.value.issue);
        incomplete ||= result.value.status !== 'normal';
      } else incomplete = true;
    }
  }
  return { loaded, incomplete };
}

async function loadPeriod(date, task) {
  const [start] = periodBounds(date, mode);
  const period = reportPeriods(dates, mode).find(item => item.start === start);
  const { loaded, incomplete } = await fetchIssues(period.dates, task.signal);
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

function renderJournal() {
  if (!journalIssues.length) {
    daily.replaceChildren(loadingStatus('正在读取智库月报目录…'));
    return;
  }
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
    viewer.replaceChildren(loadingStatus('正在加载月刊 PDF…'));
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
  reportHistory.closest('aside').hidden = false;
  reportHistory.replaceChildren(...journalIssues.map(issue => {
    const entry = button(issue.month + ' · ' + issue.title, 'report-nav-item', () => open(issue));
    entry.dataset.journal = issue.id;
    return entry;
  }));
  const requested = new URLSearchParams(location.search).get('journal');
  open(journalIssues.find(issue => issue.id === requested) ?? journalIssues[0]);
}

async function loadJournalIndex(signal) {
  // The optional PDF catalog must not delay the weekly or monthly reader.
  const catalog = await api.journals(signal).catch(() => null);
  if (signal.aborted) return;
  journalIssues = (catalog?.issues ?? []).slice().sort((a, b) => b.month.localeCompare(a.month));
  if (mode !== 'journal') {
    if (journalIssues.length) renderReportModes();
    return;
  }
  if (!journalIssues.length) {
    mode = 'week';
    const url = new URL(location.href);
    url.searchParams.delete('journal');
    url.searchParams.delete('period');
    history.replaceState(history.state, '', url);
  }
  refreshReport();
}

function renderReportModes() {
  reportModes.style.setProperty('--report-slide', [...modeLabels.keys()].indexOf(mode) * 100 + '%');
  const modes = [...modeLabels].filter(([key]) => key !== 'journal' || journalIssues.length);
  reportModes.replaceChildren(...modes.map(([key, label]) => {
    const control = button(label, 'report-mode', () => {
      if (mode === key) return;
      loadingIssue?.abort();
      journalRequest?.abort();
      clearPdfPreview();
      mode = key;
      const url = new URL(location.href);
      url.searchParams.set('period', mode);
      if (mode !== 'journal') url.searchParams.delete('journal');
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
  if (mode === 'journal') { renderJournal(); return; }
  if (!dates.length) {
    daily.replaceChildren(issueIndexError ? message(issueIndexError, refreshIndex) :
      issueIndexLoading ? loadingStatus('正在加载报告索引…') : emptyReport());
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
  }
  const references = node('div', 'evidence-links');
  if (card.priorEvidenceId) references.append(button('查看上一版原件', 'btn', () => openEvidence(card.priorEvidenceId, card)));
  if (card.priorEvidenceId && card.currentEvidenceId) references.append(button('查看当前版原件', 'btn', () => openEvidence(card.currentEvidenceId, card)));
  if (references.childElementCount) compare.append(references);

  const facts = card.facts?.length ? node('section', 'evidence-section', node('h4', '', '登记事实'),
    node('ul', '', ...card.facts.map(fact => node('li', '', fact.text,
      ...[...new Set(fact.evidenceIds ?? [])].map((id, index) =>
        button('依据 ' + (index + 1), 'askcite', () => openEvidence(id, card))))))) : null;
  showDrawer('证据卷宗 · 洞察报告', node('div', 'feed__meta', ...badges(card)),
    node('h4', 'evidence-title', card.title), node('p', 'daily-source', sourceLine(card)),
    card.summary && node('p', 'evidence-lead', card.summary),
    (changes.length > 0 || !!card.priorEvidenceId) && compare,
    !!card.references?.length && node('section', 'evidence-section', node('h4', '', '信息来源'),
      node('div', 'evidence-links', ...card.references.map((ref, i) =>
        button('[' + (i + 1) + '] ' + ref.source, 'btn', () => openEvidence(ref.id, card))))),
    card.reason && node('section', 'evidence-section', node('h4', '', '为什么值得看'), node('p', '', card.reason)),
    facts,
    card.context && node('section', 'evidence-section', node('h4', '', '解释与边界'), node('p', '', card.context)),
    detailList('证据缺口', card.gaps));
  if (card.currentEvidenceId && !card.references?.length && !card.priorEvidenceId)
    drawerFoot.append(button('原件入口 →', 'btn btn--accent', () => openEvidence(card.currentEvidenceId, card)));
  drawerFoot.append(button('关闭', 'btn', () => drawer.close()));
}

async function openEvidence(id, card) {
  loadingEvidence?.abort();
  const task = loadingEvidence = new AbortController();
  showDrawer('原件溯源', loadingStatus('正在加载证据版本…'));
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
      ['版本编号', id.startsWith('brief-') ? evidence.versionId : demo ? evidence.label : evidence.id], ['披露时间', evidence.disclosedAt],
      ['采集时间', evidence.capturedAt], ['原文定位', evidence.locator], ['SHA-256', evidence.sha256]
    ].filter(([, value]) => value != null);
    drawerBody.replaceChildren(...[coverage(envelope), node('h4', 'evidence-title', evidence.label ?? evidence.id),
      evidence.excerpt && node('p', '', evidence.excerpt),
      node('table', 'kvt', node('tbody', '', ...details.map(([label, value]) =>
        node('tr', '', node('td', 'k', label), node('td', '', value)))))].filter(Boolean));
    const snapshot = linkToSource('打开存证版本 ↗', evidence.snapshotUrl);
    const original = linkToSource('打开原始来源 ↗', evidence.url);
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
daily.tabIndex = -1;

async function refreshIndex() {
  indexTask?.abort();
  loadingIssue?.abort();
  const task = indexTask = new AbortController();
  dates = [];
  selected = '';
  issueIndexLoading = true;
  issueIndexError = undefined;
  refreshReport();
  try {
    const envelope = await api.issues(task.signal);
    if (task.signal.aborted) return;
    dates = [...new Set(envelope.issues.map(item => item.date).filter(date =>
      /^\d{4}-\d{2}-\d{2}$/.test(date) && !Number.isNaN(asDate(date).getTime())))].sort();
    if (!dates.length) issueIndexError = envelope.coverageStatement;
  } catch (error) {
    if (task.signal.aborted) return;
    issueIndexError = error.message;
  }
  issueIndexLoading = false;
  if (mode !== 'journal') await refreshReport();
}

function startDaily(signal) {
  journalIssues = [];
  const requested = new URLSearchParams(location.search).get('period');
  mode = modeLabels.has(requested) ? requested : 'week';
  historyExpansion.clear();
  const calendar = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai' });
  let indexedDay = calendar.format(Date.now());
  function checkDay() {
    if (document.hidden || mode === 'journal' || signal.aborted) return;
    const today = calendar.format(Date.now());
    if (today === indexedDay) return;
    indexedDay = today;
    refreshIndex();
  }
  const timer = setInterval(checkDay, 60000);
  document.addEventListener('visibilitychange', checkDay, { signal });
  signal.addEventListener('abort', () => {
    clearInterval(timer);
    indexTask?.abort();
    loadingIssue?.abort();
    journalRequest?.abort();
    clearPdfPreview();
    reportWizard.clear();
    daily.replaceChildren();
    reportHistory.replaceChildren();
  }, { once: true });
  loadJournalIndex(signal);
  refreshIndex();
}

async function openDailyFavorite(id, ref) {
  showDrawer('证据卷宗', loadingStatus('正在加载收藏条目…'));
  const controller = new AbortController();
  drawer.addEventListener('close', () => controller.abort(), { once: true, signal: controller.signal });
  const retry = () => openDailyFavorite(id, ref);
  try {
    const days = ref.issueDates?.length ? ref.issueDates : [ref.date];
    const { loaded, incomplete } = await fetchIssues(days, controller.signal);
    if (controller.signal.aborted || favorites.get(id) !== ref) return;
    const card = collectIssues(loaded).flatMap(section => section.cards).find(item => item.id === id);
    if (card) openCard(card);
    else drawerBody.replaceChildren();
    if (incomplete) drawerBody.prepend(message('部分收录日暂时无法读取，来源可能不全。', retry));
    else if (!card) drawerBody.append(message('该期报告已找不到这条收藏。'));
  } catch (error) {
    if (!controller.signal.aborted) drawerBody.replaceChildren(message(error.message, retry));
  } finally { controller.abort(); }
}

function getDailyFavorites() {
  return [...favorites].map(([id, ref]) => ({
    ...ref,
    remove: () => removeDailyFavorite(id),
    open: () => openDailyFavorite(id, ref)
  }));
}

mountWorkbench({ demo, node, button, message, loadingStatus, showDrawer, drawer, drawerBody, drawerFoot, linkToSource,
  configureDaily: gateway => { api ??= createDailyApi(gateway); },
  startDaily, setDailyAccount, getDailyFavorites });
