<script setup>
import { computed, ref, watch } from 'vue';
import { configuration, editions, osSupport, price, securitySupport, segments } from '../catalog-format.js';

const props = defineProps({
  candidate: { type: Object, required: true },
  mismatches: { type: Array, default: () => [] },
  requestMatches: { type: Array, default: () => [] },
  tradeoffs: { type: Array, default: () => [] },
  regionalEditions: { type: Array, default: () => [] },
  dismissible: Boolean,
});
defineEmits(['dismiss']);

const activeRegion = ref(props.candidate.region);
watch(() => props.candidate.offer_id, () => { activeRegion.value = props.candidate.region; });
const variants = computed(() => [{
  candidate: props.candidate, request_matches: props.requestMatches, tradeoffs: props.tradeoffs,
}, ...props.regionalEditions.filter(item => item.candidate.region !== 'kr')]
  .sort((a, b) => ['cn', 'global'].indexOf(a.candidate.region) - ['cn', 'global'].indexOf(b.candidate.region)));
const active = computed(() => variants.value.find(item => item.candidate.region === activeRegion.value) || variants.value[0]);
const candidate = computed(() => active.value.candidate);
const imageUrl = computed(() => candidate.value.specs?.image_url
  || variants.value.find(item => item.candidate.specs?.image_url)?.candidate.specs.image_url);
const matches = computed(() => active.value.request_matches);
const caveats = computed(() => [...props.mismatches, ...active.value.tradeoffs]);
const numbers = new Intl.NumberFormat('ru-RU');
const duration = minutes => `${Math.floor(minutes / 60)} ч ${String(minutes % 60).padStart(2, '0')} мин`;
const edition = computed(() => editions[candidate.value.region]);
const specs = computed(() => candidate.value.specs || {});
const supportEstimate = computed(() => /^(Ориентир|По обзору)/.test(specs.value.support_notes || ''));
const facts = computed(() => {
  const s = specs.value;
  const format = (value, unit) => value ? numbers.format(value) + ' ' + unit : null;
  return [
    ['Процессор', s.chipset],
    ['Автономность', s.endurance_minutes && !matches.value.some(({ label }) => label === 'Автономность')
      ? duration(s.endurance_minutes) : null],
    ['Аккумулятор', format(s.battery_mah, 'мА·ч')],
    ['eSIM', s.esim == null ? null : s.esim ? 'Есть' : 'Нет'],
    ['Пик яркости HDR', format(s.peak_hdr_nits, 'нит')],
    ['AnTuTu 11', s.antutu_11 ? numbers.format(s.antutu_11) : null],
    ['Geekbench 6 · 1 / все ядра', s.geekbench_6_multi
      ? [s.geekbench_6_single, s.geekbench_6_multi].filter(Boolean).map(value => numbers.format(value)).join(' / ') : null],
  ].filter(([, value]) => value);
});
const nanoReview = computed(() => {
  try {
    const url = new URL(candidate.value.source_url);
    if (url.origin === 'https://nanoreview.net' && /^\/(ru|en)\/phone\/[a-z\d-]+$/.test(url.pathname)) return url.href;
  } catch {
    return null;
  }
  return null;
});
const catalogSource = computed(() => {
  try {
    const url = new URL(candidate.value.source_url);
    return url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
});
</script>

<template>
  <article class="result">
    <div v-if="dismissible || edition || variants.length > 1" class="phone-card-controls">
      <div v-if="variants.length > 1" class="phone-edition edition-switch" role="group" aria-label="Региональная версия">
        <button v-for="item in variants" :key="item.candidate.region" type="button"
          :aria-pressed="item.candidate.region === activeRegion"
          :title="editions[item.candidate.region]?.name || 'Регион не указан'"
          @click="activeRegion = item.candidate.region">{{ editions[item.candidate.region]?.code || '—' }}</button>
      </div>
      <div v-else-if="edition" class="phone-edition">
        <span class="edition-code" aria-hidden="true">{{ edition.code }}</span>
        <span>{{ edition.name }}</span>
      </div>
      <button v-if="dismissible" class="result-dismiss" type="button" :aria-label="'Скрыть ' + candidate.name"
        title="Скрыть карточку" @click="$emit('dismiss')"><span aria-hidden="true">×</span></button>
    </div>
    <div class="phone-result-heading">
      <div class="phone-thumbnail" aria-hidden="true">
        <span>📱</span>
        <img v-if="imageUrl" :key="imageUrl" :src="imageUrl" alt="" loading="lazy"
          referrerpolicy="no-referrer" @error="$event.target.hidden = true">
      </div>
      <div>
        <p v-if="candidate.specs?.segment" class="eyebrow">{{ segments[candidate.specs.segment] }}</p>
        <h3>{{ candidate.name }}</h3>
        <strong class="phone-price">{{ price(candidate) }}</strong>
        <p v-if="candidate.price_checked_on && ['ozon', 'ozon_listing', 'market_listing'].includes(candidate.price_reference)" class="phone-note">
          Цена актуальна на {{ candidate.price_checked_on.split('-').reverse().join('.') }}
        </p>
        <p v-else-if="candidate.is_demo && !candidate.price_reference" class="phone-note">Учебная цена</p>
      </div>
    </div>
    <p><strong class="phone-spec-label">Конфигурация в подборке:</strong> {{ configuration(candidate) }}<span v-if="candidate.specs?.os_skin"> · {{ candidate.specs.os_skin }}</span><span v-if="candidate.specs?.screen_inches"> · {{ numbers.format(candidate.specs.screen_inches) }}″</span></p>
    <p v-if="candidate.configurations?.length > 1" class="phone-note">
      Память этой версии: {{ candidate.configurations.map(configuration).join(' · ') }}
    </p>
    <div v-if="matches.length" class="request-details">
      <h4>По вашему запросу</h4>
      <dl>
        <div v-for="{ label, value, source_url } in matches" :key="label + value">
          <dt>{{ label }}</dt><dd>
            {{ value }}
            <a v-if="source_url" :href="source_url" target="_blank" rel="noopener noreferrer">Источник</a>
          </dd>
        </div>
      </dl>
    </div>
    <div v-if="caveats.length" class="mismatch-list">
      <strong>{{ mismatches.length ? 'Что не совпало' : 'Что учесть' }}</strong>
      <ul><li v-for="reason in caveats" :key="reason">{{ reason }}</li></ul>
    </div>
    <dl v-if="facts.length || specs.wifi_endurance_minutes" class="phone-facts">
      <div v-for="[label, value] in facts" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
      <div v-if="specs.wifi_endurance_minutes && specs.wifi_endurance_source">
        <dt>Веб-сёрфинг по Wi‑Fi</dt>
        <dd>
          <a :href="specs.wifi_endurance_source" target="_blank" rel="noopener noreferrer">{{ duration(specs.wifi_endurance_minutes) }}</a>
        </dd>
      </div>
    </dl>
    <div class="support-summary">
      <p>Обновления ОС — {{ osSupport(specs) }}</p>
      <p>Патчи безопасности — {{ securitySupport(candidate) }}</p>
      <p v-if="supportEstimate">
        <a v-if="specs.support_policy_url" :href="specs.support_policy_url" target="_blank" rel="noopener noreferrer">{{ specs.support_notes }}</a>
        <span v-else>{{ specs.support_notes }}</span>
      </p>
    </div>
    <a v-if="nanoReview" :href="nanoReview" target="_blank" rel="noopener noreferrer">Все характеристики на NanoReview</a>
    <a v-else-if="catalogSource" :href="catalogSource" target="_blank" rel="noopener noreferrer">Источник характеристик</a>
  </article>
</template>
