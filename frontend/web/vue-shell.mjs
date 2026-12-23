import { createApp, WorkbenchLayout, h, isVNode, shallowRef, nextTick, pinia, createWebRouter } from './framework.mjs';

// Keep existing DOM nodes and their listeners alive until their page is migrated.
const LegacyNode = {
  props: ['element'],
  // A comment anchor keeps adjacent-sibling layout rules intact.
  render() { return null; },
  mounted() { this.$el.before(this.element); },
  beforeUnmount() { this.element.remove(); }
};

export const router = createWebRouter();

const content = shallowRef([]);
const keys = new WeakMap();
let sequence = 0;

export function asNodes(items) {
  return items.filter(Boolean).map(element => {
    if (isVNode(element)) return element;
    if (!keys.has(element)) keys.set(element, ++sequence);
    return h(LegacyNode, { key: keys.get(element), element });
  });
}

export function mountLayout(target, demo) {
  createApp({
    name: 'BioRadarWorkbench',
    setup: () => () => h(WorkbenchLayout, { demo }, { default: () => asNodes(content.value) })
  }).use(pinia).use(router).mount(target);
}

export function showContent(...nodes) {
  content.value = nodes.filter(Boolean);
  return nextTick();
}

export function watchRoute(change, initial) {
  router.isReady().then(() => {
    router.afterEach((_to, _from, failure) => {
      if (!failure) change();
    });
    initial();
  });
}
