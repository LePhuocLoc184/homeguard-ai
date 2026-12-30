/**
 * HomeGuard AI E2E, Responsive & Visual Regression Audit (Playwright)
 *
 * Groups:
 *  1. Responsive & Overflow Matrix (375x812, 390x844, 430x932, 768x1024, 1280x720, 1366x768, 1440x900)
 *     across Light ("Warm Clean Paper") & Dark ("Carbon Obsidian") modes, checking:
 *     - scrollWidth <= innerWidth (zero horizontal overflow)
 *     - no right-edge element clipping
 *     - mobile inputs >= 16px (prevents iOS Safari auto-zoom)
 *     - mobile touch targets >= 44px on primary navigation / action controls
 *     - zero console errors / page errors
 *  2. Core E2E User Flows:
 *     - Light <-> Dark toggle & persistence across reload (/theme-init.js)
 *     - CommandPalette (Ctrl+K) open/close
 *     - Mode Switcher Popover open
 *     - Camera & ROI -> Kết nối: select Ezviz & password "Abc@#123" -> asserts "%40%23" URL encoding
 *     - Mobile 390x844 EventTimeline -> open "Bộ lọc" Bottom Sheet
 *  3. Visual Regression Screenshots -> frontend/tests/screenshots/<view>-<theme>-<viewport>.png
 *
 * Usage (host PC with Chromium):
 *   npm --prefix frontend install --no-save playwright && npx playwright install chromium
 *   AUDIT_USER=admin AUDIT_PASS="<your_pass>" node frontend/tests/ui-audit.mjs
 */

import fs from 'node:fs';
import path from 'node:path';

let chromium;
try {
  ({ chromium } = await import('playwright'));
} catch {
  console.error(
    'Playwright chua duoc cai dat trong frontend/node_modules (bo qua auto-run).\n' +
      'Chay lenh sau khi can kiem thu E2E + Screenshot:\n' +
      '  npm --prefix frontend install --no-save playwright && npx playwright install chromium\n' +
      '  AUDIT_USER=admin AUDIT_PASS="<mat_khau_test>" node frontend/tests/ui-audit.mjs'
  );
  process.exit(0);
}

const BASE_URL = process.env.HOMEGUARD_URL || 'http://localhost:8000';
const AUDIT_USER = process.env.AUDIT_USER || process.env.HG_AUDIT_USER || '';
const AUDIT_PASS = process.env.AUDIT_PASS || process.env.HG_AUDIT_PASS || '';
const OUT_DIR = path.resolve(process.cwd(), 'frontend/tests/screenshots');

const VIEWPORTS = [
  { name: '375x812', width: 375, height: 812, mobile: true },
  { name: '390x844', width: 390, height: 844, mobile: true },
  { name: '430x932', width: 430, height: 932, mobile: true },
  { name: '768x1024', width: 768, height: 1024, mobile: false },
  { name: '1280x720', width: 1280, height: 720, mobile: false, desktopAudit: true },
  { name: '1366x768', width: 1366, height: 768, mobile: false, desktopAudit: true },
  { name: '1440x900', width: 1440, height: 900, mobile: false, desktopAudit: true },
];

fs.mkdirSync(OUT_DIR, { recursive: true });

async function collectLayoutMetrics(page, isMobile) {
  return page.evaluate((mobile) => {
    const overflowPx = document.documentElement.scrollWidth - window.innerWidth;
    const rightClip = Array.from(document.querySelectorAll('header button, nav button, main button')).some(
      (b) => {
        const r = b.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && r.right > window.innerWidth + 2;
      }
    );

    let smallInputCount = 0;
    let smallNavTouchCount = 0;
    if (mobile) {
      for (const el of document.querySelectorAll(
        'input:not([type="checkbox"]):not([type="radio"]):not([type="range"]), select, textarea'
      )) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          const fsPx = parseFloat(window.getComputedStyle(el).fontSize || '16');
          if (fsPx < 15.9) smallInputCount += 1;
        }
      }
      for (const btn of document.querySelectorAll('nav button')) {
        const r = btn.getBoundingClientRect();
        if (r.width > 0 && r.height > 0 && r.height < 43.5) {
          smallNavTouchCount += 1;
        }
      }
    }

    return {
      theme: document.documentElement.dataset.theme,
      hasDarkClass: document.documentElement.classList.contains('dark'),
      overflowPx,
      rightClip,
      smallInputCount,
      smallNavTouchCount,
    };
  }, isMobile);
}

async function loginIfNeeded(page) {
  if (!AUDIT_USER || !AUDIT_PASS) return false;
  const userInput = page.locator('#hg-username, input[placeholder="admin"]').first();
  if (await userInput.isVisible().catch(() => false)) {
    await userInput.fill(AUDIT_USER);
    await page.locator('#hg-password, input[type="password"]').first().fill(AUDIT_PASS);
    await page.locator('button[type="submit"]').click();
    await page.waitForTimeout(900);
    return true;
  }
  return Boolean(await page.locator('header').isVisible().catch(() => false));
}

async function navigateTab(page, label, isMobile) {
  if (isMobile) {
    const bottomBtn = page.locator(`nav button:has-text("${label}")`).first();
    if (await bottomBtn.isVisible().catch(() => false)) {
      await bottomBtn.click();
      await page.waitForTimeout(450);
      return true;
    }
    const moreBtn = page.locator('nav button:has-text("Thêm")').first();
    if (await moreBtn.isVisible().catch(() => false)) {
      await moreBtn.click();
      await page.waitForTimeout(250);
      const modalItem = page.locator(`[role="dialog"] button:has-text("${label}")`).first();
      if (await modalItem.isVisible().catch(() => false)) {
        await modalItem.click();
        await page.waitForTimeout(450);
        return true;
      }
    }
    return false;
  }
  const sideBtn = page.locator(`aside nav button:has-text("${label}")`).first();
  if (await sideBtn.isVisible().catch(() => false)) {
    await sideBtn.click();
    await page.waitForTimeout(450);
    return true;
  }
  return false;
}

const browser = await chromium.launch({ headless: true });
let hasFailure = false;

try {
  // Group 1 & 3: Multi-viewport Responsive Audit + Screenshots
  for (const vp of VIEWPORTS) {
    const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
    const page = await context.newPage();
    const consoleErrors = [];
    const pageErrors = [];
    page.on('console', (m) => {
      if (m.type() === 'error') consoleErrors.push(m.text());
    });
    page.on('pageerror', (e) => pageErrors.push(e.message));

    await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 25000 });
    await page.waitForTimeout(350);
    const authed = await loginIfNeeded(page);

    for (const themeMode of ['light', 'dark']) {
      if (themeMode === 'dark') {
        const themeToggle = page.locator('button[aria-label="Đổi giao diện Sáng / Tối"]').first();
        if (await themeToggle.isVisible().catch(() => false)) {
          await themeToggle.click();
          await page.waitForTimeout(260);
        }
      }

      const viewPrefix = authed ? 'overview' : 'login';
      const m = await collectLayoutMetrics(page, vp.mobile);
      await page.screenshot({
        path: path.join(OUT_DIR, `${viewPrefix}-${themeMode}-${vp.name}.png`),
        fullPage: true,
      });

      const ok =
        m.overflowPx <= 1 &&
        !m.rightClip &&
        m.smallInputCount === 0 &&
        m.smallNavTouchCount === 0 &&
        m.theme === themeMode;
      if (!ok || consoleErrors.length || pageErrors.length) hasFailure = true;
      console.log(
        `[${vp.name}][${viewPrefix}][${themeMode}] overflow=${m.overflowPx}px clip=${m.rightClip} smallInput=${m.smallInputCount} smallNav=${m.smallNavTouchCount} err=${consoleErrors.length}/${pageErrors.length}`
      );
    }

    // Check secondary views when authenticated (reset to light)
    if (authed) {
      const themeToggle = page.locator('button[aria-label="Đổi giao diện Sáng / Tối"]').first();
      if (await themeToggle.isVisible().catch(() => false)) {
        await themeToggle.click();
        await page.waitForTimeout(200);
      }

      const targetTabs = [
        ['events', 'Sự kiện'],
        ['cameras', vp.mobile ? 'Camera' : 'Camera & ROI'],
        ['assistant', vp.mobile ? 'Trợ lý AI' : 'Quản gia AI'],
      ];
      for (const [slug, lbl] of targetTabs) {
        if (await navigateTab(page, lbl, vp.mobile)) {
          const vm = await collectLayoutMetrics(page, vp.mobile);
          await page.screenshot({
            path: path.join(OUT_DIR, `${slug}-light-${vp.name}.png`),
            fullPage: true,
          });
          if (vm.overflowPx > 1 || vm.rightClip) {
            hasFailure = true;
            console.error(`  [CLIP/OVERFLOW] ${slug} @ ${vp.name}: overflow=${vm.overflowPx}px clip=${vm.rightClip}`);
          }
        }
      }
    }

    await context.close();
  }

  // Group 2: Core E2E User Flows (1440x900 & 390x844)
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 25000 });
    const authed = await loginIfNeeded(page);

    // Flow A: Light <-> Dark persistence after reload
    const themeBtn = page.locator('button[aria-label="Đổi giao diện Sáng / Tối"]').first();
    await themeBtn.click();
    await page.waitForTimeout(200);
    await page.reload({ waitUntil: 'networkidle', timeout: 25000 });
    const darkAfterReload = await page.evaluate(
      () => document.documentElement.dataset.theme === 'dark'
    );
    if (!darkAfterReload) {
      hasFailure = true;
      console.error('[E2E FAIL] Dark theme did not persist across reload');
    }

    if (authed) {
      // Flow B: CommandPalette Ctrl+K
      await page.keyboard.press('Control+k');
      await page.waitForTimeout(200);
      const paletteVisible = await page.locator('[aria-label="Tìm kiếm nhanh"]').isVisible();
      if (!paletteVisible) {
        hasFailure = true;
        console.error('[E2E FAIL] Ctrl+K CommandPalette did not open');
      }
      await page.keyboard.press('Escape');

      // Flow C: Mode Switcher Popover
      const modeTrigger = page.locator('header button[aria-haspopup="menu"]').first();
      await modeTrigger.click();
      await page.waitForTimeout(200);
      const modeMenuVisible = await page.locator('[aria-label="Chọn chế độ giám sát"]').isVisible();
      if (!modeMenuVisible) {
        hasFailure = true;
        console.error('[E2E FAIL] Mode Switcher popover did not open');
      }
      await page.keyboard.press('Escape');

      // Flow D: Camera & ROI -> Kết nối -> Ezviz -> password Abc@#123 -> %40%23
      if (await navigateTab(page, 'Camera & ROI', false)) {
        const connectTab = page.locator('button[role="tab"]:has-text("Kết nối")').first();
        if (await connectTab.isVisible().catch(() => false)) {
          await connectTab.click();
          await page.waitForTimeout(250);
          const ezvizBtn = page.locator('button:has-text("Ezviz")').first();
          if (await ezvizBtn.isVisible().catch(() => false)) {
            await ezvizBtn.click();
            await page.locator('button:has-text("Bước 2")').click();
            await page.waitForTimeout(200);
            const passInput = page.locator('input[type="password"], input[placeholder*="mật khẩu camera"]').first();
            if (await passInput.isVisible().catch(() => false)) {
              await passInput.fill('Abc@#123');
              await page.waitForTimeout(200);
              const bodyText = await page.locator('body').innerText();
              if (!bodyText.includes('%40%23')) {
                hasFailure = true;
                console.error('[E2E FAIL] Ezviz client-side URL encoding did not produce %40%23');
              }
            }
          }
        }
      }

      // Flow E: NotificationDrawer open
      const bellBtn = page.locator('button[aria-label="Mở Trung tâm Thông báo"]');
      await bellBtn.click();
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(OUT_DIR, 'notifications-dark-1440x900.png') });
      await page.locator('button[aria-label="Đóng"]').first().click();

      // Flow E2: AdminSystemView scroll check — Đăng xuất must stay pinned in viewport bottom
      if (await navigateTab(page, 'Hệ thống', false)) {
        await page.waitForTimeout(300);
        await page.evaluate(() => {
          const main = document.querySelector('main');
          if (main) main.scrollTop = main.scrollHeight;
        });
        await page.waitForTimeout(200);
        const logoutBox = await page.locator('aside button:has-text("Đăng xuất")').boundingBox();
        if (!logoutBox || logoutBox.y + logoutBox.height > 902) {
          hasFailure = true;
          console.error('[E2E FAIL] Logout button shifted below viewport when scrolling main:', logoutBox);
        }
      }
    }
    await ctx.close();

    // Flow F: Mobile 390x844 EventTimeline -> Bộ lọc Bottom Sheet
    if (authed) {
      const mCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
      const mPage = await mCtx.newPage();
      await mPage.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 25000 });
      await loginIfNeeded(mPage);
      if (await navigateTab(mPage, 'Sự kiện', true)) {
        const filterBtn = mPage.locator('button:has-text("Bộ lọc")').first();
        await filterBtn.click();
        await mPage.waitForTimeout(250);
        const sheetVisible = await mPage.locator('[role="dialog"]:has-text("Bộ lọc")').isVisible();
        if (!sheetVisible) {
          hasFailure = true;
          console.error('[E2E FAIL] Mobile filter bottom sheet did not open');
        }
        await mPage.screenshot({ path: path.join(OUT_DIR, 'events-filter-sheet-390x844.png') });
      }
      await mCtx.close();
    }

    // Flow G: Family Mode (390x844 & 1366x768) — Xem ảnh to + Nhật ký counts & zero overflow
    if (authed) {
      for (const vp of [
        { name: 'family-1366x768', width: 1366, height: 768, mobile: false },
        { name: 'family-390x844', width: 390, height: 844, mobile: true },
      ]) {
        const fCtx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
        const fPage = await fCtx.newPage();
        await fPage.addInitScript(() => {
          localStorage.setItem('hg_ui_profile', 'family');
          localStorage.setItem('hg_timeline_filters_v6', JSON.stringify({ quickFilter: 'trash', cameraId: 'nonexistent' }));
        });
        await fPage.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 25000 });
        await loginIfNeeded(fPage);
        await fPage.waitForTimeout(300);

        const metricsHome = await collectLayoutMetrics(fPage, vp.mobile);
        if (metricsHome.overflowPx > 1 || metricsHome.rightClip) {
          hasFailure = true;
          console.error(`[FAIL ${vp.name}] home layout issue:`, metricsHome);
        }
        await fPage.screenshot({ path: path.join(OUT_DIR, `${vp.name}-home.png`) });

        const zoomBtn = fPage.locator('button:has-text("Xem ảnh to")').first();
        if (await zoomBtn.isVisible().catch(() => false)) {
          await zoomBtn.click();
          await fPage.waitForTimeout(250);
          const lightboxVisible = await fPage.locator('[role="dialog"]').first().isVisible();
          if (!lightboxVisible) {
            hasFailure = true;
            console.error(`[E2E FAIL ${vp.name}] Xem ảnh to did not open Lightbox dialog`);
          }
          await fPage.screenshot({ path: path.join(OUT_DIR, `${vp.name}-lightbox.png`) });
          await fPage.keyboard.press('Escape');
        }

        if (await navigateTab(fPage, 'Nhật ký', vp.mobile)) {
          await fPage.waitForTimeout(400);
          const metricsLog = await collectLayoutMetrics(fPage, vp.mobile);
          if (metricsLog.overflowPx > 1 || metricsLog.rightClip) {
            hasFailure = true;
            console.error(`[FAIL ${vp.name}] timeline layout issue:`, metricsLog);
          }
          await fPage.screenshot({ path: path.join(OUT_DIR, `${vp.name}-timeline.png`) });
        }
        await fCtx.close();
      }
    }
  }
} finally {
  await browser.close();
}

if (hasFailure) {
  process.exitCode = 1;
}
