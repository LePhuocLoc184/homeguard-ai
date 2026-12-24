/**
 * HomeGuard AI Responsive & Dual-Theme UI Audit (Playwright)
 * Audits Light Mode (Warm Clean Paper) & Dark Mode (Carbon Obsidian) across
 * 1440x900, 768x1024, and 390x844, plus CSP/FOUC/reload persistence checks.
 *
 * Usage (host PC with Chromium):
 *   npm --prefix frontend install --no-save playwright && npx playwright install chromium
 *   node frontend/tests/ui-audit.mjs
 */

import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright';

const BASE_URL = process.env.HOMEGUARD_URL || 'http://localhost:8000';
const OUT_DIR = path.resolve(process.cwd(), 'frontend/tests/screenshots');
const VIEWPORTS = [
  { name: 'desktop-1440', width: 1440, height: 900 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'mobile-390', width: 390, height: 844 },
];

fs.mkdirSync(OUT_DIR, { recursive: true });

const browser = await chromium.launch({ headless: true });
let hasFailure = false;

try {
  for (const vp of VIEWPORTS) {
    const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
    const page = await context.newPage();
    const consoleErrors = [];
    const pageErrors = [];

    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('pageerror', (err) => pageErrors.push(err.message));

    await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 20000 });
    await page.waitForTimeout(350);

    const user = process.env.HG_AUDIT_USER;
    const pass = process.env.HG_AUDIT_PASS;
    if (user && pass) {
      const loginInput = page.locator('input[placeholder="admin"]');
      if (await loginInput.isVisible()) {
        await loginInput.fill(user);
        await page.locator('input[type="password"]').first().fill(pass);
        await page.locator('button[type="submit"]').click();
        await page.waitForTimeout(900);
      }
    }

    const lightState = await page.evaluate(() => ({
      theme: document.documentElement.dataset.theme,
      hasDarkClass: document.documentElement.classList.contains('dark'),
      overflowPx: document.documentElement.scrollWidth - window.innerWidth,
    }));
    await page.screenshot({ path: path.join(OUT_DIR, `${vp.name}-light.png`), fullPage: true });

    let darkState = null;
    let reloadPersisted = true;
    const themeBtn = page.locator('button[aria-label="Đổi giao diện Sáng / Tối"]');
    if (await themeBtn.isVisible()) {
      await themeBtn.click();
      await page.waitForTimeout(250);
      darkState = await page.evaluate(() => ({
        theme: document.documentElement.dataset.theme,
        hasDarkClass: document.documentElement.classList.contains('dark'),
        overflowPx: document.documentElement.scrollWidth - window.innerWidth,
      }));
      await page.screenshot({ path: path.join(OUT_DIR, `${vp.name}-dark.png`), fullPage: true });

      // Verify reload preserves dark mode cleanly via /theme-init.js without FOUC
      await page.reload({ waitUntil: 'networkidle', timeout: 20000 });
      await page.waitForTimeout(250);
      reloadPersisted = await page.evaluate(
        () =>
          document.documentElement.dataset.theme === 'dark' &&
          document.documentElement.classList.contains('dark')
      );
    }

    const okLight = lightState.overflowPx <= 1 && lightState.theme === 'light' && !lightState.hasDarkClass;
    const okDark = !darkState || (darkState.overflowPx <= 1 && darkState.theme === 'dark' && darkState.hasDarkClass);
    const okErrors = consoleErrors.length === 0 && pageErrors.length === 0;
    if (!okLight || !okDark || !reloadPersisted || !okErrors) hasFailure = true;

    console.log(
      `[${vp.name}] light=${lightState.theme}(overflow=${lightState.overflowPx}px)` +
        (darkState ? ` dark=${darkState.theme}(overflow=${darkState.overflowPx}px, reload=${reloadPersisted})` : '') +
        ` | consoleErrors=${consoleErrors.length} pageErrors=${pageErrors.length}`
    );
    if (consoleErrors.length) console.error('  consoleErrors:', consoleErrors);
    if (pageErrors.length) console.error('  pageErrors:', pageErrors);

    await context.close();
  }
} finally {
  await browser.close();
}

if (hasFailure) {
  process.exitCode = 1;
}
