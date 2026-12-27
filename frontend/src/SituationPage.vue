<script setup>
import { ref, shallowRef, onMounted, onBeforeUnmount, nextTick } from 'vue'
const props = defineProps(['assets','mountCharts','initialView','connected','refresh'])
const emit = defineEmits(['viewChange'])
const names = ['1 类新药','2 类药品','FDA CDER','复方药物']
const host = ref(null)
const root = shallowRef(null)
const current = ref(props.initialView)
const publication = props.assets.db.publication
let charts
onMounted(async () => {
  // Retain the existing isolated chart stylesheet and keyboard focus behaviour.
  root.value = host.value.attachShadow({ mode: 'open' })
  const style = document.createElement('style')
  style.textContent = props.assets.css
  root.value.append(style)
  await nextTick()
  if (!host.value) return
  charts = props.mountCharts(root.value, props.assets)
  charts.render(current.value)
})
onBeforeUnmount(() => charts?.dispose())
function select(index) {
  if (!charts || current.value === index) return
  charts.render(index)
  current.value = index
  emit('viewChange', index)
}
</script>
<template>
  <div ref="host"></div>
  <Teleport v-if="root" :to="root">
    <section class="situation" aria-labelledby="situation-title">
      <header class="page-head">
        <h1 id="situation-title">态势总览</h1>
        <div class="pill" role="group" aria-label="数据视图">
          <button v-for="(name,index) in names" :key="name" type="button"
            :aria-pressed="current === index" @click="select(index)">{{ name }}</button>
        </div>
      </header>
      <div class="source-status" id="source-status">
        <span class="quiet">{{ publication ? '后台发布快照 · ' + publication.date :
          connected ? '本地底表快照 · 当前网关未提供态势接口' : '本地底表快照' }}</span>
        <button v-if="publication" type="button" class="subtle" @click="refresh()">刷新数据</button>
      </div>
      <div id="content"></div>
      <footer class="coverage" id="coverage"></footer>
      <dialog class="dialog" id="dialog" aria-labelledby="dialog-title">
        <div class="panel-head">
          <h2 id="dialog-title"></h2>
          <form method="dialog"><button class="subtle">关闭</button></form>
        </div>
        <div id="dialog-content"></div>
      </dialog>
    </section>
    <div id="chart-tip" class="chart-tip" role="tooltip" hidden></div>
  </Teleport>
</template>
