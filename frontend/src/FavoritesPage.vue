<script setup>
defineProps(['daily','entries'])
defineEmits(['remove'])
</script>
<template>
  <p class="prov">共 {{ daily.length + entries.length }} 条 · 收藏保存在当前浏览器</p>
  <div v-if="!daily.length && !entries.length" class="favorite-empty">
    <slot name="empty"/>
    <a class="btn" href="#/app/pulse">浏览资讯</a>
  </div>
  <div v-else class="favorite-list">
    <article v-for="item in daily" :key="item.id || item.date + item.title" class="saved-card favorite-story">
      <img class="favorite-photo" :src="'./news-research.webp'" alt="生物医药研发示意图">
      <div class="favorite-story__body">
        <h2><button class="feed__ttl workbench-story-link" @click="item.open()"> {{ item.title }}</button></h2>
        <p class="prov">洞察报告 · {{ item.date }}</p>
      </div>
      <div class="toolbar workbench-controls">
        <button class="btn" @click="item.open()">证据卷宗</button>
        <button class="btn" @click="$emit('remove',item,$event.currentTarget)">取消收藏</button>
      </div>
    </article>
    <div v-for="entry in entries" :key="entry.key"><slot :item="entry.item"/></div>
  </div>
</template>
