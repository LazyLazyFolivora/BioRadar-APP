const day = 86400000;
const dateKey = value => new Date(value).toISOString().slice(0, 10);

const reportFields = new Map([
  ['regulatory', { label: '监管', aliases: /监管|审评|药监|regulat/i }],
  ['industry', { label: '产业', aliases: /产业|产业动态|行业|交易|investment|industry/i }],
  ['clinical', { label: '临床', aliases: /临床|试验|clinical/i }],
  ['research', { label: '科研', aliases: /科研|文献|研究进展|research/i }],
  ['frontline', { label: '一线', aliases: /一线|frontline/i }],
  ['pharmacy', { label: '药学', aliases: /药学|pharmacy/i }],
  ['general', { label: '综合', aliases: /综合|研判|general/i }]
]);

function priority(a, b) {
  return Number(b.nature === '事实') - Number(a.nature === '事实') ||
    (b.importance ?? 0) - (a.importance ?? 0);
}

export function organizeReport(sections) {
  const fields = new Map([...reportFields].map(([key, { label }]) => [key, { key, label, cards: [] }]));
  const uncategorized = [];
  for (const section of sections) {
    for (const card of section.cards ?? []) {
      const hints = [card.domain, section.domain, section.title].filter(Boolean);
      const key = hints.map(hint => [...reportFields].find(([name, value]) => name === hint ||
        value.aliases.test(hint))?.[0]).find(Boolean);
      if (key) fields.get(key).cards.push(card);
      else uncategorized.push(card);
    }
  }
  const populated = [...fields.values()].filter(field => field.cards.length);
  for (const field of populated) field.cards.sort(priority);
  return { fields: populated, uncategorized };
}

export function cardEvidenceIds(card) {
  return new Set([card.currentEvidenceId, card.priorEvidenceId,
    ...(card.references ?? []).map(ref => ref.id),
    ...(card.facts ?? []).flatMap(fact => fact.evidenceIds ?? [])].filter(Boolean));
}

export function summarizeReport(fields, issue) {
  const cards = fields.flatMap(field => field.cards);
  const byId = new Map(cards.map(card => [card.id, card]));
  const highlights = new Set([
    ...[issue.headlineId, ...(issue.highlights ?? [])].map(id => byId.get(id)).filter(Boolean),
    ...fields.map(field => field.cards[0]).filter(Boolean).sort(priority)
  ]);
  return {
    total: cards.length,
    withEvidence: cards.filter(card => cardEvidenceIds(card).size).length,
    coveredFields: fields.filter(field => field.cards.length).length,
    highlights: [...highlights].slice(0, 3)
  };
}

export function periodBounds(date, mode) {
  const start = new Date(date + 'T00:00:00Z');
  if (mode === 'week') {
    start.setUTCDate(start.getUTCDate() - (start.getUTCDay() + 6) % 7);
    return [dateKey(start), dateKey(start.getTime() + 6 * day)];
  }
  if (mode === 'month') {
    start.setUTCDate(1);
    const end = new Date(start);
    end.setUTCMonth(end.getUTCMonth() + 1);
    return [dateKey(start), dateKey(end.getTime() - day)];
  }
  return [date, date];
}

export function reportPeriods(dates, mode) {
  const groups = new Map();
  for (const date of dates) {
    const [start, end] = periodBounds(date, mode);
    if (!groups.has(start)) groups.set(start, { start, end, dates: [] });
    groups.get(start).dates.push(date);
  }
  return [...groups.values()];
}

export function collectIssues(issues) {
  const unique = new Map();
  const sections = new Map();
  for (const issue of [...issues].sort((a, b) => b.date.localeCompare(a.date))) {
    for (const section of issue.sections) {
      for (const card of section.cards ?? []) {
        const latest = unique.get(card.id);
        if (latest) {
          if (latest.issueDates.at(-1) !== issue.date) latest.issueDates.push(issue.date);
          if (card.references?.length) {
            const existing = new Set((latest.references ?? []).map(ref => ref.key ?? ref.id));
            latest.references = [...(latest.references ?? []),
              ...card.references.filter(ref => !existing.has(ref.key ?? ref.id))];
          }
          continue;
        }
        const entry = { ...card, issueDate: issue.date, issueDates: [issue.date] };
        unique.set(card.id, entry);
        if (!sections.has(section.title)) sections.set(section.title, []);
        sections.get(section.title).push(entry);
      }
    }
  }
  return [...sections].map(([title, cards]) => ({ title, cards }));
}
