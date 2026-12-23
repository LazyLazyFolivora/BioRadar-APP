<script setup>
import WorkbenchNav from './WorkbenchNav.vue';
defineProps({ demo: Boolean });
import { useNavigation } from './navigation.js';
const nav = useNavigation();
</script>
<template>
  <WorkbenchNav :demo="demo" />
      <main class="page" id="view" :data-page="nav.page">
        <div id="daily-view" :hidden="nav.page !== 'daily'" >
        <header class="report-head">
          <h1>洞察报告</h1>
          <div id="report-modes" class="pilltab report-modes" role="group" aria-label="报告周期"></div>
        </header>
        <div class="report-layout">
          <aside class="report-tools">
            <div class="report-glass" id="report-wizard" hidden></div>
            <details class="report-rail report-history" open>
              <summary>往期报告</summary>
              <nav id="report-history" aria-label="往期报告"></nav>
            </details>
          </aside>
          <div class="report-reading" id="daily"></div>
        </div>
        </div>
        <div id="mobile-view" :hidden="nav.page === 'daily'"><slot /></div>
      </main>
</template>
