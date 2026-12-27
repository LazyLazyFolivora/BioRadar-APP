<script setup>
import { useNavigation } from './navigation.js';
const nav = useNavigation();
</script>
<template>
          <a class="workbench-nav-link" data-view="pulse" :aria-current="nav.active === 'pulse' ? 'page' : null"  href="#/app/pulse" aria-label="资讯"><svg class="ic" aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M1.5 8h2.6l1.8-4.4 3.2 8.8 1.8-4.4h3.6"/></svg><span class="lbl">资讯</span></a>
          <a class="workbench-nav-link" href="#/app/daily" aria-label="洞察报告" data-view="daily" :aria-current="nav.active === 'daily' ? 'page' : null" ><svg class="ic" aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 2.2h9v11.6h-9z"/><path d="M5.6 5.2h4.8M5.6 7.6h4.8M5.6 10h3.2"/></svg><span class="lbl">洞察报告</span></a>
          <a class="workbench-nav-link" data-view="calendar" :aria-current="nav.active === 'calendar' ? 'page' : null"  href="#/app/calendar" aria-label="关键日历"><svg class="ic" aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><rect x="2" y="3" width="12" height="11" rx="1.5"/><path d="M2 6.8h12M5.2 1.8v2.4M10.8 1.8v2.4"/></svg><span class="lbl">关键日历</span></a>
          <a class="workbench-nav-link" data-view="topics" :aria-current="nav.active === 'topics' ? 'page' : null"  href="#/app/topics" aria-label="专题"><svg class="ic" aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M8 1.8l6 3-6 3-6-3z"/><path d="M2 8.2l6 3 6-3M2 11.6l6 3 6-3"/></svg><span class="lbl">专题</span></a>
</template>
