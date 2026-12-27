<script setup>
defineProps({ sources: Array })
defineEmits(['version'])
function safeHref(href) {
  if (!href) return null
  try {
    const url = new URL(href, location.href)
    return ['http:', 'https:'].includes(url.protocol) ? url.href : null
  } catch { return null }
}
</script>

<template>
  <summary>证据与原件（{{ sources.length }}）</summary>
  <section v-for="(source, index) in sources" :id="'source-' + index" :key="index" tabindex="-1" class="card evidence-section">
    <h4>[{{ index + 1 }}] {{ source.label || source.source_name || '参考来源' }}</h4>
    <p v-if="source.support_note" class="prov">{{ source.support_note }}</p>
    <div class="source-actions">
      <template v-for="(entry, number) in source.reader_sources" :key="number">
        <a v-if="safeHref(entry?.url)" class="btn btn--accent" :href="safeHref(entry.url)" target="_blank" rel="noopener noreferrer">{{ entry.title || entry.name || '原始来源' }}</a>
      </template>
      <button v-if="source.version_id || source.evidence_version_id" type="button" class="btn"
        @click="$emit('version', source.version_id || source.evidence_version_id)">查看版本存证</button>
    </div>
  </section>
</template>
