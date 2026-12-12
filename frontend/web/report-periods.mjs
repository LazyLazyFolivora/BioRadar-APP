const day = 86400000;
const dateKey = value => new Date(value).toISOString().slice(0, 10);

const reportFields = new Map([
  ['regulatory', { label: '监管', aliases: /监管|审评|药监|regulat/i }],
  ['industry', { label: '产业', aliases: /产业|产业动态|行业|交易|investment|industry/i }],
  ['clinical', { label: '临床', aliases: /临床|试验|clinical/i }],
  ['research', { label: '科研', aliases: /科研|文献|研究进展|research/i }]
]);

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
  return { fields: [...fields.values()], uncategorized };
}

export function cardEvidenceIds(card) {
  return new Set([card.currentEvidenceId, card.priorEvidenceId,
    ...(card.facts ?? []).flatMap(fact => fact.evidenceIds ?? [])].filter(Boolean));
}

export function summarizeReport(fields, issue) {
  const cards = fields.flatMap(field => field.cards);
  const byId = new Map(cards.map(card => [card.id, card]));
  const highlights = new Set([
    ...[issue.headlineId, ...(issue.highlights ?? [])].map(id => byId.get(id)).filter(Boolean),
    ...fields.map(field => field.cards[0]).filter(Boolean)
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
  const unique = new Set();
  const sections = new Map();
  for (const issue of [...issues].sort((a, b) => b.date.localeCompare(a.date))) {
    for (const section of issue.sections) {
      for (const card of section.cards ?? []) {
        if (unique.has(card.id)) continue;
        unique.add(card.id);
        if (!sections.has(section.title)) sections.set(section.title, []);
        sections.get(section.title).push({ ...card, issueDate: issue.date });
      }
    }
  }
  return [...sections].map(([title, cards]) => ({ title, cards }));
}
