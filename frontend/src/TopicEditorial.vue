<script setup>
defineProps(['lead','published','official','groups','hasDocument'])
defineEmits(['select','read'])
const name = entry => entry.label || entry.title || entry.name
const date = entry => (entry.latest_report?.published_at || entry.latest_report?.disclosed_date_cst || '').slice(0, 10)
</script>
<template>
  <div v-if="lead" class="topic-editorial">
    <section class="topic-editorial-lead">
      <h2>本期推荐专题</h2>
      <img class="topic-photo" :src="'./news-research.webp'"  alt="生物医药研发示意图">
      <button class="topic-card-title workbench-story-link" @click="$emit('select',lead.topic_id)">{{ name(lead) }}</button>
      <p>{{ lead.latest_report.title }}</p>
      <p v-if="lead.latest_report.lead || lead.latest_report.summary">{{ lead.latest_report.lead || lead.latest_report.summary }}</p>
      <p v-if="date(lead)" class="prov">{{ date(lead) }}</p>
      <div class="topic-lead-actions"><button class="btn" @click="$emit('read',lead.latest_report)">查看简报与证据</button></div>
    </section>
    <section>
      <h2>最近更新</h2>
      <ul class="topic-editorial-list">
        <li v-for="entry in published.slice(0,5)" :key="entry.topic_id">
          <button class="workbench-story-link" @click="$emit('select',entry.topic_id)">{{ entry.latest_report.title }}</button>
          <p v-if="date(entry)" class="prov">{{ date(entry) }}</p>
        </li>
      </ul>
    </section>
  </div>
  <section v-if="official.length" class="topic-editorial-group">
    <h2>官方专题</h2>
    <ul class="topic-editorial-list">
      <li v-for="entry in official" :key="entry.topic_id">
        <button class="workbench-story-link" @click="$emit('select',entry.topic_id)">{{ name(entry) }}</button>
        <p v-if="date(entry)" class="prov">{{ date(entry) }}</p>
      </li>
    </ul>
  </section>
  <section v-for="[group,items] in groups" :key="group" class="topic-editorial-group">
    <h2>{{ group }}</h2>
    <ul class="topic-editorial-list">
      <li v-for="(entry,index) in items" :key="entry.topic_id">
        <button class="topic-card-title workbench-story-link" @click="$emit('select',entry.topic_id)">{{ name(entry) }}</button>
        <p class="prov">{{ entry.latest_report?.title || '暂无简报' }}</p>
        <p v-if="date(entry)" class="prov">{{ date(entry) }}</p>
        <template v-if="index === 0 && entry.latest_report">
          <p v-if="entry.latest_report.lead || entry.latest_report.summary" class="topic-group-summary">{{ entry.latest_report.lead || entry.latest_report.summary }}</p>
          <button v-if="hasDocument(entry.latest_report)" class="workbench-story-link" @click="$emit('read',entry.latest_report)">查看简报与证据</button>
        </template>
        <slot name="follow" :entry="entry"/>
      </li>
    </ul>
  </section>
</template>
