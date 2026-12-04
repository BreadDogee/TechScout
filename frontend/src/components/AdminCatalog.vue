<script setup>
import { computed, ref } from 'vue';
import { request, validateResponse } from '../api/client.js';
import { configuration, editions, formatDate, maximumConfiguration, osSupport, price, securitySupport, segments } from '../catalog-format.js';
import { useAsyncState } from '../composables/useAsyncState.js';
import AsyncBoundary from './AsyncBoundary.vue';

const email = ref('admin@example.test');
const password = ref('');
const token = ref('');
const file = ref(null);
const kind = ref('catalog');
const query = ref('');
const pendingModel = ref(null);
const removed = ref('');
const researchName = ref('');
const researchProgress = ref('');
const researchFailures = ref([]);
const refreshing = ref(false);
const stopRefresh = ref(false);
const rowResearch = ref(null);

const auth = useAsyncState(body => request('/v1/auth/token', { method: 'POST', body, schema: 'TokenResponse' }));
const catalog = useAsyncState(async () => (await request('/v1/catalog')).map(row => validateResponse('Candidate', row)));
const imports = useAsyncState(body => request('/v1/imports', { method: 'POST', body, token: token.value, schema: 'ImportReport' }));
const report = useAsyncState(id => request('/v1/imports/' + id, { token: token.value, schema: 'ImportReport' }));
const exclusion = useAsyncState(id => request('/v1/catalog/' + encodeURIComponent(id), { method: 'PATCH', token: token.value }));
const sourceName = source => new URL(source).hostname;
const research = useAsyncState(name => request('/v1/catalog/research', {
  method: 'POST', token: token.value, body: { name }, schema: 'ResearchResult', timeoutMs: 195000,
}));

const models = computed(() => {
  const grouped = new Map();
  for (const row of catalog.data.value ?? []) {
    if (!grouped.has(row.model_id)) grouped.set(row.model_id, { ...row, configurations: [] });
    grouped.get(row.model_id).configurations.push(row);
  }
  for (const model of grouped.values()) {
    model.configurations.sort((a, b) => a.storage_gb - b.storage_gb || (a.ram_gb || 0) - (b.ram_gb || 0));
  }
  return [...grouped.values()].sort((a, b) => a.name.localeCompare(b.name) || a.region.localeCompare(b.region));
});

const visibleModels = computed(() => {
  const filter = query.value.trim().toLocaleLowerCase('ru');
  return models.value.filter(model => {
    const region = editions[model.region];
    return [model.name, region?.name, region?.code].some(value => value?.toLocaleLowerCase('ru').includes(filter));
  });
});

async function login() {
  const result = await auth.run({ email: email.value, password: password.value });
  password.value = '';
  if (!result) return;
  token.value = result.access_token;
  await catalog.run();
}

function logout() {
  token.value = '';
  imports.data.value = null;
  report.data.value = null;
  pendingModel.value = null;
  exclusion.error.value = null;
  removed.value = '';
  file.value = null;
  query.value = '';
  researchName.value = '';
  researchProgress.value = '';
  researchFailures.value = [];
  rowResearch.value = null;
  research.data.value = null;
  research.error.value = null;
}

async function addByName() {
  const name = researchName.value.trim();
  if (!name || research.loading.value || refreshing.value) return;
  researchProgress.value = '';
  researchFailures.value = [];
  if (await research.run(name)) {
    researchProgress.value = `${name} добавлен или обновлён в каталоге.`;
    await catalog.run();
  }
}

async function recheckModel(model) {
  if (research.loading.value || refreshing.value) return;
  rowResearch.value = { id: model.model_id, loading: true };
  researchProgress.value = '';
  const result = await research.run(model.name);
  if (result) await catalog.run();
  rowResearch.value = { id: model.model_id, loading: false, result, error: research.error.value?.message };
  research.data.value = null;
  research.error.value = null;
}

async function refreshCatalog() {
  if (research.loading.value || refreshing.value || !models.value.length) return;
  const names = [...new Set(models.value.map(model => model.name))];
  refreshing.value = true;
  stopRefresh.value = false;
  researchFailures.value = [];
  let updated = 0;
  let processed = 0;
  try {
    for (const name of names) {
      if (stopRefresh.value) break;
      researchProgress.value = `Проверяется ${processed + 1} из ${names.length} · ${name}`;
      if (await research.run(name)) updated++;
      else researchFailures.value.push({ name, reason: research.error.value.message });
      processed++;
    }
    researchProgress.value = `Проверено ${processed} из ${names.length} · обновлено ${updated}`;
    await catalog.run();
  } finally {
    research.data.value = null;
    research.error.value = null;
    refreshing.value = false;
  }
}

async function refreshReport() {
  const result = await report.run(imports.data.value.id);
  if (result?.status === 'completed') await catalog.run();
}

async function upload() {
  if (!file.value) return;
  const body = new FormData();
  body.append('file', file.value);
  body.append('kind', kind.value);
  if (await imports.run(body)) await refreshReport();
}

function askToExclude(model) {
  removed.value = '';
  exclusion.error.value = null;
  pendingModel.value = model;
}

async function excludeModel() {
  const model = pendingModel.value;
  if (!model || exclusion.loading.value) return;
  if (!await exclusion.run(model.model_id)) return;
  pendingModel.value = null;
  removed.value = model.name + ' исключён из новых подборок.';
  await catalog.run();
}
</script>

<template>
  <section>
    <h1>Управление каталогом</h1>
    <form v-if="!token" class="panel" @submit.prevent="login">
      <h2>Вход администратора</h2>
      <label>Почта<input v-model="email" type="email" autocomplete="username" required></label>
      <label>Пароль<input v-model="password" type="password" autocomplete="current-password" required></label>
      <button :disabled="auth.loading.value">Войти</button>
      <AsyncBoundary :loading="auth.loading.value" :error="auth.error.value"/>
    </form>

    <template v-else>
      <button type="button" :disabled="research.loading.value || refreshing" @click="logout">Выйти</button>
      <section class="panel">
        <h2>Добавление по названию</h2>
        <form @submit.prevent="addByName">
          <label>Название модели<input v-model="researchName" minlength="3" maxlength="100" placeholder="Например, OPPO Find X9 Pro" required></label>
          <button :disabled="research.loading.value || refreshing || researchName.trim().length < 3">Найти и добавить</button>
        </form>
        <AsyncBoundary v-if="!refreshing && !rowResearch?.loading" :loading="research.loading.value" :error="research.error.value" @retry="addByName"/>
        <p v-if="researchProgress" role="status">{{ researchProgress }}</p>
        <details v-if="research.data.value && !refreshing">
          <summary>Источники последнего обновления</summary>
          <ul>
            <li v-for="source in research.data.value.sources" :key="source">
              <a :href="source" target="_blank" rel="noopener noreferrer">{{ sourceName(source) }}</a>
            </li>
          </ul>
        </details>
      </section>
      <section class="panel">
        <h2>Модели в каталоге</h2>
        <button v-if="refreshing" type="button" :disabled="stopRefresh" @click="stopRefresh = true">Остановить после текущей модели</button>
        <button v-else type="button" :disabled="research.loading.value || !models.length" @click="refreshCatalog">Перепроверить весь каталог</button>
        <details v-if="researchFailures.length">
          <summary>Модели, которые не удалось обновить · {{ researchFailures.length }}</summary>
          <ul><li v-for="{ name, reason } in researchFailures" :key="name">{{ name }} — {{ reason }}</li></ul>
        </details>
        <label>Поиск по названию или региону<input v-model="query" type="search"></label>
        <p v-if="removed" role="status">{{ removed }}</p>
        <AsyncBoundary :loading="catalog.loading.value && !rowResearch?.loading" :error="catalog.error.value"
          :empty="!visibleModels.length" empty-message="Модели не найдены" @retry="catalog.run()">
          <ul class="admin-models">
            <li v-for="model in visibleModels" :key="model.model_id">
              <details class="admin-model-details">
                <summary>
                  <strong>{{ model.name }}</strong>
                  <small class="table-edition">
                    {{ editions[model.region]?.name || 'Регион не указан' }} · {{ maximumConfiguration(model) }}
                  </small>
                </summary>
                <dl class="admin-model-facts">
                  <div><dt>Класс</dt><dd>{{ segments[model.specs?.segment] || 'Не указан' }}</dd></div>
                  <div><dt>Обновления ОС</dt><dd>{{ osSupport(model.specs || {}) }}</dd></div>
                  <div><dt>Патчи безопасности</dt><dd>{{ securitySupport(model) }}</dd></div>
                </dl>
                <table class="admin-price-table">
                  <thead><tr><th scope="col">Конфигурация</th><th scope="col">Цена</th><th scope="col">Дата цены</th></tr></thead>
                  <tbody>
                    <tr v-for="offer in model.configurations" :key="offer.offer_id">
                      <td>{{ configuration(offer) }}</td>
                      <td>{{ price(offer) }}</td>
                      <td>{{ offer.price_reference === 'unverified' ? '—' : formatDate(offer.price_checked_on) || '—' }}</td>
                    </tr>
                  </tbody>
                </table>
                <button type="button" class="admin-recheck" :disabled="research.loading.value || refreshing"
                  @click="recheckModel(model)">Перепроверить модель</button>
                <template v-if="rowResearch?.id === model.model_id">
                  <p v-if="rowResearch.loading" role="status">Ищу характеристики, тесты и цены…</p>
                  <p v-else-if="rowResearch.error" role="alert">{{ rowResearch.error }}</p>
                  <template v-else-if="rowResearch.result">
                    <p role="status">
                      Проверено конфигураций модели — {{ rowResearch.result.report.accepted_count }}.
                      Свежих цен подтверждено — {{ rowResearch.result.priced_configurations }}.
                    </p>
                    <details v-if="rowResearch.result.sources.length">
                      <summary>Источники проверки</summary>
                      <div v-for="source in rowResearch.result.sources" :key="source">
                        <a :href="source" target="_blank" rel="noopener noreferrer">{{ sourceName(source) }}</a>
                      </div>
                    </details>
                  </template>
                </template>
              </details>
              <div v-if="pendingModel?.model_id === model.model_id">
                <p>Убрать эту версию из новых подборок?</p>
                <button type="button" :disabled="exclusion.loading.value" @click="excludeModel">Подтвердить</button>
                <button type="button" :disabled="exclusion.loading.value" @click="pendingModel = null">Отмена</button>
                <AsyncBoundary :loading="exclusion.loading.value" :error="exclusion.error.value" @retry="excludeModel"/>
              </div>
              <button v-else type="button" :disabled="exclusion.loading.value || refreshing || research.loading.value" @click="askToExclude(model)">Исключить</button>
            </li>
          </ul>
        </AsyncBoundary>
      </section>

      <details class="panel">
        <summary>Пакетный импорт CSV</summary>
        <p>Для загрузки готовой таблицы с моделями или предложениями. Одна строка соответствует одной конфигурации.</p>
        <form @submit.prevent="upload">
          <label>Вид данных<select v-model="kind"><option value="catalog">Каталог</option><option value="offers">Предложения</option></select></label>
          <label>Файл CSV в UTF-8, до 2 МБ<input type="file" accept=".csv,text/csv" required @change="file = $event.target.files[0]"></label>
          <button :disabled="imports.loading.value || report.loading.value || !file">Загрузить</button>
          <AsyncBoundary :loading="imports.loading.value" :error="imports.error.value" @retry="upload"/>
        </form>
        <section v-if="imports.data.value">
          <h3>Отчёт</h3>
          <button type="button" :disabled="report.loading.value" @click="refreshReport">Обновить статус</button>
          <AsyncBoundary :loading="report.loading.value" :error="report.error.value" @retry="refreshReport">
            <div v-if="report.data.value">
              <p role="status">{{ report.data.value.status }} · принято {{ report.data.value.accepted_count }} · отклонено {{ report.data.value.rejected_count }}</p>
              <ul><li v-for="row in report.data.value.rows" :key="row.row_number">Строка {{ row.row_number }}: {{ row.status }} {{ row.reason }}</li></ul>
            </div>
          </AsyncBoundary>
        </section>
      </details>
    </template>
  </section>
</template>
