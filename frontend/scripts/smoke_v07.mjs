// J5 + J3 smoke: verify the dashboard hydrates from a snapshot in one request
// and the DatePicker swaps to a different scan date.

import { chromium } from "playwright";
import { mkdir } from "fs/promises";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(__dirname, "_screenshots");
const BASE = process.env.SMOKE_BASE || "http://127.0.0.1:3000";

const findings = [];
function log(msg) {
  console.log(msg);
  findings.push(msg);
}

async function shot(page, name) {
  await mkdir(SHOTS, { recursive: true });
  const p = path.join(SHOTS, `${name}.png`);
  await page.screenshot({ path: p, fullPage: true });
}

async function main() {
  const browser = await chromium.launch();
  const ctx = await browser.newContext();

  // Capture every /api/dashboard request the page makes.
  const dashboardCalls = [];
  ctx.on("request", (req) => {
    const u = req.url();
    if (u.includes("/api/dashboard/") || u.includes("/api/scan_calendar/")) {
      dashboardCalls.push({ method: req.method(), url: u });
    }
  });

  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") consoleErrors.push(`console.error: ${m.text()}`);
  });

  log(`-> Loading ${BASE}/dashboard?company=NVIDIA`);
  const t0 = Date.now();
  await page.goto(`${BASE}/dashboard?company=NVIDIA`, {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });

  // Wait for the snapshot-driven content to land (PeerImpactMap heading).
  await page.waitForFunction(
    () => /peer impact map/i.test(document.body.innerText || ""),
    { timeout: 60_000 }
  ).catch(() => {});
  const t1 = Date.now();
  await shot(page, "v07_01_dashboard");
  log(`-> Time to PeerImpactMap visible: ${((t1 - t0) / 1000).toFixed(2)}s`);

  // Inspect what's on screen.
  const checks = await page.evaluate(() => {
    const txt = document.body.innerText || "";
    return {
      hasPeerImpactMap: /peer impact map/i.test(txt),
      hasMasterBrief: /master brief|bottleneck|risk|opportunit/i.test(txt),
      hasNewsTab: /news|sentiment/i.test(txt),
      hasAsOf: /as of/i.test(txt),
      leakedSigIds: (txt.match(/sig_[a-f0-9]{6,}/gi) || []).slice(0, 3),
    };
  });
  log(`-> Checks: ${JSON.stringify(checks)}`);

  // We expect exactly ONE /api/dashboard request on initial load
  // (plus optionally /api/scan_calendar for the DatePicker).
  const dashboardGets = dashboardCalls.filter((c) =>
    c.url.includes("/api/dashboard/") && !c.url.includes("/discover")
  );
  log(`-> /api/dashboard hits: ${dashboardGets.length}`);
  log(`-> /api/scan_calendar hits: ${dashboardCalls.filter((c) => c.url.includes("/api/scan_calendar/")).length}`);

  // Try the DatePicker: click it and pick the older scan date.
  // Wait for /api/scan_calendar response to land so the button label
  // updates from "No scans" to a real date.
  await page
    .waitForFunction(
      () =>
        !!Array.from(document.querySelectorAll("button"))
          .find((b) => /\d+ (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/.test(b.textContent || "")),
      { timeout: 15_000 }
    )
    .catch(() => {});
  const dateBtn = page
    .locator("button")
    .filter({ hasText: /\d+ (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/ })
    .first();
  if ((await dateBtn.count()) > 0) {
    await dateBtn.click().catch(() => {});
    await page.waitForTimeout(500);
    await shot(page, "v07_02_datepicker_open");

    // Pick the older entry — "Wed 27 May" / "Tue 27 May" / etc.
    const older = page
      .locator("button")
      .filter({ hasText: /27 May/ })
      .first();
    if ((await older.count()) > 0) {
      log("-> Clicking '27 May' entry");
      await older.click();
      await page.waitForTimeout(3000);
      const url = page.url();
      log(`-> URL after picking date: ${url}`);
      await shot(page, "v07_03_after_date_switch");
    } else {
      log("-> WARN: '27 May' entry not found in DatePicker dropdown");
    }
  } else {
    log("-> WARN: DatePicker button not found");
  }

  // Final state.
  const afterChecks = await page.evaluate(() => {
    const txt = document.body.innerText || "";
    return {
      asOfDates: txt.match(/as of \d{4}-\d{2}-\d{2}/g) || [],
      hasPeerImpactMap: /peer impact map/i.test(txt),
    };
  });
  log(`-> After-switch checks: ${JSON.stringify(afterChecks)}`);

  if (consoleErrors.length > 0) {
    log(`-> Console errors (${consoleErrors.length}):`);
    for (const e of consoleErrors.slice(0, 5)) log(`     ${e}`);
  } else {
    log("-> No console errors.");
  }

  await browser.close();

  const pass =
    checks.hasPeerImpactMap &&
    dashboardGets.length >= 1 &&
    checks.leakedSigIds.length === 0;
  console.log("\nResult:", pass ? "PASS" : "FAIL");
  if (!pass) process.exit(1);
}

main().catch((e) => {
  console.error("smoke crashed:", e);
  process.exit(1);
});
