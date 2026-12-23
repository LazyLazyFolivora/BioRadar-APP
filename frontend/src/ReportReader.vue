<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
const props = defineProps(['title','period','summary','fields','date','wizard','favorites','evidenceIds','sourceLine','extra','demo'])
defineEmits(['open','evidence','bookmark'])
const paper = ref(null)
const limits = ref(props.fields.map(() => 5))
const metrics = [[props.summary.total,'收录事件'],[props.summary.withEvidence,'可查来源'],[props.summary.coveredFields,'覆盖栏目']]
const highlights = props.summary.highlights.map(card => {
  const field = props.fields.find(f => f.cards.includes(card))
  return { card, label: [field.label, card.nature !== '事实' && card.nature].filter(Boolean).join(' · ') }
})
// Number only visible references, sharing one entry per evidence ID.
const manuscript = computed(() => {
  const refs = new Map()
  const sections = props.fields.map((field,index) => field.cards.slice(0,limits.value[index]).map(card => {
    const date = card.issueDate ?? props.date
    const citations = [...props.evidenceIds(card)].map(id => {
      if (!refs.has(id)) {
        const source = card.references?.find(r => r.id === id)?.source ?? card.source
        refs.set(id, { id, card, number: refs.size + 1, label: [source,card.title].filter(Boolean).join(' · ') })
      }
      return refs.get(id)
    })
    return { card, date, citations, line: [props.sourceLine(card),'收录于 ' + date].filter(Boolean).join(' · ') }
  }))
  return { sections, references: [...refs.values()] }
})
onMounted(() => props.wizard.mount(paper.value, props.fields))
onBeforeUnmount(() => props.wizard.clear())
</script>
<template>
  <header class="report-cover">
    <div class="report-cover-content">
      <h2>生物医药{{ title }}</h2>
      <p class="report-cover-date">{{ period.start.replaceAll('-', '.') }} — {{ period.end.replaceAll('-', '.') }}</p>
      <ul class="report-stats" aria-label="本期统计">
        <li v-for="[value,label] in metrics" :key="label"><strong>{{ value.toLocaleString('zh-CN') }}</strong><span>{{ label }}</span></li>
      </ul>
    </div>
    <figure class="report-photo">
      <img :src="'./report-lab-blue.webp'" alt="">
      <figcaption class="report-cover-credit"><a class="report-photo-credit" href="https://commons.wikimedia.org/wiki/File:Biology_Lab_Equipment_(46805967884).jpg" target="_blank" rel="noopener noreferrer">NIH NCATS / Daniel Soñé</a></figcaption>
    </figure>
  </header>
  <section class="report-guide">
    <h3>本期导读</h3>
    <ul><li v-for="{card,label} in highlights" :key="card.id">
      <span class="report-domain">{{ label }}</span>
      <button class="report-card-title" @click="$emit('open',card)">{{ card.title }}</button>
    </li></ul>
  </section>
  <slot name="notice"/>
  <article ref="paper" class="card report-manuscript">
    <section v-for="(field,i) in fields" :key="field.key" :id="'report-section-'+field.key" class="report-field" tabindex="-1">
      <header class="report-field-heading"><h2>{{ field.label }}</h2><span class="prov">{{ field.cards.length }} 条</span></header>
      <section v-for="{card,date,citations,line} in manuscript.sections[i]" :key="card.id" class="report-passage">
        <div class="report-card-top">
          <h3><button class="report-card-title" @click="$emit('open',card)">{{ card.title }}</button></h3>
          <button class="bookmark" :data-bookmark="card.id" :aria-pressed="favorites.has(card.id)"
            :aria-label="favorites.has(card.id) ? '取消收藏' : '收藏情报'" @click="$emit('bookmark',card,date)">
            <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5h8v11l-4-2.8-4 2.8z"/></svg>
          </button>
        </div>
        <p v-if="card.summary" class="report-analysis">{{ card.summary }}</p>
        <div class="report-byline">
          <slot name="badges" :card="card"/><span>{{ line }}</span>
          <button v-for="c in citations" :key="c.id" class="askcite" :aria-label="'查看参考文献 '+c.number" @click="$emit('evidence',c.id,card)">[{{ c.number }}]</button>
        </div>
      </section>
      <button v-if="limits[i] < field.cards.length" class="report-more" @click="limits[i] += 20">查看更多{{ field.label }}资讯（剩余 {{ field.cards.length - limits[i] }} 条）</button>
    </section>
    <details v-if="manuscript.references.length" class="report-references">
      <summary>参考文献与原件</summary>
      <ol><li v-for="r in manuscript.references" :key="r.id"><button class="report-card-title" @click="$emit('evidence',r.id,r.card)">{{ r.label }}</button></li></ol>
    </details>
  </article>
  <p v-if="extra" class="prov">另有 {{ extra }} 条待归入上述领域。</p>
  <p v-if="demo" class="prov">联调样例 · 来源于业务截图和移动端离线材料，期次与证据编号仅用于演示。</p>
</template>
