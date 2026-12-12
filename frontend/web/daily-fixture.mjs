// 示例据 12 月 8 日提供的业务截图整理，期次和本地证据键仅用于联调演示。
const trial = 'https://clinicaltrials.gov/study/';
const cards = [
  {
    id: 'NCT07028268-difference',
    title: 'NCT07028268 主要完成日期推迟，招募状态更新',
    summary: '登记方更新了主要完成日期、招募状态和入组人数。主要完成日期从 2025-12（预计）调整为 2026-12（预计）。',
    nature: '事实', biocheck: 'pending', tier: '官方登记原样',
    signal: '版本差异', source: 'ClinicalTrials.gov', eventDate: '2026-11-30', objectId: 'NCT07028268',
    reason: '预计主要完成日期相差约一年，登记精度为月。',
    facts: [
      { text: '预计主要完成日期由 2025-12 调整至 2026-12。', evidenceIds: ['trial-07028268-prior', 'trial-07028268-current'] },
      { text: '招募状态由「招募中」变为「进行中，不再招募」。', evidenceIds: ['trial-07028268-prior', 'trial-07028268-current'] },
      { text: '入组人数由预计 210 人更新为实际 240 人。', evidenceIds: ['trial-07028268-prior', 'trial-07028268-current'] }
    ],
    differences: [
      { field: '主要完成日期', before: '2025-12（预计）', after: '2026-12（预计）' },
      { field: '招募状态', before: '招募中', after: '进行中，不再招募' },
      { field: '入组人数', before: '210 人（预计）', after: '240 人（实际）' }
    ],
    priorEvidenceId: 'trial-07028268-prior',
    currentEvidenceId: 'trial-07028268-current',
    gaps: ['登记更新未解释日期推迟的原因。', '两次采集之间的具体变更时间未知。'],
    context: '招募结束后可能仍在随访，实际入组人数不代表试验结果。'
  },
  {
    id: 'NCT06296706-overdue',
    title: 'NCT06296706 到期后未见登记更新',
    summary: '截至样例截点，登记所列主要完成日期已过，尚未见该来源更新。',
    nature: '线索', biocheck: 'pending', tier: '官方登记原样',
    signal: '到期未见更新', source: 'ClinicalTrials.gov', objectId: 'NCT06296706',
    facts: [{ text: '登记所列主要完成日为 2026-06-01，样例所见最后更新日为 2024-11-14。', evidenceIds: ['trial-06296706-current'] }],
    currentEvidenceId: 'trial-06296706-current',
    gaps: ['当前证据只覆盖该登记来源。', '试验是否已完成或结束尚待核实。']
  }
];

const issue = {
  date: '2026-12-01', cutoff: '2026-12-01（样例数据截点）', headlineId: cards[0].id,
  highlights: cards.map(card => card.id),
  signals: [{ name: '版本差异', count: 1 }, { name: '到期未见更新', count: 1 }],
  sections: [{ title: '临床试验', cards }]
};

const records = [
  { id: 'trial-07028268-prior', label: '上一版（样例）', capturedAt: '2026-11-27', url: trial + 'NCT07028268',
    excerpt: '预计主要完成日期 2025-12，招募中，预计入组 210 人。' },
  { id: 'trial-07028268-current', label: '当前版（样例）', capturedAt: '2026-12-01', disclosedAt: '2026-11-30',
    url: trial + 'NCT07028268', excerpt: '预计主要完成日期 2026-12，进行中、不再招募，实际入组 240 人。' },
  { id: 'trial-06296706-current', label: '登记记录（样例）', url: trial + 'NCT06296706',
    disclosedAt: '2024-11-14', excerpt: '主要完成日期 2026-06-01。' }
];

const sampleDate = '2026-12-04';
let mobileSample;

async function additionalSample() {
  mobileSample ??= fetch(new URL('./mobile-fixtures.json', import.meta.url)).then(async response => {
    if (!response.ok) throw new Error('洞察报告样例暂不可用。');
    const mobile = await response.json();
    const selections = [
      ['监管', 'vid_fda_glp1'],
      ['产业', 'vid_innovent_p19'],
      ['科研', 'vid_frontier_fb7023']
    ];
    const evidence = [];
    const sections = selections.map(([title, id]) => {
      const signal = mobile.pulse.important_signals.find(item => item.version_id === id);
      const source = mobile.provenance[id];
      const clue = signal.result_nature === 'clue' || source.source_tier === 'model_or_media_clue';
      const label = clue ? '企业披露线索' : '来源记录';
      evidence.push({ id, label: label + '（移动端样例）', url: source.original_url,
        disclosedAt: source.disclosed_date, excerpt: source.quoted_excerpt });
      return { title, cards: [{
        id: 'report-' + id, title: signal.title, summary: source.quoted_excerpt,
        nature: clue ? '线索' : '事实', tier: label, source: source.source_name,
        eventDate: source.disclosed_date, currentEvidenceId: id,
        gaps: clue ? ['仍需结合独立来源核对。'] : []
      }] };
    });
    return { issue: { date: sampleDate, sections }, evidence };
  });
  return mobileSample;
}

export const fixtureApi = {
  async journals() { return { status: 'normal', issues: [] }; },
  async issues() { return { status: 'normal', issues: [{ date: issue.date }, { date: sampleDate }] }; },
  async issue(date) { return { status: 'normal', issue: date === issue.date ? issue :
    date === sampleDate ? (await additionalSample()).issue : null }; },
  async evidence(id) {
    const evidence = records.find(record => record.id === id) ??
      (id.startsWith('vid_') ? (await additionalSample()).evidence.find(record => record.id === id) : null);
    return { status: 'normal', evidence: evidence ?? null };
  }
};
