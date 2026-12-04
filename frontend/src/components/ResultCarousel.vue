<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import PhoneResult from './PhoneResult.vue';

const props = defineProps({ items: { type: Array, required: true } });
const track = ref(null);
const restore = ref(null);
const dismissed = ref(new Set());
const canGoBack = ref(false);
const canGoForward = ref(false);
const visibleItems = computed(() => props.items.filter(item => !dismissed.value.has(item.candidate.offer_id)));
let observer;

function updateArrows() {
  const element = track.value;
  canGoBack.value = !!element && element.scrollLeft > 2;
  canGoForward.value = !!element && element.scrollWidth - element.clientWidth - element.scrollLeft > 2;
}

function scrollCards(direction) {
  const element = track.value;
  const [first, second] = element.children;
  if (!second) return;
  const step = second.offsetLeft - first.offsetLeft;
  const index = Math.round(element.scrollLeft / step) + direction;
  element.scrollTo({
    left: index * step,
    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
  });
}

async function dismiss(offerId) {
  const index = visibleItems.value.findIndex(item => item.candidate.offer_id === offerId);
  dismissed.value.add(offerId);
  await nextTick();
  const remaining = track.value?.querySelectorAll('.result-dismiss');
  if (remaining?.length) {
    remaining[Math.min(index, remaining.length - 1)].focus({ preventScroll: true });
  } else {
    restore.value?.focus({ preventScroll: true });
  }
}

async function restoreCards() {
  dismissed.value.clear();
  await nextTick();
  track.value?.querySelector('.result-dismiss')?.focus({ preventScroll: true });
}

onMounted(() => {
  observer = new ResizeObserver(updateArrows);
  observer.observe(track.value);
  updateArrows();
});
onBeforeUnmount(() => observer?.disconnect());
watch(visibleItems, updateArrows, { flush: 'post' });
</script>

<template>
  <div class="result-carousel">
    <button v-if="canGoBack || canGoForward" class="result-arrow result-prev" type="button"
      aria-label="Предыдущая карточка" :disabled="!canGoBack" @click="scrollCards(-1)">
      <span aria-hidden="true">‹</span>
    </button>
    <div ref="track" class="result-track" @scroll.passive="updateArrows">
      <PhoneResult v-for="item in visibleItems" :key="item.candidate.offer_id"
        :candidate="item.candidate" :request-matches="item.request_matches" :mismatches="item.mismatches"
        :tradeoffs="item.tradeoffs" :regional-editions="item.editions"
        dismissible @dismiss="dismiss(item.candidate.offer_id)" />
    </div>
    <button v-if="canGoBack || canGoForward" class="result-arrow result-next" type="button"
      aria-label="Следующая карточка" :disabled="!canGoForward" @click="scrollCards(1)">
      <span aria-hidden="true">›</span>
    </button>
    <p v-if="!visibleItems.length" class="notice">
      Все карточки скрыты.
      <button ref="restore" type="button" @click="restoreCards">Вернуть карточки</button>
    </p>
  </div>
</template>
