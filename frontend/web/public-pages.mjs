import content from './public-content.mjs?v=20261215-home-copy';
import { observeHomeAnimations, setLoginSpaceActive } from './public-motion.mjs?v=20261215-motion-restored';

export function mountPublicPages({ demo, gateway, node, onLogin }) {
  const find = selector => document.querySelector(selector);
  const home = find('#page-home');
  const login = find('#page-login');
  const app = find('#page-app');
  const background = find('.radar-background');
  const account = find('#inAccount');
  const password = find('#inPassword');
  const form = find('#loginForm');
  const submit = find('#loginBtn');
  const school = find('#campusLogin');
  const status = find('#loginStatus');
  const peek = find('#peekBtn');
  let next = '#/app/pulse';
  let loginTask;
  const bridge = find('meta[name="bioradar-campus-bridge"]')?.content.trim();
  if (!demo && gateway.campusAllowed && bridge) {
    let endpoint;
    try { endpoint = new URL(bridge); } catch { /* Unconfigured gateway. */ }
    if (endpoint?.origin === 'https://i.cpu.edu.cn' && !endpoint.username && !endpoint.password) {
      school.hidden = false;
      school.addEventListener('click', async () => {
        if (submit.disabled || school.disabled) return;
        const task = loginTask = new AbortController();
        const state = crypto.randomUUID();
        const url = new URL(endpoint);
        url.searchParams.set('state', state);
        const popup = window.open(url, '_blank', 'popup,width=520,height=700');
        if (!popup) {
          status.textContent = '请允许弹出学校认证窗口后重试。';
          return;
        }
        password.value = '';
        school.disabled = submit.disabled = true;
        status.textContent = '请在学校认证窗口中完成登录。';
        try {
          // Only accept the response from this attempt's school window.
          const credential = await new Promise((resolve, reject) => {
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
              task.signal.removeEventListener('abort', stop);
              popup.close();
            }
            window.addEventListener('message', listener);
            task.signal.addEventListener('abort', stop, { once: true });
          });
          task.signal.throwIfAborted();
          status.textContent = '正在验证校园身份…';
          await gateway.loginSchool(credential, task.signal);
          onLogin();
          location.hash = next;
        } catch (error) {
          if (!task.signal.aborted) status.textContent = error.message;
        } finally {
          if (loginTask === task) school.disabled = submit.disabled = false;
        }
      });
    }
  }
  let page, holdingsTimer, holdingsRequest;
  const holdings = [...home.querySelectorAll('[data-holding]')];
  const holdingsDate = find('#home-holdings-as-of');
  const formatter = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai', dateStyle: 'short'
  });
  async function refreshHoldings() {
    if (home.hidden || document.hidden || holdingsRequest) return;
    const controller = holdingsRequest = new AbortController();
    try {
      const { data } = await gateway.request('public/data-holdings', {
        authenticated: false, signal: controller.signal
      });
      if (controller.signal.aborted) return;
      const asOf = new Date(data?.as_of);
      if (!data?.as_of || Number.isNaN(asOf.getTime()) || holdings.some(element => {
        const value = data[element.dataset.holding];
        return !Number.isSafeInteger(value) || value < 0;
      })) return;
      for (const element of holdings) {
        const value = data[element.dataset.holding];
        if (element.hasAttribute('data-n')) element.dataset.n = String(value);
        element.textContent = value.toLocaleString('en-US');
      }
      holdingsDate.textContent = formatter.format(asOf) + ' Fabric 实库核查';
      holdingsDate.removeAttribute('title');
    } catch {
      if (!controller.signal.aborted) holdingsDate.title = '最近可用快照';
    } finally {
      if (holdingsRequest === controller) holdingsRequest = undefined;
    }
  }

  find('#homeDomains').replaceChildren(...content.domains.map(domain =>
    node('article', 'domcard', node('h3', '', domain.name),
      node('p', '', domain.theme))));
  find('#homeEngines').replaceChildren(...content.engines.map(([name, role, detail]) =>
    node('article', 'engrow', node('span', 'n', name), node('span', 'r', role), node('span', 'd', detail))));

  observeHomeAnimations();
  document.addEventListener('visibilitychange', refreshHoldings);

  home.addEventListener('click', event => {
    const section = event.target.closest('[data-scroll]');
    if (section) document.getElementById(section.dataset.scroll)?.scrollIntoView({ block: 'start' });
    if (event.target.closest('[data-go]')) location.hash = '#/login';
  });
  home.addEventListener('pointermove', event => {
    if (event.pointerType === 'touch') return;
    const card = event.target.closest('.card,.domcard,.engrow,.hero__glass');
    if (!card) return;
    const bounds = card.getBoundingClientRect();
    card.style.setProperty('--spot-x', (event.clientX - bounds.left) + 'px');
    card.style.setProperty('--spot-y', (event.clientY - bounds.top) + 'px');
  });
  peek.setAttribute('aria-pressed', 'false');
  peek.addEventListener('click', () => {
    const visible = password.type === 'password';
    password.type = visible ? 'text' : 'password';
    peek.textContent = visible ? '隐藏' : '显示';
    peek.setAttribute('aria-pressed', String(visible));
  });
  if (demo) {
    account.disabled = password.disabled = true;
    submit.textContent = '进入演示';
  }
  form.removeAttribute('novalidate');
  account.required = password.required = true;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    if (demo) {
      location.hash = next;
      return;
    }
    if (!account.value.trim() || !password.value) return;
    const task = loginTask = new AbortController();
    submit.disabled = true;
    status.textContent = '正在登录…';
    try {
      await gateway.login(account.value.trim(), password.value, task.signal);
      if (task.signal.aborted) return;
      status.textContent = '';
      password.value = '';
      onLogin();
      location.hash = next;
    } catch (error) {
      if (!task.signal.aborted) {
        status.textContent = error.status === 404 && error.message.includes('身份网关')
          ? school.hidden ? '此网关由统一身份认证管理。当前网页尚未配置校园认证入口，请联系管理员。' : '请使用校园统一身份认证登录。'
          : error.message;
      }
    } finally {
      if (loginTask === task) submit.disabled = false;
    }
  });

  return hash => {
    const appRoute = /^#\/app(?:\/[a-z]+)?$/.test(hash) || /^#\/app\/(?:pulse|radar)\/[^/?#]+$/.test(hash)
      || /^#\/app\/pulse\/column\/[a-z]+$/.test(hash)
      || /^#\/app\/topics\/research\/[^/?#]+$/.test(hash);
    const allowed = gateway.connected || demo;
    if (appRoute && !allowed) {
      next = hash;
      location.replace('#/login');
    }
    const screen = appRoute && allowed ? 'app' : appRoute || hash === '#/login' ? 'login' : 'home';
    home.hidden = screen !== 'home';
    login.hidden = screen !== 'login';
    app.hidden = screen !== 'app';
    setLoginSpaceActive(screen === 'login');
    if (screen === 'home') {
      if (!background.hasAttribute('src')) background.src = background.dataset.radarSrc;
      document.title = 'BioRadar · 生物医药情报系统';
      void refreshHoldings();
      holdingsTimer = window.setInterval(refreshHoldings, 300000);
    } else {
      background.removeAttribute('src');
      window.clearInterval(holdingsTimer);
      holdingsRequest?.abort();
      holdingsRequest = undefined;
    }
    if (screen === 'login') document.title = '登录 · BioRadar';
    if (screen !== page) {
      if (screen === 'home') {
        void refreshHoldings();
        holdingsTimer = window.setInterval(refreshHoldings, 300000);
      } else if (page === 'home') {
        window.clearInterval(holdingsTimer);
        holdingsRequest?.abort();
        holdingsRequest = undefined;
      }
      window.scrollTo(0, 0);
      if (screen === 'login') {
        requestAnimationFrame(() => { if (!login.hidden) (demo ? submit : school.hidden ? account : school).focus(); });
      }
      else if (page === 'login') { loginTask?.abort(); password.value = ''; status.textContent = ''; }
      page = screen;
    }
    return screen === 'app';
  };
}
