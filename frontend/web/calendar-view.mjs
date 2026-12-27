import { h, reactive, ref, computed, nextTick, CalendarFilters } from './framework.mjs';
const types = [['', '全部'], ['js', '江苏动态'], ['reg', '监管'], ['patent', '专利'],
  ['trial', '临床'], ['tcm', '中药'], ['watched', '已关注']];
const formatDay = date => Number(date.slice(5, 7)) + ' 月 ' + Number(date.slice(8, 10)) + ' 日';
const sourceLabels = new Map([
  ['cde_gs', '药审中心公示'], ['fda_orangebook_files', 'FDA 橙皮书'],
  ['cde_ftjpz', '药审中心'], ['cde_ctr', '临床试验登记']
]);

export async function calendarView({ state: rawState, fixture, gateway, watched, storeWatch, signal,
  availability, offlineNote, notConnected, openProvenance, reload }) {
  const state = reactive(rawState);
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
  const followed = reactive(fixture ? watched : new Set(items.filter(item => item.is_reminded).map(item => item.milestone_id)));
  const pendingFollows = reactive(new Set());
  const monthStart = new Date(month + '-01T00:00:00Z');
  const startWeekday = (monthStart.getUTCDay() + 6) % 7;
  const [year, number] = month.split('-').map(Number);
  const daysInMonth = new Date(Date.UTC(year, number, 0)).getUTCDate();
  const monthLabel = year + ' 年 ' + number + ' 月';

  function selectDay(date) {
    state.day = date;
    resetScroll();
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
  const errors = reactive(new Map());
  const agenda = ref(null);
  const heading = ref(null);
  function resetScroll() {
    nextTick(() => { if (agenda.value) agenda.value.scrollTop = 0; });
  }
  async function follow(id) {
    if (pendingFollows.has(id)) return;
    const enabled = !followed.has(id);
    pendingFollows.add(id);
    errors.delete(id);
    try {
      if (!fixture) await gateway.request('calendar/follow', { body: { milestone_id: id, month, enabled }, signal });
      if (signal.aborted) return;
      if (enabled) followed.add(id);
      else followed.delete(id);
      if (fixture) storeWatch();
      if (!enabled && state.type === 'watched') heading.value?.focus({ preventScroll: true });
    } catch (error) {
      if (!signal.aborted) errors.set(id, error.message);
    } finally {
      pendingFollows.delete(id);
    }
  }

  const btn = (label, onClick, props = {}) => h('button', { class: 'btn', type: 'button', onClick, ...props }, label);
  const nav = (label, key, onClick, aria, disabled = false) =>
    btn(label, onClick, { 'data-calendar-nav': key, 'aria-label': aria, disabled });

  function milestone(item, estimated) {
    const id = item.milestone_id;
    const type = types.find(([key]) => key && key === item.type)?.[1];
    const source = [item.org_name, sourceLabels.get(item.source) || item.source].filter(Boolean).join(' · ');
    return h('article', { class: 'calendar-entry', key: id }, [
      h('time', { class: 'calendar-entry-date', datetime: estimated ? month : item.date,
        'aria-label': estimated ? monthLabel + '预计' : formatDay(item.date) }, [
        h('strong', estimated ? '预计' : String(Number(item.date.slice(8, 10)))), h('span', number + '月')
      ]),
      h(estimated ? 'h4' : 'h3', item.title),
      h('div', { class: 'calendar-entry-meta' }, [
        type && h('span', { class: 'tag tag--info' }, type),
        item.badge_label && item.badge_label !== type && h('span', { class: 'tag' }, item.badge_label)
      ]),
      source && h('p', { class: 'calendar-source' }, source),
      h('div', { class: 'calendar-entry-actions' }, [
        item.version_id && btn('查看原件', () => openProvenance(item.version_id, Boolean(fixture))),
        id && btn(followed.has(id) ? '取消关注' : '关注节点', () => follow(id),
          { disabled: pendingFollows.has(id), 'aria-pressed': followed.has(id) })
      ]),
      h('p', { class: 'calendar-follow-error', role: 'status' }, errors.get(id) || '')
    ]);
  }

  const Calendar = {
    name: 'KeyCalendar',
    setup() {
      const matching = computed(() => items.filter(item => !state.type || item.type === state.type ||
        (state.type === 'js' && item.is_js) || (state.type === 'watched' && followed.has(item.milestone_id))));
      const dates = computed(() => {
        const groups = new Map();
        for (const item of matching.value) {
          if (item.date_precision !== 'exact') continue;
          if (!groups.has(item.date)) groups.set(item.date, []);
          groups.get(item.date).push(item);
        }
        return groups;
      });
      const empty = computed(() => {
        if (!synced && !fixture && response.status === 'partial_coverage' && !items.length) return '该月尚无可用的同步快照。';
        if (state.type === 'js' && !matching.value.length) return '当前快照没有可验证的江苏节点。';
        if (state.day) return '该日期在当前筛选下无节点。';
        return state.type ? '当前筛选无结果。' : '本月暂无节点。';
      });
      return () => {
        const { day, gridOpen } = state;
        const selected = day ? dates.value.get(day) || [] : [...dates.value.values()].flat();
        const estimated = day ? [] : matching.value.filter(item => item.date_precision === 'estimated_month');
        const total = selected.length + estimated.length;
        const cells = Array.from({ length: Math.ceil((startWeekday + daysInMonth) / 7) * 7 }, (_, i) => {
          const n = i - startWeekday + 1;
          if (n < 1 || n > daysInMonth) return h('span');
          const date = month + '-' + String(n).padStart(2, '0');
          const count = dates.value.get(date)?.length || 0;
          return btn([String(n), h('span', { class: 'calendar-day-count' }, count ? count + ' 条' : '')],
            () => selectDay(date), { class: 'calendar-day', key: date, 'aria-current': date === today ? 'date' : null,
              'aria-pressed': day === date, 'aria-label': year + ' 年 ' + formatDay(date) + '，' + count + ' 个节点' });
        });
        return h('section', { class: 'calendar-workspace' }, h('div', { class: 'calendar-layout' }, [
          h('section', { class: 'calendar-panel' }, [
            h('div', { class: 'calendar-panel-top' }, [
              h('div', { class: 'calendar-nav' }, [
                nav('‹', 'previous', () => move(-1, 'previous'), '上个月', Boolean(earliest && month <= earliest)),
                h('h2', { class: 'calendar-month-title', tabindex: -1 }, monthLabel),
                nav('›', 'next', () => move(1, 'next'), '下个月'),
                nav('回到今天', 'today', () => moveTo(todayMonth, today, 'today'), '回到今天')
              ]),
              btn('本月全部', () => selectDay(''), { 'aria-pressed': !day }),
              btn(gridOpen ? '收起月历' : '展开月历', () => { state.gridOpen = !gridOpen; },
                { class: 'btn calendar-grid-toggle', 'aria-controls': 'calendar-month-grid', 'aria-expanded': !!gridOpen })
            ]),
            h('div', { id: 'calendar-month-grid', class: ['calendar-grid', { 'is-open': gridOpen }] }, [
              ...[...'一二三四五六日'].map(label => h('span', { class: 'calendar-weekday' }, label)), ...cells
            ]),
            synced && h('p', { class: 'calendar-sync' }, '最近同步 · ' + new Date(synced).toLocaleString('zh-CN',
              { timeZone: 'Asia/Shanghai', hour12: false }))
          ]),
          h('section', { class: 'calendar-agenda' }, [
            h('header', { class: 'calendar-agenda-header' }, [
              h('h2', { ref: heading, id: 'calendar-agenda-title', tabindex: -1 }, day ? formatDay(day) + '节点' : '本月节点'),
              h('span', { class: 'calendar-summary', role: 'status', 'aria-atomic': 'true' },
                (day ? formatDay(day) : monthLabel) + '共 ' + total + ' 条')
            ]),
            h(CalendarFilters, { options: types, selected: state.type,
              onSelect(key) { state.type = key; resetScroll(); } }),
            h('div', { ref: agenda, class: 'calendar-agenda-list', tabindex: 0, role: 'region',
              'aria-labelledby': 'calendar-agenda-title' }, [
              ...selected.map(item => milestone(item, false)),
              estimated.length ? h('section', { class: 'calendar-estimated' }, [
                h('h3', '本月预计'), ...estimated.map(item => milestone(item, true))
              ]) : null,
              !total && h('p', { role: 'status' }, empty.value)
            ])
          ])
        ]));
      };
    }
  };
  const notice = response.status === 'partial_coverage'
    ? { guardrail_notice: response.guardrail_notice, mock: response.mock } : response;
  return [fixture ? offlineNote() : availability(notice), h(Calendar)];
}
