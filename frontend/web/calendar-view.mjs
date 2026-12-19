const types = [['', '全部'], ['js', '江苏动态'], ['reg', '监管'], ['patent', '专利'],
  ['trial', '临床'], ['tcm', '中药'], ['watched', '已关注']];
const formatDay = date => Number(date.slice(5, 7)) + ' 月 ' + Number(date.slice(8, 10)) + ' 日';
const sourceLabels = new Map([
  ['cde_gs', '药审中心公示'], ['fda_orangebook_files', 'FDA 橙皮书'],
  ['cde_ftjpz', '药审中心'], ['cde_ctr', '临床试验登记']
]);

export async function calendarView({ state, fixture, gateway, watched, storeWatch, signal,
  node, action, button, tag, text, tabs, message, availability, offlineNote, notConnected, openProvenance, reload }) {
  const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai',
    year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const todayMonth = today.slice(0, 7);
  const month = state.month ??= fixture?.month ?? todayMonth;
  if (!fixture && !gateway.connected) return [notConnected()];
  const response = fixture ? { data: fixture } : await gateway.request('calendar', {
    params: { month, type: 'all', include_follows: true }, signal
  });
  const { synced_at: synced, earliest_month: earliest, milestones } = response.data ?? {};
  const items = (milestones ?? []).filter(item => typeof item.date === 'string' && item.date.startsWith(month))
    .sort((a, b) => a.date.localeCompare(b.date));
  const followed = fixture ? watched : new Set(items.filter(item => item.is_reminded).map(item => item.milestone_id));
  const pendingFollows = new Set();
  const monthStart = new Date(month + '-01T00:00:00Z');
  const startWeekday = (monthStart.getUTCDay() + 6) % 7;
  const [year, number] = month.split('-').map(Number);
  const daysInMonth = new Date(Date.UTC(year, number, 0)).getUTCDate();
  const monthLabel = year + ' 年 ' + number + ' 月';

  function selectDay(date) {
    state.day = date;
    render();
  }
  function moveTo(value, day, control) {
    if (month === value) return selectDay(day);
    state.month = value;
    state.day = day;
    return reload(control);
  }
  function move(offset, control) {
    const date = new Date(monthStart);
    date.setUTCMonth(date.getUTCMonth() + offset);
    return moveTo(date.toISOString().slice(0, 7), '', control);
  }
  const previous = action('‹', () => move(-1, 'previous'));
  previous.setAttribute('aria-label', '上个月');
  previous.dataset.calendarNav = 'previous';
  previous.disabled = Boolean(earliest && month <= earliest);
  const next = action('›', () => move(1, 'next'));
  next.setAttribute('aria-label', '下个月');
  next.dataset.calendarNav = 'next';
  const todayButton = action('回到今天', () => moveTo(todayMonth, today, 'today'));
  todayButton.dataset.calendarNav = 'today';
  const monthTitle = node('h2', 'calendar-month-title', monthLabel);
  monthTitle.tabIndex = -1;
  const freshness = synced && text('最近同步 · ' + new Date(synced).toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai', hour12: false
  }), 'calendar-sync');
  const filters = tabs(types, state.type, value => {
    state.type = value;
    types.forEach(([key], index) => filters.children[index].setAttribute('aria-pressed', String(key === value)));
    render();
  }, 'calendar-filters');
  const monthButton = action('本月全部', () => selectDay(''));
  const agendaTitle = node('h2');
  agendaTitle.tabIndex = -1;
  const summary = node('span', 'calendar-summary');
  summary.setAttribute('role', 'status');
  summary.setAttribute('aria-atomic', 'true');
  const agenda = node('div', 'calendar-agenda-list');
  const cells = Array.from({ length: daysInMonth }, (_, index) => {
    const date = month + '-' + String(index + 1).padStart(2, '0');
    const count = node('span', 'calendar-day-count');
    const cell = button(String(index + 1), 'calendar-day', () => selectDay(date));
    if (date === today) cell.setAttribute('aria-current', 'date');
    cell.append(count);
    return { date, cell, count };
  });
  const grid = node('div', 'calendar-grid',
    ...[...'一二三四五六日'].map(label => node('span', 'calendar-weekday', label)),
    ...Array.from({ length: startWeekday }, () => node('span')),
    ...cells.map(({ cell }) => cell),
    ...Array.from({ length: (7 - (startWeekday + daysInMonth) % 7) % 7 }, () => node('span')));
  grid.id = 'calendar-month-grid';
  const toggle = action('', () => {
    state.gridOpen = !state.gridOpen;
    reflectGrid();
  });
  toggle.classList.add('calendar-grid-toggle');
  toggle.setAttribute('aria-controls', grid.id);
  function reflectGrid() {
    toggle.textContent = state.gridOpen ? '收起月历' : '展开月历';
    toggle.setAttribute('aria-expanded', String(Boolean(state.gridOpen)));
    grid.classList.toggle('is-open', Boolean(state.gridOpen));
  }

  function milestoneCard(item, estimated) {
    const id = item.milestone_id;
    const problem = node('p', 'calendar-follow-error');
    problem.setAttribute('role', 'status');
    const follow = action('', async () => {
      const enabled = !followed.has(id);
      pendingFollows.add(id);
      follow.disabled = true;
      problem.textContent = '';
      try {
        if (!fixture) await gateway.request('calendar/follow', { body: { milestone_id: id, month, enabled }, signal });
        if (signal.aborted) return;
        pendingFollows.delete(id);
        if (enabled) followed.add(id); else followed.delete(id);
        if (fixture) storeWatch();
        if (!follow.isConnected) render();
        else if (state.type === 'watched' && !enabled) {
          render();
          agendaTitle.focus({ preventScroll: true });
        } else reflectFollow();
      } catch (error) {
        if (!signal.aborted) {
          pendingFollows.delete(id);
          if (!follow.isConnected) render();
          else problem.textContent = error.message;
        }
      } finally {
        if (!signal.aborted) follow.disabled = false;
      }
    });
    function reflectFollow() {
      const active = followed.has(id);
      follow.disabled = pendingFollows.has(id);
      follow.textContent = active ? '取消关注' : '关注节点';
      follow.setAttribute('aria-pressed', String(active));
    }
    reflectFollow();
    const type = types.find(([key]) => key && key === item.type)?.[1];
    const date = node('time', 'calendar-entry-date',
      node('strong', '', estimated ? '预计' : Number(item.date.slice(8, 10))),
      node('span', '', Number(month.slice(5)) + '月'));
    date.dateTime = estimated ? month : item.date;
    date.setAttribute('aria-label', estimated ? monthLabel + '预计' : formatDay(item.date));
    return node('article', 'calendar-entry',
      date,
      node(estimated ? 'h4' : 'h3', '', item.title),
      node('div', 'calendar-entry-meta',
        tag(type, 'tag--info'), tag(item.badge_label !== type && item.badge_label)),
      text([item.org_name, sourceLabels.get(item.source) || item.source].filter(Boolean).join(' · '), 'calendar-source'),
      node('div', 'calendar-entry-actions',
        item.version_id ? action('查看原件', () => openProvenance(item.version_id, Boolean(fixture))) : null,
        id ? follow : null),
      problem);
  }

  function render() {
    const { type, day } = state;
    const matching = items.filter(item => !type || item.type === type ||
      (type === 'js' && item.is_js) || (type === 'watched' && followed.has(item.milestone_id)));
    const dated = matching.filter(item => item.date_precision === 'exact');
    const counts = new Map();
    for (const item of dated) counts.set(item.date, (counts.get(item.date) || 0) + 1);
    for (const { date, cell, count } of cells) {
      const total = counts.get(date) || 0;
      count.textContent = total ? total + ' 条' : '';
      cell.setAttribute('aria-pressed', String(day === date));
      cell.setAttribute('aria-label', year + ' 年 ' + formatDay(date) + '，' + total + ' 个节点');
    }
    monthButton.setAttribute('aria-pressed', String(!day));
    const selected = day ? dated.filter(item => item.date === day) : dated;
    const estimated = day ? [] : matching.filter(item => item.date_precision === 'estimated_month');
    const total = selected.length + estimated.length;
    agendaTitle.textContent = day ? formatDay(day) + '节点' : '本月节点';
    summary.textContent = (day ? formatDay(day) : monthLabel) + '共 ' + total + ' 条';
    agenda.replaceChildren(...selected.map(item => milestoneCard(item, false)));
    if (estimated.length) agenda.append(node('section', 'calendar-estimated', node('h3', '', '本月预计'),
      ...estimated.map(item => milestoneCard(item, true))));
    if (total) return;
    let empty = '本月暂无节点。';
    if (!synced && !fixture && response.status === 'partial_coverage' && !items.length) empty = '该月尚无可用的同步快照。';
    else if (type === 'js' && !matching.length) empty = '当前快照没有可验证的江苏节点。';
    else if (day) empty = '该日期在当前筛选下无节点。';
    else if (type) empty = '当前筛选无结果。';
    agenda.append(message(empty));
  }
  reflectGrid();
  render();
  // Keep the monthly source coverage summary out of the calendar banner.
  const notice = response.status === 'partial_coverage'
    ? { guardrail_notice: response.guardrail_notice, mock: response.mock }
    : response;
  return [fixture ? offlineNote() : availability(notice),
    node('section', 'calendar-workspace',
      node('div', 'calendar-layout',
        node('section', 'calendar-panel', node('div', 'calendar-panel-top',
          node('div', 'calendar-nav', previous, monthTitle, next, todayButton), monthButton, toggle), grid, freshness),
        node('section', 'calendar-agenda',
          node('header', 'calendar-agenda-header', agendaTitle, summary), filters, agenda)))];
}
