import { expect, test } from '@playwright/test';

import { signIn } from './helpers';

test('the accountant adds a doctor with commission and prepares the month', async ({ page }) => {
  await signIn(page, 'cashier'); // the accountant
  await page.goto('/accounting/employees');
  await page.getByTestId('add-employee').click();
  const name = `موظف ${Date.now() % 100000}`;
  await page.getByTestId('emp-name').fill(name);
  await page.getByTestId('emp-salary').fill('15000');
  await page.getByTestId('emp-doctor').click();
  await page.getByRole('option').first().click();
  // The owner's three options for materials, as radio buttons.
  await expect(page.getByTestId('materials-clinic')).toBeChecked();
  await page.getByTestId('materials-doctor').check();
  await page.getByTestId('save-employee').click();
  const row = page.getByTestId('employees').locator('tr', { hasText: name });
  await expect(row).toContainText('يتحملها الطبيب');

  await page.getByTestId('acc-tab-payroll').click();
  const runs = page.getByTestId('runs');
  // One payroll a month: open this month's if another test already prepared it.
  const month = new Date().toISOString().slice(0, 7);
  const label = `${month.slice(5)}/${month.slice(0, 4)}`;
  await page.waitForLoadState('networkidle'); // the list of months has loaded
  if (await runs.locator('tr', { hasText: label }).count()) await runs.locator('tr', { hasText: label }).click();
  else await page.getByTestId('create-run').click();
  await expect(page.getByTestId('run-view')).toBeVisible();
  if ((await page.getByTestId('run-status').innerText()) !== 'مسودة') return; // already approved earlier
  await page.getByRole('button', { name: 'إعادة الحساب' }).click();
  await expect(page.getByTestId('run-lines')).toContainText(name);
  await page.getByTestId('approve-run').click();
  await expect(page.getByTestId('run-status')).toHaveText('معتمدة');
});
