<script setup>
defineProps({ item: Object, kind: String, labels: Array, date: String, source: String, docId: [String, Number] })
defineEmits(['read', 'evidence'])
</script>

<template>
  <component :is="kind === 'report' ? 'h2' : 'h3'">
    <button class="feed__ttl workbench-story-link" type="button" :data-pulse-document="docId" @click="$emit('read')">{{ item.title }}</button>
  </component>
  <slot />
  <p v-if="item.lead || item.summary" class="pulse-card__summary">{{ item.lead || item.summary }}</p>
  <div v-if="labels.length || source || date || item.version_id" class="pulse-card__meta">
    <div v-if="labels.length" class="pulse-card__labels">
      <span v-for="([label, style], index) in labels" :key="index" class="tag" :class="style">{{ label }}</span>
    </div>
    <div v-if="source || date || item.version_id" class="pulse-card__source">
      <p v-if="source">{{ source }}</p>
      <time v-if="date" :datetime="date">{{ date }}</time>
      <button v-if="item.version_id" type="button" class="pulse-card__evidence" @click="$emit('evidence')">查看原件</button>
    </div>
  </div>
</template>
