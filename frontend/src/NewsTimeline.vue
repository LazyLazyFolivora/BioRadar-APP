<script setup>
defineProps({ groups: Array })
</script>

<template>
  <section v-for="[date, cards] in groups" :key="date" class="pulse-day">
    <header class="pulse-day__heading"><h2>{{ date }}</h2><span>{{ cards.length }} 条</span></header>
    <div class="pulse-day__entries"><slot :cards="cards" /></div>
  </section>
</template>
