<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount } from 'vue'
const props = defineProps(['flow','drawer'])
const emit = defineEmits(['report'])
const { systems, sources, streamLabels, sourceLevels, mechanismExample } = props.flow
const stage = ref(), canvas = ref(), tooltip = ref(), directory = ref()
const mechanism = ref(false)
const steps = computed(() => mechanism.value ? props.flow.mechanismStages : props.flow.stages)
const state = reactive({
  step: 0, source: -1, hit: false,
  systems: systems.map(() => ({ active: false, status: '待执行' }))
})
const note = computed(() => state.source < 0 ? steps.value[state.step] : sources[state.source])
const lifetime = new AbortController()
let animation
onMounted(() => {
  animation = props.flow.mountFlow({
    stage: stage.value, canvas: canvas.value, tooltip: tooltip.value,
    drawer: props.drawer, signal: lifetime.signal, state
  })
})
onBeforeUnmount(() => lifetime.abort())
function changeCase(next) {
  if (mechanism.value === next) return
  mechanism.value = next
  directory.value.open = false
  animation.restart(next)
}
function explore(index) {
  directory.value.open = true
  Array.from(directory.value.querySelectorAll('details')).forEach((group,i) => { group.open = i === index })
  animation.restart(mechanism.value,index)
}
</script>
<template>
  <section class="about-workflow-section">
    <div class="about-flow">
      <h1>发现重要变化，把依据交给研究员</h1>
      <div class="pilltab pilltab--slide about-case-selector" role="group" aria-label="演示案例">
        <button v-for="(label,i) in ['临床登记变更','机制证据评估']" :key="label"
          :aria-pressed="mechanism === Boolean(i)" @click="changeCase(Boolean(i))">{{ label }}</button>
      </div>
      <article class="about-case-report">
        <h2>{{ mechanism ? mechanismExample.title : 'NCT07028268 预计完成日期推迟' }}</h2>
        <p>{{ mechanism ? '样例显示相关性线索，材料仍不足以验证因果。' : '主要完成日期由 2025 年 12 月调整至 2026 年 12 月。登记未说明推迟原因。' }}</p>
        <div class="about-case-actions">
          <button v-if="mechanism" class="btn btn--accent" @click="emit('report','mechanism')">查看声明与证据缺口</button>
          <template v-else>
            <button class="btn btn--accent" @click="emit('report')">查看证据卷宗</button>
            <button class="btn" @click="emit('report','trial-07028268-prior')">上一版原件摘录</button>
            <button class="btn" @click="emit('report','trial-07028268-current')">当前版原件摘录</button>
          </template>
        </div>
      </article>
      <div ref="stage" class="evidence-flow-stage" :data-step="state.step" :data-exploring="String(state.source >= 0)">
        <canvas ref="canvas" class="evidence-flow-canvas" aria-hidden="true"></canvas>
        <button v-for="([label],i) in sources" :key="label" class="evidence-flow-input" :style="{top: sourceLevels[i]*100+'%'}"
          :aria-pressed="state.source === i" @click="explore(i)">{{ label }}</button>
        <span class="evidence-flow-atlas-label">{{ mechanism ? '同一机制声明 · 演示样例' : '同一试验 · NCT07028268' }}</span>
        <div class="evidence-flow-change" :hidden="!state.hit">
          <strong>{{ mechanism ? '评估机制证据' : '发现变更' }}</strong>
          <span>{{ mechanism ? '有相关性线索 · 因果待验证' : '预计完成 2025-12 → 2026-12' }}</span>
        </div>
        <button class="evidence-flow-result" aria-label="查看资讯卡与证据卷宗" @click="emit('report',mechanism ? 'mechanism' : undefined)">
          <span class="evidence-flow-card-icon" aria-hidden="true"><i></i><i></i><i></i></span>
          <span class="evidence-flow-result-label">资讯卡</span>
        </button>
        <div ref="tooltip" class="evidence-flow-tooltip" hidden></div>
      </div>
      <div class="evidence-flow-systems">
        <div v-for="([name,role],i) in systems" :key="name" :data-active="String(state.systems[i].active)">
          <strong>{{ name }}</strong><span>{{ role }}</span><small class="about-system-status">{{ state.systems[i].status }}</small>
        </div>
      </div>
      <p class="evidence-flow-note"><strong>{{ note[0] }}</strong><span>{{ note[1] }}<template v-if="state.source >= 0"> 图中展示 {{ streamLabels[state.source].length }} 条采集通道。</template></span></p>
      <ol class="evidence-flow-static"><li v-for="[title,description] in steps" :key="title"><strong>{{ title }}</strong><p>{{ description }}</p></li></ol>
      <details ref="directory" class="evidence-source-list">
        <summary>查看信息源</summary>
        <details v-for="([label],i) in sources" :key="label">
          <summary>{{ label }} · {{ streamLabels[i].length }} 条</summary>
          <ul><li v-for="source in streamLabels[i]" :key="source">{{ source }}</li></ul>
        </details>
      </details>
    </div>
  </section>
</template>
