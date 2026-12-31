import { expect, request, test, type APIRequestContext } from '@playwright/test';

import { required, signIn } from './helpers';

/** A doctor writes a quotation for a new patient and sends it to reception (through the API). */
async function bill(baseURL: string | undefined, price: string) {
  const api: APIRequestContext = await request.newContext({ baseURL, ignoreHTTPSErrors: true });
  const login = async (u: string) => ({ Authorization: `Bearer ${(await (await api.post('/api/auth/login', { data: { username: u, password: 'Clinic-dev-2026' } })).json()).access_token}` });
  const desk = await login('reception');
  const dr = await login('dr.reem');
  // The doctor's own patient (a doctor bills only their patients): registered with her as usual doctor.
  const me = await (await api.get('/api/auth/me', { headers: dr })).json();
  const mine = (await (await api.get('/api/doctors', { headers: desk })).json()).find((d: { user_id: number | null }) => d.user_id === me.id);
  const pt = await (await api.post('/api/patients', { headers: desk, data: { ...required(), name_ar: `مريض فواتير ${Date.now() % 100000}`, allow_duplicate: true, default_doctor_id: mine.id } })).json();
  const svc = (await (await api.get('/api/services', { headers: dr })).json()).find((s: { sale_price: string }) => Number(s.sale_price) >= 200);
  let q = await (await api.post('/api/quotations', { headers: dr, data: { patient_id: pt.id, lines: [{ service_id: svc.id, price }] } })).json();
  q = await (await api.post(`/api/quotations/${q.id}/send-to-reception`, { headers: dr, data: { version: q.version } })).json();
  const po = await (await api.get(`/api/payment-orders/${q.order_id}`, { headers: desk })).json();
  await api.dispose();
  return { patientId: pt.id as number, order: po as { id: number; order_no: string; patient_share: string } };
}

test('a part payment issues an invoice for what was paid; the rest is paid later from the account', async ({ page, baseURL }) => {
  const { patientId, order } = await bill(baseURL, '1000');
  await signIn(page, 'reception');
  await page.goto('/billing/inbox');
  await page.getByTestId(`collect-${order.id}`).click();
  await page.getByTestId('amount-0').fill('300');
  await expect(page.getByTestId('to-balance')).toContainText(/300/);
  await page.getByTestId('confirm-collect').click();
  await expect(page.getByTestId('bill-remaining')).toBeVisible();
  await page.keyboard.press('Escape');

  await page.goto(`/patients/${patientId}/billing`);
  const row = page.getByTestId(`bill-${order.order_no}`);
  await expect(row).toBeVisible();
  await page.getByTestId(`pay-bill-${order.id}`).click();
  await page.getByTestId('confirm-collect').click();
  await expect(page.getByTestId('issued-invoice-no')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('unpaid-bills')).toHaveCount(0);
});

test('pay later, then the cashier closes the rest with a reason', async ({ page, baseURL }) => {
  const { patientId, order } = await bill(baseURL, '500');
  await signIn(page, 'reception');
  await page.goto('/billing/inbox');
  await page.getByTestId(`collect-${order.id}`).click();
  await page.getByTestId('amount-0').fill('0');
  await page.getByTestId('confirm-collect').click();
  await expect(page.getByTestId('bill-owed')).toBeVisible();

  await page.context().clearCookies();
  await signIn(page, 'cashier');
  await page.goto(`/patients/${patientId}/billing`);
  await page.getByTestId(`close-bill-${order.id}`).click();
  await page.getByTestId('close-reason').fill('سماح من الإدارة');
  await page.getByTestId('confirm-close').click();
  await expect(page.getByTestId('unpaid-bills')).toHaveCount(0);
  await expect(page.getByTestId('account-balance')).toContainText('0.00');
});

test('the accountant corrects a part-paid bill and the invoice goes out by WhatsApp', async ({ page, baseURL }) => {
  const { order } = await bill(baseURL, '400');
  await signIn(page, 'reception');
  await page.goto('/billing/inbox');
  await page.getByTestId(`collect-${order.id}`).click();
  await page.getByTestId('amount-0').fill('100');
  await page.getByTestId('confirm-collect').click();
  await page.getByRole('button', { name: /فتح الفاتورة|Open invoice/ }).click();
  await page.waitForURL(/\/billing\/invoice\/\d+/); // the screen loads when first opened
  const url = page.url();

  await page.context().clearCookies();
  await signIn(page, 'cashier'); // the accountant (owner, 2026-12-02)
  await page.goto(url.replace(/^https?:\/\/[^/]+/, ''));
  await page.getByTestId('correct-invoice').click();
  await expect(page.getByText(/يصحح الفاتورة المبدئية كلها|corrects the whole bill/)).toBeVisible();
  await page.getByTestId('correct-price-0').fill('350');
  await page.getByTestId('correct-reason').fill('السعر المتفق عليه 350');
  await page.getByTestId('confirm-correct').click();
  await expect(page.getByTestId('correct-done')).toBeVisible();
  await page.getByTestId('open-corrected').click();
  await expect(page.getByTestId('invoice-links')).toContainText(/INV-/);

  await page.getByTestId('wa-invoice').click();
  await expect(page.getByTestId('wa-invoice-text')).toContainText('تجد الفاتورة أدناه');
  await expect(page.getByTestId('wa-invoice-pdf')).toBeVisible();
  await page.context().route('https://wa.me/**', (r) => r.fulfill({ body: 'WhatsApp' })); // no internet in tests
  const popup = page.waitForEvent('popup');
  await page.getByTestId('wa-invoice-open').click();
  expect((await popup).url()).toMatch(/wa\.me\/9665\d{8}\?text=/);
});
