<script setup>
import { computed, ref, nextTick } from 'vue';
import { useNavigation, radarBoards } from './navigation.js';
const props = defineProps({ desktop: Boolean });
const nav = useNavigation();
const id = props.desktop ? 'radar-nav-desktop' : 'radar-nav-mobile';
const open = computed(() => nav.menu === id);
const trigger = ref(null);
const panel = ref(null);
function close() {
  if (open.value) nav.menu = '';
}
function leave(event) {
  if (props.desktop && event.pointerType === 'mouse' && !panel.value.contains(document.activeElement)) close();
}
async function focusFirst() {
  nav.menu = id;
  await nextTick();
  panel.value.querySelector('a')?.focus();
}
function escape(event) {
  if (!open.value) return;
  event.preventDefault();
  event.stopPropagation();
  close();
  trigger.value.focus({ preventScroll: true });
}
</script>

<template>
  <div class="workbench-radar-nav"
    @pointerenter="desktop && $event.pointerType === 'mouse' && (nav.menu = id)"
    @pointerleave="leave" @keydown.esc="escape"
    @focusout="!$event.currentTarget.contains($event.relatedTarget) && close()">
    <button class="workbench-nav-link" data-view="radar" type="button" :aria-expanded="open" :aria-controls="id" ref="trigger"
      :aria-current="nav.active === 'radar' ? 'page' : null"
      @click="nav.menu = desktop && $event.pointerType === 'mouse' || !open ? id : ''"
      @keydown.down.prevent="focusFirst"><svg v-if="!desktop" class="ic"  aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12.6l3.8-4.4 2.8 2.6 4.6-6"/><path d="M10.6 4.8h2.6v2.6"/></svg>态势总览<svg class="workbench-radar-chevron" aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m4 6 4 4 4-4"/></svg></button>
    <div class="workbench-radar-menu" :id="id" :hidden="!open" ref="panel">
      <div class="workbench-radar-links">
        <a v-for="[board, label] in radarBoards" :key="board" :data-radar-board="board"
          :href="'#/app/radar/' + board" :aria-current="nav.board === board ? 'page' : null"
          @click="close">{{ label }}</a>
      </div>
    </div>
  </div>
</template>
