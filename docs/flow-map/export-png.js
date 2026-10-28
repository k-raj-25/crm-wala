// Saves the overview diagram of the flow map as a PNG (light theme, 2x).
//   node docs/flow-map/export-png.js [docs/flow-map/CRM-Wala-Flow-Map.html] [crm-flow-overview.png]
// Needs Playwright with Chromium (`npx playwright install chromium` on a fresh machine).
const path = require("path");
let chromium;
try { ({ chromium } = require("playwright")); } catch { ({ chromium } = require("/opt/node-tools/node_modules/playwright")); }

const html = path.resolve(process.argv[2] || path.join(__dirname, "CRM-Wala-Flow-Map.html"));
const out = path.resolve(process.argv[3] || "crm-flow-overview.png");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1600, height: 1300 }, colorScheme: "light", deviceScaleFactor: 2 });
  await page.goto("file://" + html);
  await page.addStyleTag({ content: ".wrap{max-width:none} #overview-fig .scroll{width:1474px} #overview-fig svg{width:1440px}" });
  await page.waitForTimeout(300);
  await page.locator("#overview-fig .scroll").screenshot({ path: out });
  await browser.close();
  console.log("wrote", out);
})();
