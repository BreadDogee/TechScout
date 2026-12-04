const rubles = new Intl.NumberFormat('ru-RU', { style: 'currency', currency: 'RUB', maximumFractionDigits: 2 });
const plurals = new Intl.PluralRules('ru');

export const segments = { ultra_flagship: 'Ультрафлагман', flagship: 'Флагман', sub_flagship: 'Субфлагман', budget: 'Бюджетный' };

export const editions = {
  cn: { code: 'CN', name: 'Китайская версия' },
  global: { code: 'GL', name: 'Глобальная версия' },
};

export function configuration({ ram_gb, storage_gb }) {
  const storage = storage_gb % 1024 === 0 ? `${storage_gb / 1024} ТБ` : `${storage_gb} ГБ`;
  return ram_gb ? `${ram_gb} ГБ ОЗУ / ${storage}` : storage;
}

export function maximumConfiguration(candidate) {
  const options = candidate.configurations || [];
  const best = options.reduce((current, option) => option.storage_gb > current.storage_gb
    || (option.storage_gb === current.storage_gb && (option.ram_gb || 0) > (current.ram_gb || 0)) ? option : current,
  candidate);
  return `До ${configuration(best)}`;
}

export function price(candidate) {
  if (candidate.price_reference === 'unverified') return 'Цена не подтверждена';
  const amount = rubles.format(Number(candidate.price_rub) + Number(candidate.delivery_rub));
  return ['ozon', 'ozon_listing', 'market_listing'].includes(candidate.price_reference) ? `≈ ${amount}` : amount;
}

export function formatYears(value) {
  if (!value) return 'Срок не указан';
  if (value === 1) return '1 год';
  return value <= 4 ? `${value} года` : `${value} лет`;
}

export function formatDate(value) {
  return value?.split('-').reverse().join('.');
}

export function osSupport({ os_update_generations: generations, os_update_years: years }) {
  if (!generations) return years ? formatYears(years) : 'срок не указан';
  const form = { one: 'поколение', few: 'поколения', many: 'поколений' }[plurals.select(generations)];
  return `${generations} ${form}`;
}

export function securitySupport(candidate) {
  const years = candidate.specs?.security_update_years;
  const until = formatDate(candidate.updates_until);
  if (years) return formatYears(years);
  return until ? `до ${until}` : 'срок не указан';
}
