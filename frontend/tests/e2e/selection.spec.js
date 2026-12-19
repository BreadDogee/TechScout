import {test,expect} from '@playwright/test';
test('buyer confirms profile and sees results',async({page})=>{await page.goto('/');await page.getByText('Выбрать параметры вручную', {exact:true}).click();await page.getByLabel('Я проверил(а) бюджет и условия').check();await page.getByRole('button',{name:'Получить подборку'}).click();await expect(page.getByRole('heading',{name:'Подходящие модели'})).toBeVisible();await expect(page.getByRole('article').first()).toBeVisible();});
test('empty result',async({page})=>{await page.goto('/');await page.getByText('Выбрать параметры вручную', {exact:true}).click();await page.getByLabel('Бюджет, ₽').fill('1');await page.getByLabel('Я проверил(а) бюджет и условия').check();await page.getByRole('button',{name:'Получить подборку'}).click();await expect(page.getByText('Нет вариантов по всем обязательным условиям.',{exact:false})).toBeVisible();});

test('advanced filters require NFC, exclude iOS and can be reset', async ({ page }) => {
  await page.goto('/');await page.getByText('Выбрать параметры вручную', {exact:true}).click();
  const ios = page.getByRole('radio', { name: 'iOS: Исключить', exact: true });
  await expect(ios).toBeHidden();
  await page.getByText('Дополнительные параметры', { exact: true }).click();
  const confirmation = page.getByLabel('Я проверил(а) бюджет и условия');
  await confirmation.check();
  await ios.press('Space');
  await expect(ios).toBeChecked();
  await expect(confirmation).not.toBeChecked();
  await page.getByRole('radio', { name: 'Оплата по NFC: Обязательно', exact: true }).press('Space');
  await confirmation.check();
  const pending = page.waitForResponse(response => response.url().endsWith('/api/v1/selections')
    && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Получить подборку' }).click();
  const selection = await (await pending).json();
  expect(selection.status).toBe('found');
  expect(selection.profile.filters.ios.mode).toBe('exclude');
  expect(selection.items.every(({ candidate }) => candidate.specs.os === 'android' && candidate.nfc_payment)).toBe(true);
  await expect(page.getByRole('article').first()).toBeVisible();
  await page.getByRole('button', { name: 'Сбросить параметры' }).click();
  await expect(page.getByRole('radio', { name: 'iOS: Неважно', exact: true })).toBeChecked();
  await expect(confirmation).not.toBeChecked();
});

test('charging threshold shows whether it is a minimum or a maximum', async ({ page }) => {
  await page.goto('/');await page.getByText('Выбрать параметры вручную', {exact:true}).click();
  await page.getByText('Дополнительные параметры', { exact: true }).click();
  const label = 'Мощность проводной зарядки';
  const threshold = page.getByRole('spinbutton', { name: new RegExp(label) });
  await expect(page.getByText(label, { exact: true })).toBeVisible();
  await expect(threshold).toHaveCount(0);
  await page.getByRole('radio', { name: label + ': Обязательно', exact: true }).press('Space');
  await expect(threshold).toHaveAccessibleName(label + ' от, Вт');
  await expect(threshold).toHaveValue('45');
  await threshold.fill('65');
  await page.getByRole('radio', { name: label + ': Исключить', exact: true }).press('Space');
  await expect(threshold).toHaveAccessibleName(label + ' меньше, Вт');
  await expect(threshold).toHaveValue('65');
});

test('an empty result offers separately labeled alternatives', async ({ page }) => {
  await page.goto('/');await page.getByText('Выбрать параметры вручную', {exact:true}).click();
  await page.getByLabel('Бюджет, ₽').fill('1');
  await page.getByLabel('Я проверил(а) бюджет и условия').check();
  await page.getByRole('button', { name: 'Получить подборку' }).click();
  await page.getByRole('button', { name: 'Показать ближайшие варианты' }).click();
  await expect(page.getByRole('heading', { name: 'Ближайшие варианты' })).toBeVisible();
  await expect(page.getByText('Что не совпало').first()).toBeVisible();
  await expect(page.getByText('Выше бюджета', { exact: false }).first()).toBeVisible();
  await expect(page.getByText('Сравнение моделей')).toHaveCount(0);
});

test('no price limit is an explicit choice and keeps the previous amount when turned off', async ({ page }) => {
  await page.goto('/');await page.getByText('Выбрать параметры вручную', {exact:true}).click();
  const budget = page.getByLabel('Бюджет, ₽');
  const unlimited = page.getByLabel('Без лимита по цене');
  const confirm = page.getByLabel('Я проверил(а) бюджет и условия');
  await budget.fill('12345');
  await confirm.check();
  await unlimited.check();
  await expect(budget).toHaveCount(0);
  await expect(confirm).not.toBeChecked();
  await confirm.check();
  const pending = page.waitForResponse(response => response.url().endsWith('/api/v1/selections')
    && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Получить подборку' }).click();
  const result = await (await pending).json();
  expect(result.profile.budget_rub).toBeNull();
  await expect(page.getByRole('article').first()).toBeVisible();
  await unlimited.uncheck();
  await expect(budget).toHaveValue('12345');
});

test('text search submits the interpreted facts without opening the manual form', async ({ page }) => {
  const filters = [{ fact: 'storage_gb', label: 'Объём памяти', operator: 'min', value: 128 }];
  await page.route('**/v1/profiles/interpretations', async route => {
    expect(route.request().postDataJSON().default_unlimited).toBe(true);
    await route.fulfill({ json: { budget_rub: null, confirmed: false, filters: {}, fact_filters: filters } });
  });
  await page.goto('/');
  await page.getByLabel('Что вам важно?').fill('Нужно не меньше 128 ГБ памяти');
  const selection = page.waitForRequest(request => request.url().endsWith('/api/v1/selections')
    && request.method() === 'POST');
  await page.getByRole('button', { name: 'Подобрать по описанию' }).click();
  expect((await selection).postDataJSON()).toMatchObject({ budget_rub: null, confirmed: true, fact_filters: filters });
  await expect(page.getByRole('heading', { name: 'Подходящие модели' })).toBeVisible();
  await expect(page.getByLabel('Я проверил(а) бюджет и условия')).toBeHidden();
});
