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
      if (demoMode) {
        const {offline} = await import('./demo-api.mjs');
        if (connection || !demoMode) throw new Error('连接已切换，请重试。');
        return offline(path, params, body);
      }
      throw new Error('请在我的 → 配置中登录。');
    },
    readLocal, writeLocal
  };
})();
