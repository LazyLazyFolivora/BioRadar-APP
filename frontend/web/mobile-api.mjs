export class GatewayError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export function createMobileGateway(configured, {
  pageUrl = location.href, fetcher = fetch, persistSession = true, onSessionExpired
} = {}) {
  const root = new URL(configured, pageUrl);
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(root.hostname);
  if (root.protocol !== 'https:' && !(root.protocol === 'http:' && local)) {
    throw new Error('移动网关须使用 HTTPS，开发联调可使用本机回环地址。');
  }
  if (root.username || root.password || root.search || root.hash) throw new Error('移动网关地址格式不正确。');
  if (!root.pathname.endsWith('/')) root.pathname += '/';
  const sessionKey = 'bioradar.mobile.session:' + root.href;
  let token, account, accountId, expiresAt, capabilities = {};
  let refreshToken, renewing;
  const campusAllowed = root.protocol === 'https:' && root.origin === new URL(pageUrl).origin;

  if (persistSession) {
    try {
      const saved = JSON.parse(sessionStorage.getItem(sessionKey));
      if (typeof saved?.token === 'string' && saved.token && typeof saved.account === 'string' &&
          typeof saved.accountId === 'string' && Number.isFinite(saved.expiresAt) &&
          (saved.expiresAt > Date.now() || (campusAllowed && saved.refreshToken))) {
        ({ token, account, accountId, expiresAt, capabilities } = saved);
        if (campusAllowed) refreshToken = saved.refreshToken;
        capabilities ??= {};
      } else {
        sessionStorage.removeItem(sessionKey);
      }
    } catch { /* The current tab still works when storage is unavailable. */ }
  }

  function activeToken() {
    if (!refreshToken && expiresAt && expiresAt <= Date.now()) disconnect();
    return token;
  }

  function saveSession() {
    if (!persistSession || !expiresAt) return;
    try {
      sessionStorage.setItem(sessionKey, JSON.stringify({ token, account, accountId, expiresAt, capabilities, refreshToken }));
    } catch { /* The current tab still works when storage is unavailable. */ }
  }

  function acceptCampus(data) {
    const access = data?.access_token || data?.token;
    if (!access || !data.refresh_token || !data.user?.user_id ||
        !Number.isFinite(data.expires_at) || data.expires_at * 1000 <= Date.now()) {
      throw new GatewayError('校园登录会话无效，请重新登录。', 401);
    }
    token = access;
    refreshToken = data.refresh_token;
    expiresAt = data.expires_at * 1000;
    accountId = String(data.user.user_id);
    account = data.user.name || accountId;
    capabilities = data.capabilities ?? {};
    saveSession();
  }

  // Refresh tokens rotate. All concurrent feed and stream requests share one renewal.
  async function sessionToken() {
    if (!refreshToken || expiresAt > Date.now() + 60000) return activeToken();
    if (!renewing) {
      const previous = refreshToken;
      const task = request('auth/refresh', { authenticated: false, body: { refresh_token: previous } })
        .then(({ data }) => {
          if (previous !== refreshToken) throw new DOMException('Session changed', 'AbortError');
          acceptCampus(data);
          return token;
        }).catch(error => {
          if (previous === refreshToken && error.status === 401) {
            disconnect();
            onSessionExpired?.();
          }
          throw error;
        }).finally(() => { if (renewing === task) renewing = undefined; });
      renewing = task;
    }
    return renewing;
  }

  async function request(path, { params, body, signal, key, binary, authenticated = true, timeout = 65000 } = {}) {
    const url = new URL(path.replace(/^\//, ''), root);
    for (const [name, value] of Object.entries(params ?? {})) {
      for (const item of Array.isArray(value) ? value : [value]) {
        if (item != null && item !== '') url.searchParams.append(name, item);
      }
    }
    const headers = { Accept: binary ? '*/*' : 'application/json', 'X-Client-Version': 'bioradar-web/1.2' };
    const hadToken = Boolean(token);
    const requestToken = authenticated ? await sessionToken() : undefined;
    if (authenticated && hadToken && !requestToken) {
      onSessionExpired?.();
      throw new GatewayError('登录已过期，请重新登录。', 401);
    }
    if (requestToken) headers.Authorization = 'Bearer ' + requestToken;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (key) headers['Idempotency-Key'] = key;
    const timeoutSignal = AbortSignal.timeout(timeout);
    const response = await fetcher(url, {
      method: body === undefined ? 'GET' : 'POST', headers, credentials: 'omit',
      redirect: 'error', signal: signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal,
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    if (binary && response.ok) return response.blob();
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      if (requestToken && requestToken === token && response.status === 401) {
        disconnect();
        onSessionExpired?.();
      }
      const detail = typeof payload?.detail === 'string' ? payload.detail : '';
      throw new GatewayError(payload?.message || detail || '网关请求失败（HTTP ' + response.status + '）。', response.status);
    }
    if (!payload || typeof payload.status !== 'string' || !Object.hasOwn(payload, 'data')) {
      throw new GatewayError('网关没有返回约定的数据格式。', response.status);
    }
    return payload;
  }

  function disconnect() {
    refreshToken = renewing = undefined;
    token = account = accountId = expiresAt = undefined;
    capabilities = {};
    if (persistSession) {
      try { sessionStorage.removeItem(sessionKey); } catch { /* storage unavailable */ }
    }
  }
  async function stream(path, { params, body, signal, onFrame, timeout = 170000 } = {}) {
    const url = new URL(path.replace(/^\//, ''), root);
    for (const [name, value] of Object.entries(params ?? {})) {
      for (const item of Array.isArray(value) ? value : [value]) {
        if (item != null && item !== '') url.searchParams.append(name, item);
      }
    }
    const headers = { Accept: 'text/event-stream', 'X-Client-Version': 'bioradar-web/1.2' };
    const requestToken = await sessionToken();
    if (requestToken) headers.Authorization = 'Bearer ' + requestToken;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const timeoutSignal = AbortSignal.timeout(timeout);
    const response = await fetcher(url, {
      method: 'POST', headers, credentials: 'omit', redirect: 'error',
      signal: signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal,
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      if (requestToken && requestToken === token && response.status === 401) {
        disconnect();
        onSessionExpired?.();
      }
      const detail = typeof payload?.detail === 'string' ? payload.detail : '';
      throw new GatewayError(payload?.message || detail || '网关请求失败（HTTP ' + response.status + '）。', response.status);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let chunk = '';
    let frame = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        chunk += decoder.decode(value, { stream: true });
        let lineBreak;
        while ((lineBreak = chunk.indexOf('\n')) >= 0) {
          const line = chunk.slice(0, lineBreak).replace(/\r$/, '');
          chunk = chunk.slice(lineBreak + 1);
          if (line.startsWith('data:')) frame += line.slice(5).trimStart();
          else if (line === '') {
            if (frame) {
              try { onFrame?.(JSON.parse(frame)); } catch { /* 忽略无法解析的帧 */ }
              frame = '';
            }
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  }
  return {
    get connected() { return Boolean(activeToken()); },
    get account() { return account; },
    get accountId() { return accountId; },
    get capabilities() { return capabilities; },
    get campusAllowed() { return campusAllowed; },
    get campusActive() { return Boolean(refreshToken); },
    async loginSchool(portalToken, signal) {
      if (!campusAllowed) throw new Error('校园登录需要同源 HTTPS 服务。');
      const { data } = await request('auth/school', {
        authenticated: false, body: { portal_token: portalToken }, signal
      });
      signal?.throwIfAborted();
      disconnect();
      acceptCampus(data);
    },
    async logoutSchool() {
      if (renewing) await renewing;
      if (!refreshToken) return;
      await request('auth/logout', {
        authenticated: false, body: { refresh_token: refreshToken }, timeout: 8000
      });
      disconnect();
    },
    async login(username, password, signal) {
      disconnect();
      const { data } = await request('auth/login', { body: { username, password }, signal, authenticated: false });
      signal?.throwIfAborted();
      if (!data?.token) throw new Error('网关没有返回登录凭据。');
      token = data.token;
      account = data.user?.display_name || data.user?.name || username;
      accountId = String(data.user?.user_id ?? username);
      capabilities = data.capabilities ?? {};
      if (Number.isFinite(data.expires_in) && data.expires_in > 0) {
        expiresAt = Date.now() + data.expires_in * 1000;
        saveSession();
      }
    },
    disconnect, request, stream
  };
}
