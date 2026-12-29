import { expect, test } from '@playwright/test';

import { signIn } from './helpers';

test('the accountant enters an expense with VAT and the books balance', async ({ page }) => {
  await signIn(page, 'cashier'); // the accountant
  await page.goto('/accounting');
  await expect(page.getByTestId('ov-bank')).toBeVisible();
  await page.getByTestId('new-expense').click();
  await page.getByTestId('expense-category').click();
  await page.getByRole('option', { name: /5210/ }).click();
  await page.getByTestId('expense-supplier').fill('الشركة السعودية للكهرباء');
  await page.getByTestId('expense-net').fill('1000');
  await page.getByTestId('expense-vat-15').click();
  await expect(page.getByTestId('expense-vat')).toHaveValue('150.00');
  await expect(page.getByTestId('save-expense')).toBeDisabled(); // VAT needs the supplier's VAT number
  await page.getByTestId('expense-vat-no').fill('300000000000003');
  await page.getByTestId('save-expense').click();
  await expect(page.getByTestId('expense-form')).toHaveCount(0);

  await page.getByTestId('acc-tab-expenses').click();
  await expect(page.getByTestId('expenses')).toContainText('الشركة السعودية للكهرباء');

  await page.getByTestId('acc-tab-journal').click();
  await expect(page.getByTestId('journal')).toContainText(/مصروف/);

  await page.getByTestId('acc-tab-reports').click();
  await page.getByTestId('acc-report-trial_balance').click();
  await expect(page.getByTestId('report-view')).toContainText('ميزان المراجعة');
  await expect(page.getByTestId('report-view')).toContainText(/الفرق/);
});

test('reception does not see accounting', async ({ page }) => {
  await signIn(page, 'reception');
  await expect(page.locator('a[href="/accounting"]')).toHaveCount(0);
  await page.goto('/accounting');
  await expect(page.getByTestId('forbidden')).toBeVisible();
});
