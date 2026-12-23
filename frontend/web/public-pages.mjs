import content from './public-content.mjs?v=20261215-home-copy';
import { observeHomeAnimations, createLoginSpace } from './public-motion.mjs?v=20261222-vue';
import { h, render, HomePage, LoginPage } from './framework.mjs';

// Only accept credentials from the configured school origin and this popup.
function campusBridge() {
  const bridge = document.querySelector('meta[name="bioradar-campus-bridge"]')?.content.trim();
  if (!bridge) return;
  let endpoint;
  try { endpoint = new URL(bridge); } catch { return; }
  if (endpoint.origin !== 'https://i.cpu.edu.cn' || endpoint.username || endpoint.password) return;
  return signal => {
    const state = crypto.randomUUID();
    const url = new URL(endpoint);
    url.searchParams.set('state', state);
    const popup = window.open(url, '_blank', 'popup,width=520,height=700');
    if (!popup) throw new Error('请允许弹出学校认证窗口后重试。');
    return new Promise((resolve, reject) => {
      const listener = event => {
        const data = event.data;
        if (event.source !== popup || event.origin !== endpoint.origin ||
            data?.type !== 'bioradar.school' || data.state !== state) return;
        cleanup();
        if (typeof data.portal_token !== 'string' || data.portal_token.length > 16384 ||
            !/^[\w-]+\.[\w-]+\.[\w-]+$/.test(data.portal_token)) {
          reject(new Error('学校未返回有效的认证凭据，请重试。'));
        } else resolve(data.portal_token);
      };
      const stop = () => { cleanup(); reject(new Error('校园认证已取消或超时，请重新登录。')); };
      const poll = setInterval(() => { if (popup.closed) stop(); }, 600);
      const timer = setTimeout(stop, 180000);
      function cleanup() {
        clearInterval(poll);
        clearTimeout(timer);
        window.removeEventListener('message', listener);
        signal.removeEventListener('abort', stop);
        popup.close();
      }
      window.addEventListener('message', listener);
      signal.addEventListener('abort', stop, { once: true });
    });
  };
}

export function mountPublicPages({ demo, gateway, router, onLogin }) {
  const home = document.querySelector('#page-home');
  const login = document.querySelector('#page-login');
  const app = document.querySelector('#page-app');
  const campus = !demo && gateway.campusAllowed ? campusBridge() : undefined;
  const landing = '/app/pulse';
  let next = landing;
  let page, lastAppPath;
  function success() {
    onLogin();
    const destination = next;
    router.replace(destination);
  }
  function display(screen) {
    home.hidden = screen !== 'home';
    login.hidden = screen !== 'login';
    app.hidden = screen !== 'app';
    render(h(HomePage, {
      active: !home.hidden, content, gateway, observe: observeHomeAnimations,
      onEnter: () => router.push('/login')
    }), home);
    render(h(LoginPage, {
      active: !login.hidden, demo, gateway, campus, motion: createLoginSpace, onSuccess: success
    }), login);
  }
  // Mount once before the shared APP download QR code is populated.
  display(null);
  return hash => {
    const path = hash.slice(1) || '/';
    const route = router.resolve(path);
    const protectedPage = path === '/app' || (path.startsWith('/app/') && route.name !== 'fallback');
    const allowed = demo || gateway.connected;
    if (protectedPage && !allowed) {
      next = path;
      router.replace('/login');
    }
    const screen = protectedPage && allowed ? 'app' : protectedPage || path === '/login' ? 'login' : 'home';
    if (screen === 'app') lastAppPath = path;
    if (screen !== page) {
      // Preserve only the report landing page on sign-out, never an account-specific detail URL.
      if (screen === 'home') next = landing;
      if (screen === 'login' && page === 'app' && !protectedPage) {
        next = lastAppPath === '/app/daily' ? '/app/daily' : landing;
      }
      display(screen);
      if (screen === 'home') document.title = 'BioRadar · 生物医药情报系统';
      if (screen === 'login') document.title = '登录 · BioRadar';
      window.scrollTo(0, 0);
      page = screen;
    }
    return screen === 'app';
  };
}
