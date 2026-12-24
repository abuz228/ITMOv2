import { expect, test } from '@playwright/test';

const successfulResponse = { output: { type: 'bug', confidence: 0.99 } };
const issue = {
  title: 'Кнопка «Сохранить» не работает',
  body: 'Форма остаётся открытой.',
};

async function fillIssue(page) {
  await page.getByLabel('Заголовок заявки').fill(issue.title);
  await page.getByLabel('Описание заявки').fill(issue.body);
}

test('показывает форму и выводит результат после отправки с клавиатуры', async ({ page }) => {
  await page.route('**/api/classify', async (route) => {
    expect(route.request().method()).toBe('POST');
    expect(route.request().postDataJSON()).toEqual(issue);
    await route.fulfill({ json: successfulResponse });
  });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Проверка метки GitHub Issue' })).toBeVisible();
  await expect(page.getByLabel('Заголовок заявки')).toBeEmpty();
  await expect(page.getByLabel('Описание заявки')).toBeEmpty();
  await expect(page.getByRole('heading', { name: 'Рекомендуемая метка' })).toHaveCount(0);
  await fillIssue(page);
  await page.keyboard.press('Tab');
  const submit = page.getByRole('button', { name: 'Определить метку' });
  await expect(submit).toBeFocused();
  await expect(submit).toHaveCSS('outline-style', 'solid');
  await expect(submit).toHaveCSS('outline-width', '3px');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Рекомендуемая метка' })).toBeVisible();
  await expect(page.getByText('bug', { exact: true })).toBeVisible();
  await expect(page.getByText(/Уверенность модели — 99\s?%/)).toBeVisible();
});

test('пустой заголовок и пробелы вызывают ошибку без запроса', async ({ page }) => {
  let requests = 0;
  await page.route('**/api/classify', async (route) => {
    requests += 1;
    await route.fulfill({ json: successfulResponse });
  });
  await page.goto('/');
  const submit = page.getByRole('button', { name: 'Определить метку' });
  await submit.click();
  await expect(page.getByText('Введите заголовок заявки')).toBeVisible();
  const titleField = page.getByLabel('Заголовок заявки');
  await expect(titleField).toBeFocused();
  await titleField.fill('   ');
  await submit.click();
  await expect(page.getByText('Введите заголовок заявки')).toBeVisible();
  expect(requests).toBe(0);
});

test('загрузка блокирует повторную отправку кликом и Enter', async ({ page }) => {
  let requests = 0;
  let release;
  const delayedResponse = new Promise((resolve) => { release = resolve; });
  await page.route('**/api/classify', async (route) => {
    requests += 1;
    await delayedResponse;
    await route.fulfill({ json: successfulResponse });
  });
  await page.goto('/');
  await fillIssue(page);
  const submit = page.getByRole('button', { name: /Определить метку|Определяем метку/ });
  const bounds = await submit.boundingBox();
  await page.mouse.dblclick(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);

  try {
    await expect(submit).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Определяем метку…' })).toBeVisible();
    await page.getByLabel('Заголовок заявки').press('Enter');
    expect(requests).toBe(1);
  } finally {
    release();
  }

  await expect(page.getByText('bug', { exact: true })).toBeVisible();
  await expect(submit).toBeEnabled();
  expect(requests).toBe(1);
});

test('пустой ответ виден, введённые данные сохранены', async ({ page }) => {
  await page.route('**/api/classify', (route) => route.fulfill({ json: { output: null } }));
  await page.goto('/');
  await fillIssue(page);
  await page.getByRole('button', { name: 'Определить метку' }).click();
  await expect(page.getByText('Классификатор не вернул метку')).toBeVisible();
  await expect(page.getByLabel('Описание заявки')).toHaveValue(issue.body);
});

test('после ошибки можно повторить проверку с теми же данными', async ({ page }) => {
  const message = 'Не удалось проверить заявку. Попробуйте ещё раз.';
  let requests = 0;
  await page.route('**/api/classify', async (route) => {
    requests += 1;
    if (requests === 1) {
      await route.fulfill({ status: 502, json: { message } });
      return;
    }
    await route.fulfill({ json: successfulResponse });
  });
  await page.goto('/');
  await fillIssue(page);
  const submit = page.getByRole('button', { name: 'Определить метку' });
  await submit.click();
  await expect(page.getByText(message)).toBeVisible();
  await expect(page.getByLabel('Заголовок заявки')).toHaveValue(issue.title);
  await submit.click();
  await expect(page.getByText('bug', { exact: true })).toBeVisible();
  await expect(page.getByText(message)).toHaveCount(0);
});

test('форма помещается по ширине на телефоне', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto('/');
  await expect(page.getByLabel('Заголовок заявки')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Определить метку' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
