<script setup>
import { ref, computed, onBeforeUnmount, nextTick } from 'vue'
const props = defineProps(['sample', 'submitQuery'])
const emit = defineEmits(['clear','history','ready'])
const mode = ref('query'), query = ref(''), busy = ref(false)
const box = ref(), panel = ref(), sender = ref(), waves = ref()
const questions = computed(() => mode.value === 'query'
  ? ['江苏在 ADC 与小核酸赛道和上海、北京相比位次如何？', '查询尼莫地平片持有人（MAH）与生产企业']
  : ['评估 GLP-1 靶点在代谢性肝病中的机制证据强度'])
const observer = typeof IntersectionObserver === 'undefined' ? null :
  new IntersectionObserver(entries => entries.forEach(e => e.target.classList.toggle('is-visible', e.isIntersecting)), {threshold: .2})
const vFade = {
  mounted(el) { if (observer) observer.observe(el); else el.classList.add('is-visible') },
  unmounted(el) { observer?.unobserve(el) }
}
function resize() {
  if (!box.value) return
  box.value.style.height = 'auto'
  box.value.style.height = box.value.scrollHeight + 'px'
}
function clear() { query.value = ''; nextTick(resize); emit('clear') }
async function ask(value = query.value) {
  if (busy.value || !value.trim()) return
  query.value = value
  busy.value = true
  nextTick(resize)
  sendWave()
  try { await props.submitQuery(value.trim(), mode.value) }
  finally { busy.value = false }
}
emit('ready', ask)
const activeWaves = new Set()
const motionPreference = matchMedia('(prefers-reduced-motion: reduce)')
function clearWaves() {
  for (const animation of activeWaves) animation.cancel()
  activeWaves.clear()
  waves.value?.replaceChildren()
}
onBeforeUnmount(() => { observer?.disconnect(); clearWaves() })
    function sendWave() {
      const composer = panel.value, send = sender.value, layer = waves.value
      if (motionPreference.matches || typeof send.animate !== 'function') return;
      clearWaves();
      const surface = layer.getBoundingClientRect();
      const buttonBounds = send.getBoundingClientRect();
      const x = buttonBounds.left + buttonBounds.width / 2;
      const y = buttonBounds.top + buttonBounds.height / 2;
      const radius = Math.hypot(Math.max(x - surface.left, surface.right - x),
        Math.max(y - surface.top, surface.bottom - y));
      const duration = 880;
      const labels = Array.from(composer.querySelectorAll('.ask-wave-label'),
        label => [label, label.getBoundingClientRect()]);
      const animate = (element, frames, options, remove = false) => {
        const animation = element.animate(frames, options);
        activeWaves.add(animation);
        const finish = () => {
          activeWaves.delete(animation);
          if (remove) element.remove();
        };
        animation.onfinish = animation.oncancel = finish;
      };
      for (const delay of [0, 145]) {
        const ring = document.createElement('span');
        ring.className = 'ask-wave-ring';
        ring.style.width = 2 * radius + 'px';
        ring.style.left = x - surface.left - radius + 'px';
        ring.style.top = y - surface.top - radius + 'px';
        layer.append(ring);
        animate(ring, [
          { transform: 'scale(.025)', opacity: 0 },
          { opacity: delay ? .55 : 1, offset: .12 },
          { opacity: delay ? .3 : .58, offset: .55 },
          { transform: 'scale(1)', opacity: 0 }
        ], { duration, delay, fill: 'backwards' }, true);
      }
      for (const [label, bounds] of labels) {
        const dx = bounds.left + bounds.width / 2 - x;
        const dy = bounds.top + bounds.height / 2 - y;
        const delay = Math.hypot(dx, dy) / radius * duration;
        animate(label, [
          { transform: 'none', filter: 'none' },
          { transform: `translate(${Math.sign(dx) * 2}px, ${Math.sign(dy) * 3}px) skewX(-7deg) scaleY(1.13)`,
            filter: 'url(#ask-glyph-wave)', offset: .23 },
          { transform: 'translateY(-1px) skewX(4deg) scaleY(.94)', filter: 'url(#ask-glyph-wave)', offset: .56 },
          { transform: 'none', filter: 'none' }
        ], { duration: 330, delay, easing: 'ease-out' });
      }
    }

</script>
<template>
  <section ref="panel" class="ask-composer">
    <form class="askbar" @submit.prevent="ask()">
      <div class="askbar__combo">
        <textarea ref="box" v-model="query" class="workbench-input" rows="4" aria-label="问题" @input="resize"
          :placeholder="mode === 'query' ? '查询对象、事件和指标，查看可追溯的出处。' : '按支持证据、反面解释和缺口组织材料，供研究员研判。'"></textarea>
        <div v-if="sample" class="askbar__bottom"><div class="ask-switch"><div class="pilltab pilltab--slide">
          <button v-for="(label,key) in {query:'常规问询',deep:'深度研判'}" :key="key" type="button"
            :aria-pressed="mode === key" :disabled="busy" @click="mode = key; emit('clear')"><span class="ask-wave-label">{{ label }}</span></button>
        </div></div></div>
      </div>
      <button ref="sender" type="submit" class="ask-send" aria-label="发送问题" :disabled="busy"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6"/></svg></button>
    </form>
    <div class="asksamples">
      <button v-for="q in questions" :key="q" v-fade class="asksample" :disabled="busy" @click="ask(q)"><span class="ask-wave-label">{{ q }}</span></button>
    </div>
    <div class="toolbar workbench-controls">
      <button class="btn ask-tool" aria-label="清空问答" :disabled="busy" @click="clear"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m10 5v6m-4-6v6"/></svg></button>
      <button class="btn ask-tool" aria-label="历史问答" @click="emit('history')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></button>
    </div>
    <div ref="waves" class="ask-wave-layer" aria-hidden="true"></div>
  </section>
</template>
