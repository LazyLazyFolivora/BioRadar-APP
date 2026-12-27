<script setup>
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
const props = defineProps(['active','content','gateway','observe'])
defineEmits(['enter'])
const values = ref({ reconciled_sources: 32, required_sources: 37, net_originals: 1170624, atlas_objects: 649587, cited_originals: 554207 })
const date = ref('2026-12-15')
const snapshot = ref(true)
const formatter = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', dateStyle: 'short' })
let stopMotion
onMounted(() => { stopMotion = props.observe() })
onBeforeUnmount(() => stopMotion?.())
watch(() => props.active, (active, _, cleanup) => {
  if (!active) return
  const task = new AbortController()
  let pending = false
  async function refresh() {
    if (pending || document.hidden || task.signal.aborted) return
    pending = true
    try {
      const { data } = await props.gateway.request('public/data-holdings', { authenticated: false, signal: task.signal })
      if (task.signal.aborted) return
      const asOf = new Date(data?.as_of)
      if (!data?.as_of || !Number.isFinite(asOf.getTime()) ||
          Object.keys(values.value).some(k => !Number.isSafeInteger(data[k]) || data[k] < 0)) {
        snapshot.value = true
        return
      }
      values.value = Object.fromEntries(Object.keys(values.value).map(k => [k,data[k]]))
      date.value = formatter.format(asOf)
      snapshot.value = false
    } catch {
      if (!task.signal.aborted) snapshot.value = true
    } finally { pending = false }
  }
  refresh()
  const timer = setInterval(refresh, 300000)
  document.addEventListener('visibilitychange', refresh, { signal: task.signal })
  cleanup(() => { clearInterval(timer); task.abort() })
}, { immediate: true })
function scrollToSection(id) {
  document.getElementById(id)?.scrollIntoView({ block: 'start' })
}
function spotlight(event) {
  if (event.pointerType === 'touch') return
  const card = event.target.closest('.card,.domcard,.engrow,.hero__glass')
  if (!card) return
  const bounds = card.getBoundingClientRect()
  card.style.setProperty('--spot-x', (event.clientX - bounds.left) + 'px')
  card.style.setProperty('--spot-y', (event.clientY - bounds.top) + 'px')
}
</script>
<template>
  <iframe class="radar-background"  :src="active ? './radar-background.html?embed=home&amp;v=20261215-motion-restored' : undefined" title="官网雷达背景" aria-hidden="true" tabindex="-1"></iframe>
  <nav class="sitenav">
    <div><svg class="product-wordmark" role="img" aria-label="BioRadar"><use href="#bioradar-wordmark"/></svg>
      <span class="sitenav__sub">CHINA PHARMACEUTICAL UNIVERSITY THINK TANK</span></div>
    <div class="sitenav__links">
      <button data-scroll="sec-inv" @click="scrollToSection('sec-inv')">数据底座</button>
      <button data-scroll="sec-pos" @click="scrollToSection('sec-pos')">系统功能</button>
      <button data-scroll="sec-dom" @click="scrollToSection('sec-dom')">六大领域</button>
      <button data-scroll="sec-eng" @click="scrollToSection('sec-eng')">五大引擎</button>
    </div>
    <div class="sitenav__app" hidden>
      <button type="button" class="sitenav__app-btn">获取APP</button>
      <div class="sitenav__app-card">
        <img class="app-qr" alt="BioRadar APP 二维码" />
        <span class="app-qr__label">扫码下载 BioRadar APP</span>
      </div>
    </div>
  </nav>

  <header @pointermove="spotlight" class="hero hero--radar">
    <div class="hero__inner">
      <div class="hero__glass">
        <div class="eyebrow">中国药科大学智库 · BioRadar</div>
        <h1>追踪生物医药动态，<br />查阅原始资料</h1>
        <p class="hero__sub">关注临床试验、药品审评和公司公告的变化。打开情报卡，可查看出处和已保存的原文。</p>
        <div class="hero__meta">
          <button class="btn btn--accent enter-system" data-go="#/login" @click="$emit('enter')">进入系统</button>
        </div>
      </div>
    </div>
  </header>

  <section @pointermove="spotlight" class="sect" id="sec-inv">
    <div class="sect__t"><h2>数据底座</h2><span class="en" id="home-holdings-as-of" :title="snapshot ? '最近可用快照' : undefined">{{ date }} Fabric 实库核查</span></div>
    <div class="statband">
      <div class="card"><div class="card__lbl">数据来源核对进度</div><div class="big"><span class="cu" :data-n="values.reconciled_sources" data-holding="reconciled_sources">{{ values.reconciled_sources.toLocaleString('en-US') }}</span> / <span data-holding="required_sources">{{ values.required_sources.toLocaleString('en-US') }}</span></div><p>数字依次为与来源网站核对一致的采集入口数、必须采集的入口总数。</p></div>
      <div class="card"><div class="card__lbl">去重后的原始资料</div><div class="big"><span class="cu" :data-n="values.net_originals" data-holding="net_originals">{{ values.net_originals.toLocaleString('en-US') }}</span></div><p>只统计现行主文档。同一资料经不同方式采集时只算一份，附件和旧版单独统计。</p></div>
      <div class="card"><div class="card__lbl">研究档案</div><div class="big"><span class="cu" :data-n="values.atlas_objects" data-holding="atlas_objects">{{ values.atlas_objects.toLocaleString('en-US') }}</span></div><p>包括临床试验、药品审评受理号、药物、机构和疾病五类档案。</p></div>
      <div class="card"><div class="card__lbl">档案引用的原始资料</div><div class="big"><span class="cu" :data-n="values.cited_originals" data-holding="cited_originals">{{ values.cited_originals.toLocaleString('en-US') }}</span></div><p>统计研究档案引用了多少份原始资料，同一份资料的多个版本合计为一份。</p></div>
    </div>
  </section>

  <section @pointermove="spotlight" class="sect" id="sec-pos">
    <div class="sect__t"><h2>系统功能</h2></div>
    <p class="position-detail">可以按药物、试验、药品审评受理号或机构查找资料。</p>
    <div class="grid g3">
      <div class="card card--accent"><div class="card__lbl">看到了哪些变化</div>
        <p>浏览试验登记变更、监管名单新增等已发布动态。</p></div>
      <div class="card card--accent"><div class="card__lbl">到哪里看原文</div>
        <p>从情报卡查看出处和原文摘录。有前后版本时，可以核对具体改动。</p></div>
      <div class="card card--accent"><div class="card__lbl">资料核对到哪一步</div>
        <p>查看情报已有的核验状态，以及重点数据来源的核对进度。</p></div>
    </div>
  </section>

  <section @pointermove="spotlight" class="sect" id="sec-dom">
    <div class="sect__t"><h2>六大领域</h2></div>
    <div class="grid g3" id="homeDomains">
      <article v-for="domain in content.domains" :key="domain.name" class="domcard">
        <h3>{{ domain.name }}</h3><p>{{ domain.theme }}</p>
      </article>
    </div>
  </section>

  <section @pointermove="spotlight" class="sect" id="sec-eng">
    <div class="sect__t"><h2>五大引擎</h2></div>
    <div id="homeEngines">
      <article v-for="[name,role,detail] in content.engines" :key="name" class="engrow">
        <span class="n">{{ name }}</span><span class="r">{{ role }}</span><span class="d">{{ detail }}</span>
      </article>
    </div>
  </section>

  <footer class="sitefoot">
    BioRadar · 中国药科大学智库
  </footer>
</template>
