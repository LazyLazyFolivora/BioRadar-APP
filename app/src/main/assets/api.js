'use strict';

function requestUuid() {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  // Set the UUID v4 version and variant bits for older WebViews.
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

const mobileApi = (() => {
  const prefix = '/api/v1/mobile';
  const defaultOrigin = window.AndroidMobile?.apiOrigin() ?? location.origin;
  const callbacks = new Map();
  const recipes = new Map();
  let demoData;
  let connection = null;
  let demoMode = !window.AndroidMobile;
  let serial = 0;
  let politicalLexicon;
  let campusRefresh = null;
  let connectionEpoch = 0;

  window.bioNativeReply = (id, response) => callbacks.get(id)?.(response);

  function readLocal(key, fallback) {
    try {
      return JSON.parse(localStorage.getItem('bioradar.' + key)) ?? fallback;
    } catch {
      return fallback;
    }
  }

  function writeLocal(key, value) {
    try {
      localStorage.setItem('bioradar.' + key, JSON.stringify(value));
    } catch {
      throw new Error('本机存储不可用，未能保存。');
    }
  }

  async function transport(base, route, method, body, token, signal, onFrame) {
    const timeout = route === prefix + '/ask' ? 170000 : 65000;
    if (signal?.aborted) throw new DOMException('请求已取消', 'AbortError');
    if (window.AndroidMobile) {
      const id = String(++serial);
      return new Promise((resolve, reject) => {
        const cleanup = () => {
          clearTimeout(timer);
          callbacks.delete(id);
          signal?.removeEventListener('abort', abort);
        };
        const abort = () => {
          cleanup();
          window.AndroidMobile.cancelRequest?.(id);
          reject(new DOMException('请求已取消', 'AbortError'));
        };
        const timer = setTimeout(() => {
          cleanup();
          window.AndroidMobile.cancelRequest?.(id);
          reject(new Error('请求超时，请重试。'));
        }, timeout + 5000);
        callbacks.set(id, response => {
          if (response.partial) { onFrame?.(response.partial); return; }
          cleanup();
          resolve(response);
        });
        signal?.addEventListener('abort', abort, { once: true });
        try {
          window.AndroidMobile.request(id, base, route, method, body ? JSON.stringify(body) : '', token || '');
        } catch (error) {
          cleanup();
          reject(error);
        }
      });
    }
    const headers = { 'X-Client-Version': 'bioradar-mobile/1.0' };
    if (token) headers.Authorization = 'Bearer ' + token;
    if (body) headers['Content-Type'] = 'application/json';
    const res = await fetch(base + route, {
      method, headers, redirect: 'error', body: body ? JSON.stringify(body) : undefined,
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(timeout)]) : AbortSignal.timeout(timeout)
    });
    if (res.ok && /\/reports\/[^/]+\/export\?/.test(route)) {
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'BioRadar-report.' + (route.includes('format=md') ? 'md' : 'docx');
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      return { status: res.status, exported: true };
    }
    if (res.ok && res.headers.get('content-type')?.startsWith('image/')) {
      const image = await new Promise((resolve, reject) => {
        res.blob().then(blob => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = reject;
          reader.readAsDataURL(blob);
        }).catch(reject);
      });
      return { status: res.status, image };
    }
    return { status: res.status, body: await res.text() };
  }

  function requestError(text, status) {
    return Object.assign(new Error(text), { httpStatus: status,
      retryable: status === 408 || status === 429 || status >= 500 });
  }

  function campusCall(method, ...args) {
    const bridge = window.AndroidMobile;
    if (!bridge || typeof bridge[method] !== 'function') return Promise.resolve(null);
    const id = String(++serial);
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        callbacks.delete(id);
        reject(new Error('校园认证超时，请稍后重试。'));
      }, 100000);
      callbacks.set(id, response => {
        clearTimeout(timer);
        callbacks.delete(id);
        try {
          if (response.status === 204) resolve(null);
          else if (response.status === 409 && typeof response.captcha === 'string') resolve({captcha:response.captcha});
          else if (response.error) reject(requestError(response.error, response.status));
          else resolve(JSON.parse(response.body).data);
        } catch (error) { reject(error); }
      });
      try { bridge[method](id, ...args); }
      catch (error) {
        clearTimeout(timer);
        callbacks.delete(id);
        reject(error);
      }
    });
  }

  function useSession(data) {
    if (!data?.token || !data.user?.user_id) throw new Error('校园认证服务未返回有效会话。');
    const campus = !data.local_session;
    const origin = campus ? window.AndroidMobile.campusOrigin() : defaultOrigin;
    connection = {
      origin, token: data.token, user: data.user.display_name || data.user.name, accountId: data.user.user_id,
      campus, expiresAt: data.expires_at, capabilities: {...data.capabilities, document_contract: true},
      mediaSession: window.AndroidMobile.setMediaSession?.(origin, data.token)
    };
    demoMode = false;
    return data.user;
  }

  function restoreCampus(initial = false) {
    if (!window.AndroidMobile?.campusOrigin?.() || demoMode || (connection && !connection.campus)) {
      return Promise.resolve(null);
    }
    if (!initial && (!connection || connection.expiresAt * 1000 > Date.now() + 60000)) {
      return Promise.resolve(null);
    }
    if (campusRefresh) return campusRefresh;
    const epoch = connectionEpoch;
    campusRefresh = campusCall('campusRestore').then(data => {
      if (epoch !== connectionEpoch) return null;
      if (!data && connection?.campus) throw requestError('校园登录已过期', 401);
      return data ? useSession(data) : null;
    }).catch(error => {
      if (error.httpStatus === 401 && epoch === connectionEpoch && connection?.campus) {
        expireSession(connection);
      }
      throw error;
    }).finally(() => { campusRefresh = null; });
    return campusRefresh;
  }

  function expireSession(session) {
    if (!session || session !== connection) return;
    mobileApi.disconnect();
    window.dispatchEvent(new Event('bio-session-expired'));
  }

  async function remote(base, token, path, params, body, signal, onFrame) {
    const query = new URLSearchParams(params || {}).toString();
    const route = prefix + path + (query ? '?' + query : '');
    const reply = await transport(base, route, body ? 'POST' : 'GET', body, token, signal, onFrame);
    if (reply.error) throw new Error(reply.error);
    if (reply.exported) return { status: 'normal', data: { exported: true } };
    if (reply.status === 401 || reply.status === 403) {
      throw requestError('登录已失效或访问权限不足，请在我的 → 配置中检查账号。', reply.status);
    }
    if (reply.image && reply.status >= 200 && reply.status < 300) return reply.image;
    let envelope;
    try {
      envelope = JSON.parse(reply.body || '{}');
    } catch {
      throw requestError('服务返回了无法识别的数据。', reply.status);
    }
    if (reply.status >= 300 && !(reply.status === 404 && envelope.status === 'unresolved' && !path.startsWith('/jobs') && !path.startsWith('/ask'))) {
      throw requestError(envelope.message && envelope.message !== 'ok'
        ? envelope.message : '请求失败（HTTP ' + reply.status + '）。', reply.status);
    }
    if (!envelope || !Object.prototype.hasOwnProperty.call(envelope, 'status')
      || !Object.prototype.hasOwnProperty.call(envelope, 'data')) {
      throw requestError('服务返回的数据与移动端接口约定不一致。', reply.status);
    }
    if (envelope.code && !['partial_coverage', 'unresolved', 'ambiguous'].includes(envelope.status)) {
      throw requestError(envelope.message || '服务暂时不可用。', reply.status);
    }
    return envelope;
  }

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

  function normalizeContent(text) {
    return text.normalize('NFKC').toLowerCase();
  }

  async function checkSubmittedContent(path, body) {
    if (!body) return;
    let fields;
    if (path === '/research/start') fields = ['prompt', 'title', 'additional_requirements'];
    else if (path === '/articles/generate' || path === '/topics/mcp-compile') fields = ['prompt'];
    else if (path === '/topics/mcp-create') fields = ['topic_name'];
    else if (path === '/custom-topics') fields = ['query', 'user_profile'];
    else if (/^\/brief-channels(?:\/[^/]+)?$/.test(path)) fields = ['title', 'prompt'];
    else return;

    const texts = fields.map(field => body[field]).filter(value => typeof value === 'string' && value.trim());
    if (!texts.length) return;
    if (!politicalLexicon) {
      // Source: konsheng/Sensitive-lexicon, Vocabulary/政治类型.txt (MIT).
      politicalLexicon = fetch('political-lexicon.txt').then(async response => {
        if (!response.ok) throw new Error();
        const words = new Set((await response.text()).split(/\r?\n/).map(line => normalizeContent(line.trim())).filter(Boolean));
        if (!words.size) throw new Error();
        return words;
      }).catch(() => {
        politicalLexicon = null;
        throw new Error('无法加载本地内容检查，请重试。');
      });
    }
    const words = await politicalLexicon;
    for (const value of texts) {
      const text = normalizeContent(value);
      const tokens = new Set(text.match(/[a-z0-9_]+/g));
      for (const word of words) {
        const matched = /^[a-z0-9]+$/.test(word) ? tokens.has(word) : text.includes(word);
        if (matched) throw new Error('输入含有受限内容，请修改后再提交。');
      }
    }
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

  async function offline(path, q = {}, body = {}) {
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

  return {
    get connected() { return Boolean(connection); },
    get demo() { return demoMode; },
    get account() { return connection?.user || ''; },
    get accountId() { return connection?.accountId || ''; },
    get facultyAccess() { return connection?.capabilities?.faculty === true; },
    get contentBackend() { return Boolean(connection?.capabilities?.generated_content || connection?.capabilities?.document_contract); },
    get readerTools() { return Boolean(connection?.capabilities?.reader_tools); },
    get calendarFollows() { return Boolean(connection?.capabilities?.calendar_follows); },
    get readerActions() { return Boolean(connection?.capabilities?.reader_actions); },
    get canGenerate() { return Boolean(connection?.capabilities?.generated_content); },
    get homeColumns() { return connection?.capabilities?.home_columns; },
    get resumableAsk() { return Boolean(connection?.capabilities?.resumable_ask); },
    get hostedTopics() { return Boolean(connection?.capabilities?.hosted_topics); },
    get backendDemo() { return Boolean(connection?.capabilities?.is_demo); },
    get serverOrigin() { return connection?.origin || defaultOrigin; },
    dashboardSource() {
      const origin = connection?.origin || defaultOrigin;
      return {key: origin, load: async () => {
        const response = await remote(origin, '', '/radar/dashboard');
        return response.data;
      }};
    },
    async connect(username, password) {
      const epoch = ++connectionEpoch;
      const origin = defaultOrigin;
      const reply = await remote(origin, '', '/auth/login', null, { username, password });
      if (epoch !== connectionEpoch) throw new Error('连接已切换，请重试。');
      if (!reply.data?.token) throw new Error('接口未返回登录凭据。');
      connection = {
        origin, token: reply.data.token, capabilities: { ...reply.data.capabilities, document_contract: reply.contract_version === 'v1.1' },
        user: reply.data.user?.display_name || reply.data.user?.name || username,
        accountId: reply.data.user?.user_id || reply.data.user?.id || username,
        mediaSession: window.AndroidMobile?.setMediaSession?.(origin, reply.data.token)
      };
      demoMode = false;
      return reply.data.user;
    },
    get campusActive() { return connection?.campus === true; },
    get campusAvailable() { return Boolean(window.AndroidMobile?.campusOrigin?.()); },
    async connectCampus(username, password, captcha) {
      const epoch = ++connectionEpoch;
      const data = await campusCall('campusLogin', username, password, captcha);
      if (epoch !== connectionEpoch) throw new Error('连接已切换，请重试。');
      if (data?.captcha) return data;
      return useSession(data);
    },
    restoreCampus,
    disconnect(clearSaved = true) {
      if (clearSaved) window.AndroidMobile?.clearSavedSession?.();
      window.AndroidMobile?.clearCalendarAlerts?.();
      ++connectionEpoch;
      connection = null;
      window.AndroidMobile?.setMediaSession?.('', '');
    },
    async logoutCampus() {
      this.disconnect(false);
      await campusCall('campusLogout');
    },
    linkedImageUrl(handle) {
      if (connection?.mediaSession && /^(?:[0-9a-f]{64}|m-[0-9]{1,18})$/.test(handle)) {
        return prefix + '/media/' + handle + '?session=' + encodeURIComponent(connection.mediaSession);
      }
      return '';
    },
    async request(path, { params, body, signal, onFrame } = {}) {
      if (connection?.campus) await restoreCampus();
      const session = connection;
      const demo = demoMode;
      if (body && (session || demo)) await checkSubmittedContent(path, body);
      if (session !== connection || demo !== demoMode) throw new Error('连接已切换，请重试。');
      if (session) {
        try {
          return await remote(session.origin, session.token, path, params, body, signal, onFrame);
        } catch (error) {
          if (error.httpStatus === 401) expireSession(session);
          throw error;
        }
      }
      if (demoMode) return offline(path, params, body);
      throw new Error('请在我的 → 配置中登录。');
    },
    readLocal, writeLocal
  };
})();
