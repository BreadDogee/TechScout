<script setup>
defineProps({ modelValue: { type: Object, required: true } });
const emit = defineEmits(['update:modelValue']);

const groups = [
  { title: 'Камеры', rows: [
    ['main_camera', 'Сильная основная камера'],
    ['telephoto', 'Сильный телеобъектив'],
    ['ultrawide', 'Сильная сверхширокоугольная камера'],
    ['front_camera', 'Хорошая фронтальная камера'],
  ] },
  { title: 'Экран', note: 'Можно выбрать несколько размеров.', rows: [
    ['screen_compact', 'Меньше 6,3″'],
    ['screen_medium', 'От 6,3″ до 6,6″'],
    ['screen_large', 'От 6,6″ до 6,8″'],
    ['screen_extra_large', 'От 6,8″'],
    ['low_pwm', 'Низкая глубина ШИМ (≤ 10%)'],
  ] },
  { title: 'Производительность и корпус', rows: [
    ['speed', 'Высокая производительность'],
    ['thermal_stability', 'Устойчивость к нагреву и троттлингу'],
    ['ram_management', 'Хорошее управление оперативной памятью'],
    ['os_responsiveness', 'Быстрая и отзывчивая ОС'],
    ['durability', 'Прочный корпус и дисплей'],
    ['speakers', 'Хороший звук из динамиков'],
  ] },
  { title: 'Автономность и зарядка', rows: [
    ['endurance', 'Долгая автономная работа'],
    ['wired_watts', 'Мощность проводной зарядки', { unit: 'Вт', max: 500, initial: 45 }],
    ['wireless_charging', 'Беспроводная зарядка'],
    ['wireless_watts', 'Мощность беспроводной зарядки', { unit: 'Вт', max: 500, initial: 15 }],
    ['reverse_charging', 'Реверсивная зарядка'],
  ] },
  { title: 'Функции и версия', rows: [
    ['nfc', 'Оплата по NFC'],
    ['infrared', 'ИК-порт'],
    ['lidar', 'LiDAR'],
    ['esim', 'eSIM'],
    ['fingerprint', 'Сканер отпечатка'],
    ['global', 'Глобальная версия'],
    ['ios', 'iOS'],
    ['support_years', 'Оставшийся срок обновлений', { unit: 'лет', max: 10, initial: 3 }],
  ] },
  { title: 'Класс смартфона', note: 'Можно выбрать несколько классов.', rows: [
    ['ultra_flagship', 'Ультрафлагман'],
    ['flagship', 'Флагман'],
    ['sub_flagship', 'Субфлагман'],
    ['budget', 'Бюджетный'],
  ] },
];

const modes = [
  { value: 'any', symbol: '–', label: 'Неважно' },
  { value: 'require', symbol: '✓', label: 'Обязательно' },
  { value: 'exclude', symbol: '✕', label: 'Исключить' },
];

function setMode(current, code, mode, numeric) {
  const filters = { ...current };
  if (mode === 'any') {
    delete filters[code];
  } else {
    filters[code] = numeric
      ? { mode, value: current[code]?.value ?? numeric.initial }
      : { mode };
  }
  emit('update:modelValue', filters);
}

function setValue(current, code, value) {
  emit('update:modelValue', {
    ...current,
    [code]: { ...current[code], value: value === '' ? null : Number(value) },
  });
}
</script>

<template>
  <details class="advanced-filters">
    <summary>
      Дополнительные параметры
      <span v-if="Object.keys(modelValue).length" class="filter-count">{{ Object.keys(modelValue).length }}</span>
    </summary>
    <p class="filter-guide">– Неважно · ✓ Обязательно · ✕ Исключить</p>
    <p class="filter-guide">Оценки качества — от 4 из 5. Если значение неизвестно, модель не проходит выбранное условие.</p>
    <p class="filter-guide">В этом подборе быстрая ОС — OriginOS или ColorOS, управление ОЗУ — OriginOS. Фильтр сильного телеобъектива исключает iPhone.</p>
    <button v-if="Object.keys(modelValue).length" class="filter-reset" type="button" @click="emit('update:modelValue', {})">
      Сбросить параметры
    </button>
    <div v-for="group in groups" :key="group.title" class="filter-section">
      <h3>{{ group.title }}</h3>
      <p v-if="group.note" class="filter-guide">{{ group.note }}</p>
      <fieldset v-for="[code, label, numeric] in group.rows" :key="code" class="filter-row">
        <legend class="filter-name">{{ label }}</legend>
        <div class="filter-controls">
          <label v-for="mode in modes" :key="mode.value" class="filter-mode">
            <input
              type="radio"
              :name="'filter-' + code"
              :value="mode.value"
              :checked="(modelValue[code]?.mode ?? 'any') === mode.value"
              :aria-label="label + ': ' + mode.label"
              @change="setMode(modelValue, code, mode.value, numeric)"
            >
            <span aria-hidden="true" :title="mode.label">{{ mode.symbol }}</span>
          </label>
          <label v-if="numeric && modelValue[code]" class="filter-limit">
            <span class="filter-comparison">{{ modelValue[code].mode === 'require' ? 'от' : 'меньше' }}</span>
            <input
              type="number" min="1" :max="numeric.max" :value="modelValue[code].value" required
              :aria-label="label + (modelValue[code].mode === 'require' ? ' от, ' : ' меньше, ') + numeric.unit"
              @input="setValue(modelValue, code, $event.target.value)"
            >
            <span>{{ numeric.unit }}</span>
          </label>
        </div>
      </fieldset>
    </div>
  </details>
</template>
