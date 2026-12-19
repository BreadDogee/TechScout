<script setup>
import {computed,nextTick,ref,reactive} from 'vue';
import {request} from './api/client.js';
import {useAsyncState} from './composables/useAsyncState.js';
import AsyncBoundary from './components/AsyncBoundary.vue';
import AdvancedFilters from './components/AdvancedFilters.vue';
import ResultCarousel from './components/ResultCarousel.vue';
import AdminCatalog from './components/AdminCatalog.vue';

const tab=ref('buyer'), text=ref(''), profile=reactive({
  budget_rub: 80000,
  min_storage_gb: 128,
  priorities: [],
  filters: {},
  confirmed: false,
});
const unlimitedBudget = ref(false);
const resultPanel = ref(null);
const activeFlow = ref(null);
const interpretation=useAsyncState(body=>request('/v1/profiles/interpretations',{method:'POST',body,schema:'Profile',timeoutMs:100000}));
const selection=useAsyncState((body,key)=>request('/v1/selections',{method:'POST',body,key,schema:'Selection',
  timeoutMs:body.live_check ? 46000 : 12000}));
const alternatives = useAsyncState(id => request('/v1/selections/' + id + '/alternatives', { schema: 'AlternativeResults' }));
const alternativeSelection = ref(null);
const searching = computed(() => interpretation.loading.value || selection.loading.value);
const interpretationError = computed(() => activeFlow.value === 'text' ? interpretation.error.value : null);
let lastBody,lastKey;
async function interpret() {
  activeFlow.value = 'text';
  alternativeSelection.value = null;
  selection.data.value = null;
  selection.error.value = null;
  const pending = interpretation.run({ text: text.value, default_unlimited: true });
  await nextTick();
  resultPanel.value?.focus({ preventScroll: true });
  resultPanel.value?.scrollIntoView({ block: 'start' });
  const parsed = await pending;
  if (!parsed) return;
  await submitSelection({ ...parsed, confirmed: true });
}
function edit(){profile.confirmed=false;}
function setFilters(filters) {
  profile.filters = filters;
  edit();
}
async function select() {
  activeFlow.value = 'manual';
  await submitSelection({
    ...profile,
    budget_rub: unlimitedBudget.value ? null : profile.budget_rub,
    filters: { ...profile.filters },
  });
}
async function submitSelection(body) {
  alternativeSelection.value = null;
  lastBody = body;
  lastKey = crypto.randomUUID();
  await selection.run(lastBody, lastKey);
}
function retrySelection() {
  if (interpretationError.value) return interpret();
  if (lastKey) return selection.run(lastBody, lastKey);
}
function showAlternatives() {
  const id = selection.data.value?.id;
  if (!id) return;
  alternativeSelection.value = id;
  return alternatives.run(id);
}
</script>
<template>
<header><div class="brand">TechScout <span>учебный проект</span></div><nav aria-label="Разделы"><button :class="{active:tab==='buyer'}" @click="tab='buyer'">Подбор</button><button :class="{active:tab==='admin'}" @click="tab='admin'">Управление данными</button></nav></header>
<main>
<section v-if="tab==='buyer'">
 <div class="hero"><p class="eyebrow">ПОДБОР СМАРТФОНА</p><h1>Телефон под ваши задачи</h1></div>
 <form class="panel" @submit.prevent="interpret">
  <h2>Подбор по описанию</h2>
  <label for="need">Что вам важно?</label>
  <textarea id="need" v-model="text" maxlength="1000" required placeholder="Например: кремний-углеродный аккумулятор и сильный ширик"></textarea>
  <button class="primary" :disabled="!text.trim() || searching">Подобрать по описанию</button>
  <p class="phone-note">Если сумма не указана, поиск идёт без лимита цены.</p>
 </form>
 <details class="panel manual-selection">
  <summary>Выбрать параметры вручную</summary>
  <form @submit.prevent="select">
  <div class="form-grid">
    <div>
      <label v-if="!unlimitedBudget">Бюджет, ₽<input type="number" min="1" max="10000000" step="0.01" required v-model.number="profile.budget_rub" @input="edit"></label>
      <label class="check"><input type="checkbox" v-model="unlimitedBudget" @change="edit"> Без лимита по цене</label>
    </div>
    <label>Минимум памяти, ГБ<input type="number" min="0" max="2048" required v-model.number="profile.min_storage_gb" @input="edit"></label>
  </div>
  <AdvancedFilters :model-value="profile.filters" @update:model-value="setFilters" />
  <label class="check confirm"><input type="checkbox" v-model="profile.confirmed" required> Я проверил(а) бюджет и условия</label>
  <button class="primary" :disabled="!profile.confirmed || searching">Получить подборку</button>
  </form>
 </details>
 <section v-if="activeFlow" ref="resultPanel" class="panel result-panel" tabindex="-1">
  <h2>Подходящие модели</h2>
  <AsyncBoundary :loading="searching" :error="interpretationError || selection.error.value"
    :empty="selection.data.value?.status === 'empty'" :empty-message="selection.data.value?.relax_hint || 'Нет подходящих вариантов'" @retry="retrySelection">
    <template #empty>
      <p v-if="selection.data.value?.profile.unverified_requests?.length">
        Не удалось подтвердить: {{ selection.data.value.profile.unverified_requests.join(', ') }}.
      </p>
      <template v-if="selection.data.value?.profile.scenario !== 'no_throttle'">
        <p>Измените условия или посмотрите, какие модели ближе всего к ним.</p>
        <button type="button" :disabled="alternatives.loading.value" @click="showAlternatives">Показать ближайшие варианты</button>
      </template>
    </template>
    <ResultCarousel v-if="selection.data.value?.items.length" :key="selection.data.value.id"
      :items="selection.data.value.items" />
  </AsyncBoundary>
  <div v-if="alternativeSelection && alternativeSelection === selection.data.value?.id" class="alternative-results">
    <h3>Ближайшие варианты</h3>
    <AsyncBoundary :loading="alternatives.loading.value" :error="alternatives.error.value"
      :empty="alternatives.data.value?.items.length === 0" empty-message="С учётом исключений ближайших моделей тоже нет." @retry="showAlternatives">
      <ResultCarousel v-if="alternatives.data.value?.items.length" :key="alternativeSelection"
        :items="alternatives.data.value.items" />
    </AsyncBoundary>
  </div>
 </section>
</section>
<AdminCatalog v-show="tab === 'admin'" />
</main><footer>TechScout · демонстрационный стенд · не магазин</footer>
</template>
