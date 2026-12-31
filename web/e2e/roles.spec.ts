import { expect, test, type Page } from '@playwright/test';

import { signIn } from './helpers';

// 1.0 checks: every role opens every page and tab in its own menu. None may show an error page,
// a "not allowed" message, or call the server for something the role is not allowed to see.
const ROLES = ['admin', 'manager', 'reception', 'dr.reem', 'cashier'];

async function visit(page: Page, problems: string[], where: string) {
  await page.waitForLoadState('networkidle');
  for (const id of ['route-error', 'not-found', 'forbidden']) {
    if (await page.getByTestId(id).count()) problems.push(`${where}: ${id}`);
  }
  const generic = page.getByText(/حدث خطأ غير متوقع|Something went wrong/);
  if (await generic.count()) problems.push(`${where}: "something went wrong"`);
}

for (const user of ROLES) {
  test(`${user} opens every page and tab in their menu without errors`, async ({ page }) => {
    test.setTimeout(180_000);
    const problems: string[] = [];
    let visited = 0;
    page.on('response', (r) => {
      const u = new URL(r.url());
      if (!u.pathname.startsWith('/api/')) return;
      if (r.status() >= 500 || r.status() === 403) problems.push(`${page.url()} -> ${r.request().method()} ${u.pathname}${u.search}: ${r.status()}`);
    });
    page.on('pageerror', (e) => problems.push(`${page.url()}: page error ${e.message}`));
    await signIn(page, user);
    const links = await page.locator('nav a[href^="/"]').evaluateAll((as) => [...new Set(as.map((a) => a.getAttribute('href') as string))]);
    expect(links.length).toBeGreaterThan(1);
    const pages = links.filter((h) => h !== '/design');
    for (let k = 0; k < pages.length; k++) {
      const href = pages[k];
      await page.goto(href);
      await visit(page, problems, href);
      // Sub-pages of this page (Settings sections, each report): /settings/users, /reports/revenue...
      if (href !== '/') {
        const subs = await page.getByRole('main').locator(`a[href^="${href}/"]`).evaluateAll((as) => as.map((a) => a.getAttribute('href') as string));
        for (const s of subs) if (/^\/[a-z-]+\/[a-z-]+$/.test(s) && !pages.includes(s)) pages.push(s);
        const side = await page.locator(`a[href^="${href}/"]`).evaluateAll((as) => as.map((a) => a.getAttribute('href') as string));
        for (const s of side) if (/^\/[a-z-]+\/[a-z-]+$/.test(s) && !pages.includes(s)) pages.push(s);
      }
      const tabs = page.getByRole('main').getByRole('tab');
      const n = await tabs.count();
      for (let i = 0; i < n; i++) {
        const tab = tabs.nth(i);
        if (!(await tab.isVisible()) || (await tab.isDisabled())) continue;
        const name = (await tab.innerText()).trim();
        await tab.click();
        await visit(page, problems, `${href} [${name}]`);
        visited++;
      }
    }
    console.log(`${user}: ${pages.length} pages, ${visited} tabs`);
    expect(problems, problems.join('\n')).toEqual([]);
  });
}
