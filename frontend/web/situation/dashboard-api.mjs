const provinces = new Set(
  '北京 天津 河北 山西 内蒙古 辽宁 吉林 黑龙江 上海 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 广西 海南 重庆 四川 贵州 云南 西藏 陕西 甘肃 青海 宁夏 新疆 台湾 香港 澳门'.split(' ')
);

function invalid(detail) {
  throw new Error('态势看板数据格式有误（' + detail + '）。');
}

function getPanel(board, id) {
  const panel = board.panels.find(item => item.id === id);
  if (panel?.kind === 'records' || panel?.kind === 'network') return panel;
  if (!panel || !Array.isArray(panel.categories) || !Array.isArray(panel.series) ||
      panel.series.some(series => !Array.isArray(series.values) || series.values.length !== panel.categories.length)) {
    invalid(board.id + '/' + id);
  }
  return panel;
}

function rows(panel) {
  return [
    ['类别', ...panel.series.map(series => series.name)],
    ...panel.categories.map((category, index) => [category, ...panel.series.map(series => series.values[index])])
  ];
}

const yearKey = year => /^\d{4}$/.test(year) ? Number(year) : year;
const fields = record => Object.fromEntries(record.fields ?? []);

function adaptOne(board) {
  const annualPanel = getPanel(board, 'annual');
  const annual = rows(annualPanel).slice(1).map(([year, ...counts]) => [yearKey(year), ...counts]);
  const regions = rows(getPanel(board, 'regions')).slice(1);
  const domestic = regions.filter(([name]) => provinces.has(name));
  const foreign = regions.filter(([name]) => !provinces.has(name)).sort((a, b) => b[1] - a[1]).slice(0, 9);
  const records = board.records.map(record => ({
    id: record.id, y: yearKey(record.year), name: record.name, who: fields(record)['上市许可持有人'],
    kind: record.drug_type, area: record.region, disease: record.disease, tag: record.mechanism
  }));
  const recordIndex = new Map(board.records.map(record => [record.id, record]));
  const markets = (getPanel(board, 'overseas').ids ?? []).map(id => {
    const record = recordIndex.get(id);
    if (!record) invalid('cn1 海外记录');
    const detail = fields(record);
    return [record.year, record.name, detail['上市许可持有人'], record.drug_type, record.region,
      null, record.disease, null, record.mechanism, record.overseas, detail['特殊审评审批程序（中国内地）']];
  });
  const seriesRows = id => getPanel(board, id).series.map(item => [item.name, ...item.values]);
  return { years: annual, drugTypes: annualPanel.series.map(item => item.name),
    geo: [...domestic, ...foreign], foreign: foreign.map(([name]) => name),
    records, markets, diseases: seriesRows('disease'), mechanisms: seriesRows('mechanism') };
}

function adaptTwo(board) {
  const panels = Array.from({length: 9}, (_, i) => getPanel(board, '0' + (i + 1)));
  const tables = panels.map(rows);
  const yearOnYear = panels[8];
  if (yearOnYear.table) {
    // The numeric series uses zero for gaps. Preserve the source table's blanks in the chart.
    const detailByYear = new Map(yearOnYear.table.rows.map(row => [String(row[0]), row]));
    const detailColumns = yearOnYear.series.map(series => yearOnYear.table.headers.indexOf(series.name));
    tables[8] = [tables[8][0], ...tables[8].slice(1).map(([year, ...values]) => {
      const detail = detailByYear.get(year);
      return [year, ...values.map((value, index) =>
        detail && detailColumns[index] > 0 && detail[detailColumns[index]] === null ? null : value)];
    })];
  }
  const groups = Array.from(new Set(panels[6].categories.map(category => category.replace(/^\S+\s+/, ''))));
  const channels = Array.from(new Set(panels[6].series.map(series => series.name.split('｜').at(-1))));
  const metrics = board.metrics;
  const annual = new Map(tables[2].slice(1).map(([year, ...counts]) => [year, counts]));
  const years = [...annual.keys()];
  const approvalRows = new Map(tables[6].slice(1).map(row => [row[0], row.slice(1)]));
  const approvalColumns = new Map(panels[6].series.map((series, i) => [series.name, i]));
  const approval = years.flatMap(year => groups.map(group => {
    const values = approvalRows.get(year + ' ' + group) ?? [];
    return { year, group, values: channels.map(channel => values[approvalColumns.get(group + '｜' + channel)] ?? 0) };
  }));
  const denominators = Object.fromEntries(approval.map(({year, group}) => [year + ' ' + group,
    panels[2].series.reduce((sum, item, i) => {
      const type = item.name.includes('生物') ? '生物药' : item.name;
      return sum + (type === group ? annual.get(year)[i] ?? 0 : 0);
    }, 0)
  ]));
  const drill = (i, key) => [key, Object.fromEntries(panels[i].categories.map((name, j) =>
    [name, panels[i].drill?.[j] ?? []]))];
  const index = Object.fromEntries(board.records.map(record => [record.id, {
    name: record.name, kind: fields(record)['类别'], years: record.years ?? [],
    acceptance: String(fields(record)['受理号'] ?? '').split(/[；;]/).filter(Boolean)
  }]));
  return { tables, index, metrics, lookup: Object.fromEntries([
    drill(1, 'province'), drill(3, 'target'), drill(4, 'company'), drill(5, 'form')
  ]), groups, channels, years, approval, denominators };
}

function adaptFda(board) {
  const panels = Array.from({length: 10}, (_, i) => getPanel(board, String(i)));
  const table = (i, key = 0) => new Map((panels[i].table?.rows ?? []).map(row => [String(row[key]), row]));
  const find = (source, key) => source.get(String(key));
  const mapped = panels.map(rows);
  const totals = mapped[0].slice(1).map(([year, oncology, other]) => {
    const detail = find(table(0), year) ?? [];
    return [year, oncology + other, oncology, other, null, null, ...detail.slice(6, 11)];
  });
  const total = Array.from({length: 11}, (_, i) => i === 0 ? '合计' : i === 10
    ? mapped[2].at(-1)?.[2] ?? 0
    : totals.reduce((sum, row) => sum + (row[i] ?? 0), 0));
  mapped[0] = [mapped[0][0], ...totals, total];
  for (const i of [3, 4]) {
    const details = table(i);
    mapped[i] = [mapped[i][0], ...mapped[i].slice(1).map(([year, count]) => {
      const source = find(details, year);
      const n = source?.[2];
      return [year, count, n, source?.[1] === count ? source[3] : n ? count * 100 / n : null];
    })];
  }
  const efficiency = table(6);
  mapped[6] = [mapped[6][0], ...mapped[6].slice(1).map(([year, ...rates]) => [
    year, ...rates.flatMap((rate, i) => [find(efficiency, year)?.[2*i+1] ?? null, rate])
  ])];
  const percent = (i, row, value, details, column) => panels[i].percentLabels?.[row] ??
    (details?.[column - 1] === value ? details[column] : total[1] ? 100 * value / total[1] : null);
  const dosage = table(7);
  mapped[7] = [mapped[7][0], ...mapped[7].slice(1).map(([name, count], i) =>
    [name, count, percent(7, i, count, find(dosage, name), 2)])];
  mapped[8] = [['给药途径', '合计', '占比', ...panels[8].categories],
    ...panels[8].series.map(item => [item.name, null, null, ...item.values])];
  const diseases = table(9, 1);
  mapped[9] = [mapped[9][0], ...mapped[9].slice(1).map(([name, count], i) => {
    const detail = find(diseases, name);
    return [i + 1, name, count, percent(9, i, count, detail, 3), null, null, detail?.[6]];
  })];
  return mapped;
}

function adaptGraph(board) {
  const network = getPanel(board, 'network');
  if (!Array.isArray(network.nodes) || !Array.isArray(network.edges)) invalid('combo/network');
  const byId = new Map(board.records.map(record => [record.id, record]));
  const products = ids => (ids ?? []).map(id => {
    if (!byId.has(id)) invalid('combo 药品关联');
    return byId.get(id);
  });
  const nodes = network.nodes.map(node => {
    const related = products(node.ids);
    const counts = new Map();
    for (const record of related) if (record.disease) counts.set(record.disease, (counts.get(record.disease) ?? 0) + 1);
    const group = [...counts].sort((a, b) => b[1] - a[1])[0]?.[0] ?? '其他';
    return { id: node.id, group, count: node.count, products: related.map(record => record.name) };
  });
  const links = network.edges.map(edge => [edge.source, edge.target, edge.count, products(edge.ids).map(record => record.name)]);
  const region = rows(getPanel(board, 'region')).slice(1).sort((a, b) => Number(b[0] === '国内') - Number(a[0] === '国内'));
  return { nodes, links, diseases: rows(getPanel(board, 'disease')).slice(1), regions: region, products: board.records };
}

export function adaptDashboard(publication) {
  if (publication?.schema_version !== 1 || !Array.isArray(publication.boards) ||
      !/^\d{4}-\d{2}-\d{2}$/.test(publication.snapshot_date)) invalid('版本或快照日期');
  const [one, two, fda, graph] = ['cn1', 'cn2', 'fda', 'combo'].map(id => {
    const board = publication.boards.find(board => board.id === id);
    if (!board || !Array.isArray(board.records) || !Array.isArray(board.panels) || !Array.isArray(board.metrics)) invalid(id);
    return board;
  });
  return {
    one: adaptOne(one), two: adaptTwo(two), fda: adaptFda(fda), graph: adaptGraph(graph),
    publication: { date: publication.snapshot_date, boards: [one, two, fda, graph] }
  };
}

export async function loadDashboard(gateway, signal) {
  try {
    const envelope = await gateway.request('radar/dashboard', { signal, authenticated: false });
    return adaptDashboard(envelope.data);
  } catch (error) {
    if (error.status === 404 && !signal.aborted) return null;
    throw error;
  }
}
