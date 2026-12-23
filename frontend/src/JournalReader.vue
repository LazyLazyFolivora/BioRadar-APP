<script setup>
import { ref, watch } from 'vue'
const props = defineProps(['issue','fetchPdf'])
const url = ref(''), error = ref(''), retry = ref(0)
watch([() => props.issue.id, retry], async ([id], _, cleanup) => {
  const task = new AbortController()
  error.value = ''
  url.value = ''
  let blobUrl
  cleanup(() => {
    task.abort()
    if (blobUrl) URL.revokeObjectURL(blobUrl)
  })
  try {
    const pdf = await props.fetchPdf(id, task.signal)
    if (!task.signal.aborted) url.value = blobUrl = URL.createObjectURL(pdf)
  } catch (e) {
    if (!task.signal.aborted) error.value = e.message || '月刊加载失败'
  }
}, { immediate: true })
</script>
<template>
  <section class="card report-journal">
    <header class="report-journal-header">
      <div><p class="report-journal-period">{{ issue.month.slice(0,4) }} 年 {{ Number(issue.month.slice(5)) }} 月</p><h2>{{ issue.title }}</h2></div>
      <div class="report-journal-actions">
        <template v-if="url">
          <a class="btn" :href="url" target="_blank" rel="noopener noreferrer">在新标签页打开 PDF</a>
          <a class="btn" :href="url" :download="issue.id+'.pdf'">下载 PDF</a>
        </template>
      </div>
    </header>
    <div class="report-journal-viewer" :aria-busy="!url && !error">
      <iframe v-if="url" class="report-pdf-reader" :src="url" :title="issue.title+' PDF 阅读器'"></iframe>
      <div v-else-if="error" role="status" class="callout"><p>{{ error }}</p><button class="btn" @click="retry++">重试</button></div>
      <div v-else class="loading-status" role="status">正在加载月刊 PDF…</div>
    </div>
  </section>
</template>
