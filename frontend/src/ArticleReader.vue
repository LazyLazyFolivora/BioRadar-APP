<script setup>
defineProps({ related: Object })
</script>
<template>
  <div class="article-layout">
    <article class="article-reading"><slot /></article>
    <aside v-if="related" class="article-related">
      <h2>相关资讯</h2>
      <div class="article-related__body">
        <p v-if="related.loading" class="prov">正在查找相关资讯…</p>
        <p v-else-if="related.error" role="status">{{ related.error }}
          <button v-if="related.retry" type="button" class="btn" @click="related.retry">重试</button>
        </p>
        <ul v-else class="article-related__list">
          <li v-for="entry in related.items" :key="entry.href">
            <span class="article-related__meta">{{ entry.meta }}</span>
            <a :href="entry.href">{{ entry.title }}</a>
          </li>
        </ul>
      </div>
    </aside>
  </div>
</template>
