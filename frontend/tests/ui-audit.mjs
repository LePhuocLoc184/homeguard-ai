/**
 * HomeGuard AI Responsive & Dual-Theme UI Audit (Playwright)
 * Audits Light Mode (Warm Clean Paper) & Dark Mode (Carbon Obsidian) across
 * 1440x900, 1366x768, 768x1024, 430x932, 390x844, and 375x812, plus CSP/FOUC/reload persistence checks.
 *
 * Usage (host PC with Chromium):
 *   npm --prefix frontend install --no-save playwright && npx playwright install chromium
 *   node frontend/tests/ui-audit.mjs
 */

import fs from 'node:fs';
import path from 'node:path';

let chromium;
try {
  ({ chromium } = await import('playwright'));
} catch {
  console.error('Playwright chua duoc cai dat trong frontend/node_modules (bo qua audit tu dong).');
  process.exit(0);
}

const BASE_URL = process.env.HOMEGUARD_URL || 'http://localhost:8000';
const OUT_DIR = path.resolve(process.cwd(), 'frontend/tests/screenshots');
const VIEWPORTS = [
  { name: 'desktop-1440', width: 1440, height: 900, testSidebarCollapse: true },
  { name: 'desktop-1366', width: 1366, height: 768, testSidebarCollapse: true },
  { name: 'tablet-768', width: 768, height: 1024, testSidebarCollapse: false },
  { name: 'mobile-430', width: 430, height: 932, testSidebarCollapse: false },
  { name: 'mobile-390', width: 390, height: 844, testSidebarCollapse: false },
  { name: 'mobile-375', width: 375, height: 812, testSidebarCollapse: false },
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

    const lightState = await page.evaluate(() => {
      const headerRightClip = Array.from(document.querySelectorAll('header button, nav button')).some(
        (b) => b.getBoundingClientRect().right > window.innerWidth + 1
      );
      return {
        theme: document.documentElement.dataset.theme,
        hasDarkClass: document.documentElement.classList.contains('dark'),
        overflowPx: document.documentElement.scrollWidth - window.innerWidth,
        headerRightClip,
      };
    });
    await page.screenshot({ path: path.join(OUT_DIR, `${vp.name}-light.png`), fullPage: true });

    let darkState = null;
    let reloadPersisted = true;
    const themeBtn = page.locator('button[aria-label="Đổi giao diện Sáng / Tối"]');
    if (await themeBtn.isVisible()) {
      await themeBtn.click();
      await page.waitForTimeout(250);
      darkState = await page.evaluate(() => {
        const headerRightClip = Array.from(document.querySelectorAll('header button, nav button')).some(
          (b) => b.getBoundingClientRect().right > window.innerWidth + 1
        );
        return {
          theme: document.documentElement.dataset.theme,
          hasDarkClass: document.documentElement.classList.contains('dark'),
          overflowPx: document.documentElement.scrollWidth - window.innerWidth,
          headerRightClip,
        };
      });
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

    const okLight =
      lightState.overflowPx <= 1 &&
      !lightState.headerRightClip &&
      lightState.theme === 'light' &&
      !lightState.hasDarkClass;
    const okDark =
      !darkState ||
      (darkState.overflowPx <= 1 &&
        !darkState.headerRightClip &&
        darkState.theme === 'dark' &&
        darkState.hasDarkClass);
    const okErrors = consoleErrors.length === 0 && pageErrors.length === 0;

    let collapsedOk = true;
    let collapsedDetail = '';
    if (vp.testSidebarCollapse) {
      const collapseBtn = page.locator('button[aria-label="Thu gọn thanh bên"]');
      if (await collapseBtn.isVisible()) {
        await collapseBtn.click();
        await page.waitForTimeout(260);
        const metrics = await page.evaluate(() => {
          const aside = document.querySelector('aside');
          const main = document.querySelector('main');
          const asideRect = aside ? aside.getBoundingClientRect() : null;
          const mainRect = main ? main.getBoundingClientRect() : null;
          const topbarBtns = Array.from(document.querySelectorAll('header button'));
          const topbarOverflow = topbarBtns.some((b) => b.getBoundingClientRect().right > window.innerWidth + 1);
          return {
            asideWidth: asideRect ? Math.round(asideRect.width) : 0,
            leftGapPx: asideRect && mainRect ? Math.round(mainRect.left - asideRect.right) : 0,
            overflowPx: document.documentElement.scrollWidth - window.innerWidth,
            topbarOverflow,
          };
        });
        collapsedOk = metrics.overflowPx <= 1 && !metrics.topbarOverflow && metrics.leftGapPx <= 2;
        collapsedDetail = ` collapsed(w=${metrics.asideWidth}, gap=${metrics.leftGapPx}px, topbarClip=${metrics.topbarOverflow})`;
        await page.screenshot({ path: path.join(OUT_DIR, `${vp.name}-collapsed.png`), fullPage: true });
        const expandBtn = page.locator('button[aria-label="Mở rộng thanh bên"]');
        if (await expandBtn.isVisible()) await expandBtn.click();
      }
    }

    if (!okLight || !okDark || !reloadPersisted || !collapsedOk || !okErrors) hasFailure = true;

    console.log(
      `[${vp.name}] light=${lightState.theme}(overflow=${lightState.overflowPx}px, clip=${lightState.headerRightClip})` +
        (darkState
          ? ` dark=${darkState.theme}(overflow=${darkState.overflowPx}px, clip=${darkState.headerRightClip}, reload=${reloadPersisted})`
          : '') +
        collapsedDetail +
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
