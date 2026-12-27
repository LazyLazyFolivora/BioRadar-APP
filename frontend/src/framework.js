import { createPinia, defineStore } from 'pinia';
import { createRouter, createWebHashHistory } from 'vue-router';
export { createApp, h, isVNode, shallowRef, nextTick, onMounted, onBeforeUnmount, reactive, ref, computed } from 'vue';
export { default as CalendarFilters } from './CalendarFilters.vue';

export const pinia = createPinia();
export const useCalendar = defineStore('calendar', {
  state: () => ({ month: null, day: '', type: '', gridOpen: false })
});

// Preserve existing hash links and delegate rendering to the workbench outlet.
export function createWebRouter() {
  const routes = {
    home: '/home', login: '/login', ask: '/app/pulse/ask',
    column: '/app/pulse/column/:column', article: '/app/pulse/:article',
    research: '/app/topics/research/:research', radar: '/app/radar/:board',
    module: '/app/:page', fallback: '/:pathMatch(.*)*'
  };
  return createRouter({
    history: createWebHashHistory(),
    routes: Object.entries(routes).map(([name, path]) => ({ name, path, component: { render: () => null } }))
  });
}

export { useNavigation, radarBoards } from './navigation.js';
export { default as WorkbenchLayout } from './WorkbenchLayout.vue';
export { render, Fragment } from 'vue';
export { default as NewsCard } from './NewsCard.vue';
export { default as NewsTimeline } from './NewsTimeline.vue';
export { default as EvidenceList } from './EvidenceList.vue';
export { default as ArticleReader } from './ArticleReader.vue';
export { default as PortalColumns } from './PortalColumns.vue';
export { default as AskComposer } from './AskComposer.vue';
export { default as TopicEditorial } from './TopicEditorial.vue';
export { default as FavoritesPage } from './FavoritesPage.vue';
export { default as ReportReader } from './ReportReader.vue';
export { default as JournalReader } from './JournalReader.vue';
export { default as ReportHistory } from './ReportHistory.vue';
export { default as SituationPage } from './SituationPage.vue';
export { default as AboutPage } from './AboutPage.vue';
export { default as HomePage } from './HomePage.vue';
export { default as LoginPage } from './LoginPage.vue';
