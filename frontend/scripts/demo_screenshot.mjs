// Take a screenshot of the dashboard after the H10 validation scan.

import { chromium } from "playwright";
import { mkdir } from "fs/promises";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = path.join(__dirname, "_screenshots");
const BASE = process.env.SMOKE_BASE || "http://127.0.0.1:3000";

async function main() {
  await mkdir(SHOTS, { recursive: true });

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();

  const errors = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
  });

  console.log("Loading /dashboard?company=NVIDIA …");
  await page.goto(`${BASE}/dashboard?company=NVIDIA`, {
    waitUntil: "domcontentloaded",
    timeout: 60000,
  });
  await page
    .waitForFunction(
      () => /NVIDIA Intelligence Hub/i.test(document.body.innerText || ""),
      { timeout: 45000 }
    )
    .catch(() => console.log("WARN: NVIDIA Intelligence Hub never appeared"));

  // Wait for MasterBrief to land if it's going to.
  await page
    .waitForFunction(
      () => /master brief/i.test(document.body.innerText || ""),
      { timeout: 30000 }
    )
    .catch(() => console.log("WARN: MasterBrief never appeared"));

  // Wait for PeerImpactMap heading.
  await page
    .waitForFunction(
      () => /peer impact map/i.test(document.body.innerText || ""),
      { timeout: 20000 }
    )
    .catch(() => console.log("WARN: PeerImpactMap never appeared"));

  await page.waitForTimeout(1500);
  await page.screenshot({
    path: path.join(SHOTS, "h10_nvidia_dashboard.png"),
    fullPage: true,
  });
  console.log("📸 h10_nvidia_dashboard.png");

  // Capture analytics — what the user actually sees on screen.
  const summary = await page.evaluate(() => {
    const txt = document.body.innerText || "";
    return {
      hasMasterBrief: /master brief/i.test(txt),
      hasPeerImpactMap: /peer impact map/i.test(txt),
      hasNewsTable: /news & analyst|sentiment/i.test(txt),
      hasOldEcosystemMap: /\becosystem map\b/i.test(txt),
      leakedSigIds: (txt.match(/sig_[a-f0-9]{6,}/gi) || []).slice(0, 3),
      bottleneckRowText: (txt.match(/bottleneck[^]{0,200}/i) || [])[0]?.slice(0, 200) || null,
    };
  });
  console.log("UI check:", JSON.stringify(summary, null, 2));

  if (errors.length) {
    console.log("Console / page errors collected:");
    errors.forEach((e) => console.log("  -", e));
  } else {
    console.log("No console or page errors.");
  }

  await browser.close();
}

main().catch((e) => {
  console.error("FAILED:", e.message);
  process.exit(1);
});
