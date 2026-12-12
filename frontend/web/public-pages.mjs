import content from './public-content.mjs';
import { observeHomeAnimations, setLoginSpaceActive } from './public-motion.mjs';

const demoAdmin = { username: 'admin', password: 'BioRadarDemo2026!' };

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
  const status = find('#loginStatus');
  const peek = find('#peekBtn');
  let next = '#/app/daily';
  let loginTask;
  let page;

  find('#homeDomains').replaceChildren(...content.domains.map(domain =>
    node('article', 'domcard', node('span', 'no', domain.no), node('h3', '', domain.name),
      node('span', 'range', '业务问题 ' + domain.range), node('p', '', domain.theme))));
  find('#homeEngines').replaceChildren(...content.engines.map(([name, role, detail]) =>
    node('article', 'engrow', node('span', 'n', name), node('span', 'r', role), node('span', 'd', detail))));
  observeHomeAnimations();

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
    status.after(node('p', 'login__note', '已填入演示管理员账号，可直接登录体验。'));
  }
  form.removeAttribute('novalidate');
  account.required = password.required = true;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled || !account.value.trim() || !password.value) return;
    if (demo) {
      if (account.value.trim() !== demoAdmin.username || password.value !== demoAdmin.password) {
        status.textContent = '演示管理员账号或密码不正确。';
        return;
      }
      location.hash = next;
      return;
    }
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
      if (!task.signal.aborted) status.textContent = error.message;
    } finally {
      if (loginTask === task) submit.disabled = false;
    }
  });

  return hash => {
    const appRoute = /^#\/app(?:\/[a-z]+)?$/.test(hash) || /^#\/app\/pulse\/[^/?#]+$/.test(hash);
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
    } else {
      background.removeAttribute('src');
    }
    if (screen === 'login') document.title = '登录 · BioRadar';
    if (screen !== page) {
      window.scrollTo(0, 0);
      if (screen === 'login') {
        if (demo) { account.value = demoAdmin.username; password.value = demoAdmin.password; }
        requestAnimationFrame(() => { if (!login.hidden) account.focus(); });
      }
      else if (page === 'login') { loginTask?.abort(); password.value = ''; status.textContent = ''; }
      page = screen;
    }
    return screen === 'app';
  };
}
