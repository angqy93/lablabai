// K1-K5 smoke: load /watchlist, verify NVIDIA tile renders with cron time.
import { chromium } from "playwright";
import { mkdir } from "fs/promises";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(__dirname, "_screenshots");
const BASE = process.env.SMOKE_BASE || "http://127.0.0.1:3001";

async function main() {
  await mkdir(SHOTS, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && errors.push(`console.error: ${m.text()}`));

  // Warm route then wait for fetch (networkidle is too strict on Next dev; use a content sentinel).
  await page.goto(`${BASE}/watchlist`, { waitUntil: "networkidle", timeout: 60000 });
  // The "Loading watchlist…" placeholder must disappear AND we either see a
  // company name or the explicit empty-state.
  await page.waitForFunction(
    () => {
      const t = document.body.innerText || "";
      if (/Loading watchlist/.test(t)) return false;
      return /No companies in your watchlist/i.test(t) || /Open dashboard/i.test(t);
    },
    { timeout: 30000 }
  );
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(SHOTS, "k_watchlist.png"), fullPage: true });

  const body = await page.locator("body").innerText();
  const checks = {
    headerPresent: /My Watchlist/i.test(body),
    nvidiaCard: /NVIDIA/.test(body),
    nvdaTicker: /NVDA/.test(body),
    scannedTodayPill: /scanned today/i.test(body),
    utcLine: /UTC/.test(body),
    klTz: /Asia\/Kuala_Lumpur/i.test(body),
    openDashboardCta: /Open dashboard/i.test(body),
    removeCta: /Remove from list/i.test(body),
  };
  console.log("CHECKS:", checks);
  console.log("ERRORS:", errors);

  // Test nav: from picker → watchlist
  await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 30000 });
  const navLink = page.locator("button").filter({ hasText: /^Watchlist$/ }).first();
  if (await navLink.count()) {
    await navLink.click();
    await page.waitForURL(/\/watchlist/, { timeout: 5000 });
    console.log("NAV from / to /watchlist: OK");
  } else {
    console.log("NAV: WARN — Watchlist link missing on /");
  }

  await browser.close();
  const allPass = Object.values(checks).every(Boolean) && errors.length === 0;
  console.log(allPass ? "RESULT: PASS" : "RESULT: FAIL");
  process.exit(allPass ? 0 : 1);
}

main().catch((e) => {
  console.error("FAIL:", e);
  process.exit(1);
});
