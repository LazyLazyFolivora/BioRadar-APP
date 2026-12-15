// Edit the step text and theme colors here. The keys match the report domains.
const steps = [
  ['regulatory', '监管'], ['industry', '产业'], ['clinical', '临床'], ['research', '科研']
];
const directoryTitle = '本期目录';
const theme = { accent: 'var(--signal, #EB4425)' };

const styles = `
  #report-wizard {
    position: sticky; top: var(--report-sticky-top, 16px); z-index: 5;
    margin-bottom: 14px; padding: 10px clamp(8px, 2vw, 20px) 8px;
    border-radius: 14px; color: #fff; transition: top .2s ease-out;
    --wizard-accent: ${theme.accent}; --wizard-complete: ${theme.accent};
  }
  #report-wizard[hidden], .report-wizard-panel[hidden] { display: none; }
  .report-wizard-title { margin: 0; padding-inline: 6px; font-size: 13px; font-weight: 650; }
  .report-wizard-steps { list-style: none; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin: 4px 0 0; padding: 0; }
  .report-wizard-step { position: relative; min-width: 0; }
  .report-wizard-line {
    position: absolute; top: 18px; left: 50%; width: 100%; height: 2px;
    background: #ffffff42; pointer-events: none;
  }
  .report-wizard-line::after {
    content: ''; display: block; height: 100%; background: var(--wizard-accent);
    transform: scaleX(var(--step-fill, 0)); transform-origin: left; transition: transform .12s linear;
  }
  .report-wizard-button {
    position: relative; z-index: 1; display: grid; justify-items: center; gap: 5px; margin-inline: auto;
    min-width: min(100%, 56px); min-height: 48px; padding: 4px; border: 0; border-radius: 8px;
    color: inherit; background: transparent; font: inherit; font-size: 13px; line-height: 1.25; cursor: pointer;
  }
  .report-wizard-button:hover { background: #ffffff15; }
  .report-wizard-button:focus-visible { outline: 2px solid #fff; outline-offset: -2px; }
  .report-wizard-disc {
    display: grid; place-items: center; position: relative; width: 30px; height: 30px; border-radius: 50%;
    border: 1px solid #ffffff73; color: #fff; background: #28313f;
    font-size: 13px; font-weight: 650; font-variant-numeric: tabular-nums;
    transition: background-color .2s ease, border-color .2s ease;
  }
  .report-wizard-disc > * { grid-area: 1 / 1; }
  .report-wizard-check { display: none; }
  .report-wizard-button[aria-current="step"] { font-weight: 700; }
  .report-wizard-button[aria-current="step"] .report-wizard-disc {
    border: 2px solid var(--wizard-accent); box-shadow: 0 0 0 3px color-mix(in srgb, var(--wizard-accent) 24%, transparent);
  }
  .report-wizard-button[aria-current="step"]:not([data-complete]) .report-wizard-disc::after {
    content: ''; position: absolute; inset: -3px; border-radius: 50%; border: 1px solid var(--wizard-accent);
    animation: report-step-pulse 1.7s ease-out 3; pointer-events: none;
  }
  .report-wizard-button[data-complete] .report-wizard-disc {
    background: var(--wizard-complete); border-color: var(--wizard-complete); animation: report-step-check .32s ease-out;
  }
  .report-wizard-button[data-complete] .report-wizard-number { display: none; }
  .report-wizard-button[data-complete] .report-wizard-check { display: block; }
  @keyframes report-step-pulse { from { transform: scale(.95); opacity: .9; } to { transform: scale(1.48); opacity: 0; } }
  @keyframes report-step-check { 35% { transform: scale(.76); } 70% { transform: scale(1.15); } }
  .report-manuscript { padding: clamp(16px, 4vw, 44px); overflow-wrap: anywhere; }
  .report-manuscript .report-field + .report-field, .report-references {
    border-top: 1px solid var(--line); padding-top: 22px; margin-top: 24px;
  }
  .report-passage + .report-passage { margin-top: 20px; }
  .report-passage h3 { margin: 0; font-size: var(--ui-card-title); line-height: 1.45; }
  .report-analysis { line-height: 1.75; margin-block: 8px; }
  .report-passage .prov, .report-references .prov { margin-block: 6px; }
  .report-references .prov { display: block; }
  .report-references li + li { margin-top: 10px; }
  @media (prefers-reduced-motion: reduce) {
    #report-wizard, .report-wizard-line::after, .report-wizard-disc { transition: none; }
    .report-wizard-button[data-complete] .report-wizard-disc,
    .report-wizard-button[aria-current="step"] .report-wizard-disc::after { animation: none; }
  }
`;

function create(tag, className, content) {
  const element = document.createElement(tag);
  element.className = className;
  if (content) element.textContent = content;
  return element;
}

export function createReportWizard(host, header) {
  document.head.append(create('style', '', styles));
  const layout = host.closest('.report-layout');
  const navigationReveal = document.querySelector('#workbench-reveal');
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let dispose;

  function clear() {
    dispose?.();
    dispose = undefined;
    host.hidden = true;
    host.replaceChildren();
  }

  function mount(sections) {
    clear();
    const lifetime = new AbortController();
    const { signal } = lifetime;
    const viewport = create('article', 'card report-manuscript');
    const panels = steps.map(([key]) => sections.get(key));
    const progress = steps.map(() => 0);
    const seen = steps.map(() => 0);
    const controls = [];
    const connectors = [];
    let active = 0, frame = 0, jump;
    const nav = create('nav', '');
    nav.setAttribute('aria-label', directoryTitle);
    const list = create('ol', 'report-wizard-steps');
    const title = create('p', 'report-wizard-title', directoryTitle);
    nav.append(title, list);
    host.append(nav);

    function button(label, className, handler) {
      const control = create('button', className, label);
      control.type = 'button';
      control.addEventListener('click', handler, { signal });
      return control;
    }

    steps.forEach(([, label], index) => {
      const panel = panels[index];
      const item = create('li', 'report-wizard-step');
      if (index < steps.length - 1) {
        const connector = create('span', 'report-wizard-line');
        connector.setAttribute('aria-hidden', 'true');
        connectors.push(connector);
        item.append(connector);
      }
      const control = button('', 'report-wizard-button', () => select(index));
      control.setAttribute('aria-controls', panel.id);
      const disc = create('span', 'report-wizard-disc');
      disc.setAttribute('aria-hidden', 'true');
      disc.append(create('span', 'report-wizard-number', String(index + 1)),
        create('span', 'report-wizard-check', '✓'));
      control.append(disc, create('span', '', label));
      controls.push(control);
      item.append(control);
      list.append(item);
      const heading = panel.querySelector('.report-field-heading h2');
      if (heading) heading.textContent = label;
      viewport.append(panel);
    });

    function paintSteps() {
      controls.forEach((button, index) => {
        const complete = progress[index] >= 1;
        if (index === active) button.setAttribute('aria-current', 'step');
        else button.removeAttribute('aria-current');
        button.toggleAttribute('data-complete', complete);
        const name = steps[index][1] + (complete ? '，已读完' : index === active ? '，正在阅读' : '');
        if (button.getAttribute('aria-label') !== name) button.setAttribute('aria-label', name);
        const connector = connectors[index];
        const fill = String(progress[index]);
        if (connector && connector.style.getPropertyValue('--step-fill') !== fill) {
          connector.style.setProperty('--step-fill', fill);
        }
      });
    }

    function updateInsets() {
      const top = (header.hasAttribute('data-collapsed') ? navigationReveal?.offsetHeight ?? 0 : header.offsetHeight) + 8;
      const inset = top + host.offsetHeight + 14;
      layout.style.setProperty('--report-sticky-top', top + 'px');
      layout.style.setProperty('--report-heading-offset', inset + 'px');
      return inset;
    }

    function update() {
      frame = 0;
      if (!host.getClientRects().length) return;
      const inset = updateInsets();
      const atEnd = window.scrollY > 0 &&
        Math.ceil(window.scrollY + window.innerHeight) >= document.documentElement.scrollHeight;
      const bounds = panels.map(panel => panel.getBoundingClientRect());
      if (jump && Math.abs(window.scrollY - jump.top) > 70) jump = undefined;
      active = jump?.index ?? Math.max(0, bounds.findLastIndex(section => section.top <= inset + 6));
      bounds.forEach((section, index) => {
        if (section.top >= window.innerHeight) return;
        if (section.bottom < inset - 6) {
          if (seen[index] >= section.height - 1 && seen[index] > 0) progress[index] = 1;
          return;
        }
        const height = Math.max(1, section.height);
        const start = Math.max(0, inset - section.top);
        if (start > seen[index] + 12) return;
        seen[index] = Math.max(seen[index], Math.min(height, window.innerHeight - section.top));
        const passed = Math.max(0, Math.min(1, (inset + 6 - section.top) / height));
        const complete = seen[index] >= height - 1 && (atEnd || section.bottom <= inset + 8);
        progress[index] = Math.max(progress[index], complete ? 1 : Math.min(.99, passed));
      });
      paintSteps();
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(update);
    }
    function select(index) {
      const panel = panels[index];
      if (!panel) return;
      updateInsets();
      panel.scrollIntoView({ block: 'start', behavior: 'instant' });
      jump = { index, top: window.scrollY };
      schedule();
    }

    nav.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
      const index = controls.indexOf(event.target) + (event.key === 'ArrowLeft' ? -1 : 1);
      if (!controls[index]) return;
      event.preventDefault();
      select(index);
      controls[index].focus({ preventScroll: true });
    }, { signal });

    const resize = new ResizeObserver(schedule);
    for (const element of [viewport, host, header]) resize.observe(element);
    window.addEventListener('scroll', schedule, { passive: true, signal });
    window.addEventListener('resize', schedule, { signal });
    header.addEventListener('workbench-navigation-change', schedule, { signal });
    dispose = () => {
      lifetime.abort();
      resize.disconnect();
      cancelAnimationFrame(frame);
    };
    host.hidden = false;
    paintSteps();
    schedule();
    return viewport;
  }

  return { clear, mount };
}
