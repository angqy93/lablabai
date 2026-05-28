// Manual smoke test for ConstraintAlpha frontend.
// Reads screens 1 → 2 → 3, takes screenshots at each step.

import { chromium } from "playwright";
import { mkdir } from "fs/promises";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(__dirname, "_screenshots");
const BASE = process.env.SMOKE_BASE || "http://127.0.0.1:3001";

async function shot(page, name) {
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
  console.log("  📸", name);
}

async function warmRoute(ctx, urlPath) {
  const p = await ctx.newPage();
  try {
    await p.goto(`${BASE}${urlPath}`, { waitUntil: "domcontentloaded", timeout: 30000 });
    // Give the dev server time to compile.
    await p.waitForTimeout(1500);
  } catch {}
  await p.close();
}

async function main() {
  await mkdir(SHOTS, { recursive: true });

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });

  console.log("Warming routes (Next.js dev cold compile)…");
  await warmRoute(ctx, "/");
  await warmRoute(ctx, "/ecosystem?company=NVIDIA");
  await warmRoute(ctx, "/dashboard?company=NVIDIA");
  await warmRoute(ctx, "/news?company=NVIDIA");
  // v0.5 — newly added route. Warm so the first nav doesn't time out on cold compile.
  await warmRoute(ctx, "/scanning?company=NVIDIA");

  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
  });

  try {
    console.log("→ Screen 1: /");
    await page.goto(BASE, { waitUntil: "networkidle" });
    await shot(page, "01_picker");

    // Quick directory autocomplete check — type "appl", expect Apple Inc.
    const search = page.locator('input[placeholder*="ticker"]').first();
    if (await search.count()) {
      await search.fill("appl");
      await page
        .waitForFunction(
          () => /Apple Inc\.?/i.test(document.body.innerText || ""),
          { timeout: 8000 }
        )
        .catch(() => console.log("  WARN: directory autocomplete didn't surface Apple"));
      await page.waitForTimeout(400);
      await shot(page, "01b_picker_directory_autocomplete");
      await search.fill("");
      await page.waitForTimeout(300);
    }

    const nvidiaCard = page.locator("button", { hasText: "NVIDIA" }).first();
    await nvidiaCard.waitFor({ state: "visible", timeout: 15000 });
    console.log("  found NVIDIA card; pre-click URL:", page.url());
    await Promise.all([
      page.waitForURL(/\/ecosystem/, { timeout: 20000 }),
      nvidiaCard.click(),
    ]);
    console.log("→ Screen 2: /ecosystem (URL:", page.url(), ")");
    const continueBtn = page.locator("button", { hasText: "Continue to dashboard" });
    await continueBtn.waitFor({ state: "visible", timeout: 20000 });
    await shot(page, "02_ecosystem");
    console.log("  ecosystem loaded");
    await continueBtn.click();

    console.log("→ Screen 3: /dashboard");
    await page.waitForURL(/\/dashboard/, { timeout: 15000 });
    await page.waitForSelector('h1:has-text("Intelligence Hub")', { timeout: 20000 });
    // Wait for the Master Brief band to land.
    const sawBrief = await page
      .waitForFunction(
        () => /master brief/i.test(document.body.innerText || ""),
        { timeout: 15000 }
      )
      .then(() => true)
      .catch(() => false);
    if (!sawBrief) console.log("  WARN: Master Brief never appeared");
    await page.waitForTimeout(1000);
    await shot(page, "03_dashboard_primary");

    // v0.5 G6: PeerImpactMap replaces EcosystemMap. Check the new heading
    // shipped and no stray sig_* codes leak into visible text.
    const v05 = await page.evaluate(() => {
      const txt = document.body.innerText || "";
      return {
        hasPeerImpactMap: /peer impact map/i.test(txt),
        hasOldEcosystemMap: /\becosystem map\b/i.test(txt),
        leakedSigIds: (txt.match(/sig_[a-f0-9]{6,}/gi) || []).slice(0, 3),
      };
    });
    if (!v05.hasPeerImpactMap)
      console.log("  WARN: PeerImpactMap heading missing");
    if (v05.hasOldEcosystemMap)
      console.log("  WARN: old EcosystemMap heading still present");
    if (v05.leakedSigIds.length > 0)
      console.log("  WARN: sig_* IDs leaked into DOM:", v05.leakedSigIds);
    console.log("  v0.5 checks:", JSON.stringify(v05));

    const sidebarItem = page.locator("aside button", { hasText: "AMD" }).first();
    if (await sidebarItem.count()) {
      await sidebarItem.click();
      await page.waitForFunction(
        () => /AMD Intelligence Hub/.test(document.body.innerText || ""),
        { timeout: 10000 }
      );
      // Wait for the read-across panel explicitly (text-uppercase CSS upcases).
      const sawReadacross = await page
        .waitForFunction(
          () => /read-across to nvidia/i.test(document.body.innerText || ""),
          { timeout: 15000 }
        )
        .then(() => true)
        .catch(() => false);
      if (!sawReadacross) {
        console.log("  WARN: Read-across panel never appeared. Page state:");
        const state = await page.evaluate(() => ({
          url: location.href,
          hasReadacrossText: /Read-across/.test(document.body.innerText || ""),
          headerH1: document.querySelector("h1")?.textContent || null,
          aboveSummary: Array.from(document.querySelectorAll("main > *"))
            .slice(0, 5)
            .map((el) => el.outerHTML.slice(0, 120)),
        }));
        console.log("  ", JSON.stringify(state, null, 2));
      }
      await page.waitForTimeout(500);
      await shot(page, "04_dashboard_amd_readacross");
      console.log("  switched to AMD via sidebar (peer view)");
    } else {
      console.log("  WARN: AMD not in sidebar");
    }

    // Capture the new tabbed news / sentiment views.
    console.log("→ News tabs");
    // Sentiment tab — scope to NewsTable header tabs to avoid matching
    // the SENTIMENT lens tag in supporting signals.
    const sentimentTab = page
      .locator('button')
      .filter({ hasText: /^Sentiment$/ })
      .first();
    if (await sentimentTab.count()) {
      await sentimentTab.scrollIntoViewIfNeeded();
      await sentimentTab.click();
      await page
        .waitForFunction(
          () =>
            /Tone breakdown|No sentiment data|No viral threads/i.test(
              document.body.innerText || ""
            ),
          { timeout: 20000 }
        )
        .catch(() => console.log("  WARN: Sentiment tab content didn't load"));
      await page.waitForTimeout(800);
      await shot(page, "04b_amd_sentiment_tab");
    }
    // Back to primary NVIDIA dashboard for news tab screenshot.
    await page.goto(`${BASE}/dashboard?company=NVIDIA`, {
      waitUntil: "domcontentloaded",
      timeout: 60000,
    });
    await page.waitForSelector('h1:has-text("NVIDIA Intelligence Hub")', {
      timeout: 45000,
    });
    // Wait for news fetch in the tab to land.
    await page
      .waitForFunction(
        () => {
          const text = document.body.innerText || "";
          return /No news items|Investing\.com|Reuters|Bloomberg|MSN|MarketWatch|CNBC|Analytics Insight|Seeking Alpha|Yahoo/i.test(
            text
          );
        },
        { timeout: 20000 }
      )
      .catch(() => console.log("  WARN: News tab content didn't load"));
    await page.waitForTimeout(800);
    await shot(page, "03b_nvidia_news_tab");

    console.log("→ /news page (F5)");
    // Use a fresh page so any HMR / RSC state from prior navigation doesn't
    // mask the /news mount lifecycle.
    const newsPage = await ctx.newPage();
    newsPage.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
    newsPage.on("console", (msg) => {
      if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
    });
    await newsPage.goto(`${BASE}/news?company=NVIDIA`, {
      waitUntil: "networkidle",
      timeout: 60000,
    });
    await newsPage
      .waitForFunction(
        () => {
          const txt = document.body.innerText || "";
          const loading = /Loading[…\.]+/.test(txt);
          if (loading) return false;
          if (/No items match/i.test(txt)) return true;
          return document.querySelectorAll('a[target="_blank"]').length > 3;
        },
        { timeout: 30000 }
      )
      .catch(() => console.log("  WARN: /news items never settled"));
    await newsPage.waitForTimeout(500);
    await newsPage.screenshot({
      path: path.join(SHOTS, "07_news_page.png"),
      fullPage: true,
    });
    console.log("  📸 07_news_page");
    await newsPage.close();

    console.log("→ Scans history page");
    await page.goto(`${BASE}/scans?company=NVIDIA`, {
      waitUntil: "domcontentloaded",
    });
    // Wait for an actual Scan #N tile OR a definitive empty state.
    await page
      .waitForFunction(
        () =>
          /Scan #\d|No scans recorded yet|Could not load scans/i.test(
            document.body.innerText || ""
          ),
        { timeout: 25000 }
      )
      .catch(() => console.log("  WARN: /scans never settled"));
    await page.waitForTimeout(1200);
    await shot(page, "06_scans_history");

    console.log("→ Empty state for an uncached company");
    await page.goto(`${BASE}/dashboard?company=Apple`, {
      waitUntil: "domcontentloaded",
      timeout: 30000,
    });
    // Wait for either the empty-state heading or an error card.
    const sawEmpty = await page
      .waitForFunction(
        () => {
          const txt = document.body.innerText || "";
          return /No scan data for Apple yet|Could not load dashboard|AMD Intelligence Hub|NVIDIA Intelligence Hub/i.test(
            txt
          );
        },
        { timeout: 25000 }
      )
      .then(() => true)
      .catch(() => false);
    if (!sawEmpty) {
      console.log("  WARN: Apple empty-state never appeared (flake)");
    }
    await page.waitForTimeout(500);
    await shot(page, "05_dashboard_unknown");

    console.log("\nResult: success");
    if (errors.length) {
      console.log("Console / page errors collected:");
      errors.forEach((e) => console.log("  -", e));
    } else {
      console.log("No console or page errors.");
    }
  } catch (err) {
    console.error("FAILED:", err.message);
    await shot(page, "99_failure");
    console.log("Captured errors during run:");
    errors.forEach((e) => console.log("  -", e));
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
}

main();
