const $ = selector => document.querySelector(selector);
const $$ = selector => document.querySelectorAll(selector);

export function observeHomeAnimations() {
  var cards = $$('#page-home .sect :is(.card,.domcard,.engrow)');
  var numbers = $$('#page-home .cu[data-n]');
  var motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  var active = new WeakMap();

  function format(value) { return value.toLocaleString('en-US'); }
  function stopCount(element, display) {
    var animation = active.get(element);
    if (animation) cancelAnimationFrame(animation.frame);
    active.delete(element);
    element.textContent = format(display);
  }
  function startCount(element) {
    if (active.has(element)) return;
    var animation = { start: null, frame: 0 };
    active.set(element, animation);
    function step(now) {
      if (active.get(element) !== animation) return;
      if (animation.start === null) animation.start = now;
      var progress = Math.min((now - animation.start) / 1200, 1);
      var eased = 1 - Math.pow(1 - progress, 3);
      element.textContent = format(Math.round(Number(element.dataset.n) * eased));
      if (progress < 1) animation.frame = requestAnimationFrame(step);
    }
    animation.frame = requestAnimationFrame(step);
  }

  if (!('IntersectionObserver' in window)) {
    numbers.forEach(function (element) { stopCount(element, Number(element.getAttribute('data-n'))); });
    return;
  }

  var observer = new IntersectionObserver(function (entries) {
    if (motion.matches) return;
    entries.forEach(function (entry) {
      var element = entry.target;
      if (element.hasAttribute('data-n')) {
        if (!entry.isIntersecting) stopCount(element, 0);
        else if (entry.intersectionRatio >= .4) startCount(element);
      } else if (!entry.isIntersecting) {
        element.classList.remove('scroll-card-enter');
        element.classList.add('scroll-card-waiting');
      } else if (entry.intersectionRatio >= .10) {
        element.classList.remove('scroll-card-waiting');
        element.classList.add('scroll-card-enter');
      }
    });
  }, { threshold: [0, .10, .40] });

  function configure() {
    observer.disconnect();
    cards.forEach(function (card) {
      card.classList.remove('scroll-card-enter');
      card.classList.toggle('scroll-card-waiting', !motion.matches);
      if (!motion.matches) observer.observe(card);
    });
    numbers.forEach(function (element) {
      stopCount(element, motion.matches ? Number(element.getAttribute('data-n')) : 0);
      if (!motion.matches) observer.observe(element);
    });
  }
  motion.addEventListener('change', configure);
  configure();
  return () => {
    observer.disconnect();
    motion.removeEventListener('change', configure);
    numbers.forEach(element => stopCount(element, Number(element.dataset.n)));
  };
}

export function createLoginSpace() {
  var canvas = $('.login__space');
  var logo = $('.login__logo');
  var ctx = canvas && canvas.getContext('2d');
  if (!ctx || !logo || typeof logo.getCurrentTime !== 'function') return function () {};
  var motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  var ringMotion = $$('.login__logo-waves animate[attributeName="r"][values="8;220"]');
  var ringDuration = parseFloat(ringMotion[0].getAttribute('dur'));
  var ringDelay = parseFloat(ringMotion[1].getAttribute('begin'));
  var frame = 0, lastDraw = -Infinity, active = false;
  var grid, geometry;

  function layout() {
    if (!active) return;
    var bounds = canvas.getBoundingClientRect();
    var matrix = logo.getScreenCTM();
    if (!matrix || !bounds.width || !bounds.height) { geometry = null; return; }
    var width = bounds.width, height = bounds.height;
    var pixelRatio = Math.min(window.devicePixelRatio || 1, 1.25);
    canvas.width = Math.round(width * pixelRatio);
    canvas.height = Math.round(height * pixelRatio);
    ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    var center = new DOMPoint(88, 38.5).matrixTransform(matrix);
    var cx = center.x - bounds.left, cy = center.y - bounds.top;
    var step = width < 480 ? 21 : 25;
    geometry = { width:width, height:height, logoScale:Math.hypot(matrix.a,matrix.b) };
    grid = [];
    for (var y = 0; y <= height + step; y += step) {
      var row = [];
      for (var x = 0; x <= width + step; x += step) {
        var dx = x - cx, dy = y - cy;
        var radius = Math.hypot(dx,dy);
        row.push({ x:x,y:y,radius:radius,nx:radius ? dx / radius : 0,ny:radius ? dy / radius : 0 });
      }
      grid.push(row);
    }
    draw();
  }

  function draw() {
    if (!geometry) return;
    var time = logo.getCurrentTime();
    var wavefronts = [0,ringDelay].filter(function (delay) { return time >= delay; }).map(function (delay) {
      var phase = ((time - delay) % ringDuration) / ringDuration;
      return { radius:(8 + phase * 212) * geometry.logoScale, strength:Math.pow(1-phase,1.55) };
    });
    var width = geometry.width, height = geometry.height;
    var spread = Math.max(9, 20 * geometry.logoScale);
    var amplitude = Math.min(15, 9 * geometry.logoScale);
    ctx.clearRect(0,0,width,height);

    grid.forEach(function (row) {
      row.forEach(function (point) {
        var displacement = 0, accent = 0;
        wavefronts.forEach(function (wave) {
          var offset = (point.radius - wave.radius) / spread;
          if (Math.abs(offset) > 2) return;
          var envelope = Math.exp(-offset * offset * 1.6) * wave.strength;
          displacement += Math.sin(offset * 1.55 + .52) * envelope;
          accent = Math.max(accent,envelope);
        });
        point.px = point.x + point.nx * displacement * amplitude;
        point.py = point.y + point.ny * displacement * amplitude;
        point.accent = accent;
      });
    });

    ctx.beginPath();
    grid.forEach(function (row) {
      row.forEach(function (point,index) {
        if (index === 0) ctx.moveTo(point.px,point.py);
        else ctx.lineTo(point.px,point.py);
      });
    });
    for (var column = 0; column < grid[0].length; column++) {
      grid.forEach(function (row,index) {
        var point = row[column];
        if (index === 0) ctx.moveTo(point.px,point.py);
        else ctx.lineTo(point.px,point.py);
      });
    }
    ctx.lineWidth = .8;
    ctx.strokeStyle = 'rgba(218,232,255,.13)';
    ctx.stroke();

    ctx.fillStyle = 'rgba(255,162,111,.38)';
    ctx.beginPath();
    grid.forEach(function (row) {
      row.forEach(function (point) {
        if (point.accent > .33) ctx.rect(point.px-1,point.py-1,2,2);
      });
    });
    ctx.fill();
  }

  function tick(now) {
    if (now-lastDraw >= 1000/24-1) { draw(); lastDraw = now; }
    frame = requestAnimationFrame(tick);
  }
  function playback() {
    cancelAnimationFrame(frame);
    if (!active || motion.matches || document.hidden) return;
    layout();
    lastDraw = -Infinity;
    frame = requestAnimationFrame(tick);
  }
  const lifetime = new AbortController();
  const options = { signal: lifetime.signal };
  window.addEventListener('resize', function () { if (active && !motion.matches) layout(); }, options);
  document.addEventListener('visibilitychange', playback, options);
  motion.addEventListener('change', function () {
    if (motion.matches && geometry) ctx.clearRect(0,0,geometry.width,geometry.height);
    playback();
  }, options);
  function play(enabled) {
    if (active === enabled) return;
    active = enabled;
    playback();
  }
  play.dispose = () => { play(false); lifetime.abort(); };
  return play;
}
