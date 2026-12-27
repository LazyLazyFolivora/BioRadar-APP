<script setup>
defineProps(['groups','mode','journals','selected'])
defineEmits(['select'])
</script>
<template>
  <button v-for="issue in journals" :key="issue.id" class="report-nav-item" :data-journal="issue.id"
    :aria-current="selected === issue.id ? 'date' : undefined" @click="$emit('select',issue)">{{ issue.month }} · {{ issue.title }}</button>
  <details v-for="group in groups" :key="mode+group.month" class="report-history-group" :data-month="group.month" :data-mode="mode" :open="group.open">
    <summary class="report-history-month"><span>{{ group.label }}</span><span class="report-history-count">{{ group.items.length }} 期</span></summary>
    <div class="report-history-issues">
      <button v-for="item in group.items" :key="item.start" class="report-nav-item" :data-period="item.start"
        :aria-label="item.caption" :aria-current="item.current ? 'date' : undefined" @click="$emit('select',item.date)">{{ item.label }}</button>
    </div>
  </details>
</template>
