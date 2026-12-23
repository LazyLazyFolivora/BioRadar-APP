<script setup>
defineProps({ options: Array, selected: String })
defineEmits(['select'])
</script>

<template>
  <div class="calendar-filters" role="group" aria-label="节点筛选">
    <button v-for="[key, label] in options" :key="key" type="button"
      :aria-pressed="selected === key" @click="$emit('select', key)">{{ label }}</button>
  </div>
</template>
