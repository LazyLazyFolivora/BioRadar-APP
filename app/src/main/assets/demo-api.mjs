// Browser-only sample data. Android uses the authenticated API.
const {readLocal, writeLocal} = mobileApi;
const recipes = new Map();
let demoData;

function result(data, status = 'normal', coverage = '') {
  return { code: 0, status, data, coverage_statement: coverage };
}

async function fixtures() {
  if (!demoData) {
    demoData = fetch('fixtures.json').then(response => {
      if (!response.ok) throw new Error('演示数据加载失败。');
      return response.json();
    }).catch(error => {
      demoData = null;
      throw error;
    });
  }
  return demoData;
}

function demoTopics(sample) {
  const custom = readLocal('topics', []);
  return [...custom, ...sample.topics.live_topics];
}

function createRecipe(body) {
  const recipeId = requestUuid();
  const prompt = body.prompt.trim();
  const label = prompt.includes('中药') ? '中药保护'
    : /CRL|拒批|出海/.test(prompt) ? '出海卡点'
    : /小核酸|siRNA/.test(prompt) ? '小核酸苏沪'
    : prompt.slice(0, 16);
  const recipe = {
    recipe_id: recipeId,
    suggested_topic_name: label,
    mcp_tools: [
      { slot: '监测范围', readable: prompt },
      { slot: '动态信号', readable: '试验登记、监管公告与企业披露' }
    ],
    locked_guardrails: { biocheck_required: true, fact_clue_separation: true, read_only_only: true },
    dry_run_preview: {
      status: 'partial_coverage',
      coverage_statement: '离线演示 · 展示配方样例，未执行实时检索。'
    }
  };
  recipes.set(recipeId, recipe);
  return result(recipe);
}

function saveTopic(body) {
  const recipe = recipes.get(body.recipe_id);
  if (!recipe) throw new Error('配方已失效，请重新生成。');
  const label = body.topic_name.trim();
  const topics = readLocal('topics', []);
  if (!label) throw new Error('请输入专题名称。');
  if (topics.some(topic => topic.label === label)) throw new Error('已有同名专题，请更换名称。');
  const topic = {
    topic_id: 'topic_' + requestUuid(),
    label, icon: '✦', cat: 'custom', is_custom_mcp: true, pinned: Boolean(body.pin_to_home),
    recipe
  };
  writeLocal('topics', [topic, ...topics]);
  recipes.delete(body.recipe_id);
  return result({ topic, pinned: topic.pinned });
}

export async function offline(path, q = {}, body = {}) {
  const sample = await fixtures();
  if (path === '/scope/options') return result(sample.scope);
  if (path === '/pulse') {
    const topics = demoTopics(sample).filter(item => item.pinned !== false);
    const supported = (!q.space_code || q.space_code === '320000')
      && (!q.park_name || q.park_name === '全省') && (!q.pool_id || q.pool_id === 'js_focus_43')
      && (!q.group_mode || q.group_mode === 'group');
    if (!supported) return result({ pinned_topics: topics, important_signals: [] }, 'partial_coverage',
      '内置样例仅覆盖江苏全省的重点监测池和集团口径。');
    const items = sample.pulse.important_signals.filter(item =>
      (!q.category || q.category === 'all' || item.category === q.category)
      && (!q.track || q.track === 'all' || item.track === q.track));
    return { ...result({ ...sample.pulse, pinned_topics: topics, important_signals: items }), total: items.length };
  }
  if (path === '/topics') {
    const topics = demoTopics(sample);
    const reports = sample.topics.reports.filter(report => !q.topic_id || report.topic_id === q.topic_id);
    return result({ live_topics: topics, reports });
  }
  if (path === '/topics/mcp-compile') return createRecipe(body);
  if (path === '/topics/mcp-create') return saveTopic(body);
  if (path === '/radar/overview') return result(q.space_code === 'CN' ? sample.radarNation : sample.radar,
    'normal', '演示口径 · 仅用来展示区域对标和季度趋势。');
  if (path === '/calendar') {
    const milestones = sample.calendar.milestones.filter(item => item.date.startsWith(q.month)
      && (!q.type || q.type === 'all' || (q.type === 'js' ? item.is_js === true : item.type === q.type)));
    return result({ milestones });
  }
  if (path === '/objects/search') {
    const needle = (q.q || '').toLowerCase();
    const items = sample.catalog.filter(item =>
      [item.name, item.object_id, ...item.aliases].some(value => value.toLowerCase().includes(needle))
      || (sample.objects[item.object_id]?.layer2_pipelines || []).some(trial =>
        trial.reg_no.toLowerCase().includes(needle)));
    return result({ items: items.slice(0, Number(q.limit) || 20) }, items.length ? 'normal' : 'unresolved');
  }
  if (path.startsWith('/objects/')) {
    const item = sample.objects[decodeURIComponent(path.slice('/objects/'.length))];
    return result(item || {}, item ? 'normal' : 'unresolved');
  }
  if (path.startsWith('/provenance/')) {
    const item = sample.provenance[decodeURIComponent(path.slice('/provenance/'.length))];
    return result(item || {}, item ? 'normal' : 'unresolved');
  }
  if (path === '/ask') {
    const query = body.query.trim();
    const isProduct = /尼莫地平|NCT04892102/i.test(query);
    const isRegion = /ADC|SHR-8068|小核酸/i.test(query) && /江苏|上海|北京|苏沪|恒瑞/.test(query);
    const id = body.conversation_id || requestUuid();
    if (!isProduct && !isRegion) {
      return result({ conversation_id: id, facts: [], clues: [], citations: [], followups: [] },
        'partial_coverage', '离线演示暂未覆盖这个问题。可试问「查询尼莫地平持有人」或「对比苏沪 ADC」。');
    }
    const data = sample.ask[isProduct ? 'product' : 'region'];
    return result({ ...data, conversation_id: id, routed_engine: '演示回答' });
  }
  if (path === '/mech/evaluate') return result(sample.mechanism, 'normal', '演示样例 · 未执行实时机制评估。');
  if (path.startsWith('/media/')) {
    const key = decodeURIComponent(path.slice('/media/'.length));
    const titles = { innovent_2026_p19: '管线图样例', frontier_aha_2026: '学术海报样例' };
    if (!Object.prototype.hasOwnProperty.call(titles, key)) throw new Error('演示图暂未收录。');
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="168"><rect width="320" height="168" rx="12" fill="#EAF5FB"/><path d="M38 99h232M38 115h190M38 131h216" stroke="#0D9488" stroke-width="5" opacity=".55"/><text x="38" y="65" font-size="22" fill="#0F3D6E">' + titles[key] + '</text></svg>';
    return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  }
  throw new Error('当前演示未覆盖此操作。');
}
