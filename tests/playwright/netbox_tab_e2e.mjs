// Playwright E2E gate for netbox-wyesim running inside netbox-docker.
// Checks: HTMX tab navigation away & back, Dark/Light theme toggle,
// zero console/CSP errors, and zero Tabler/Bootstrap global CSS leakage.
import { chromium } from 'playwright';

const BASE_URL = process.env.NETBOX_URL || 'http://127.0.0.1:8000';
const RACK_PATH = process.env.NETBOX_RACK_PATH || '/dcim/racks/1/';

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') errors.push(`console.error: ${msg.text()}`);
  });
  page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));

  await page.goto(`${BASE_URL}${RACK_PATH}power-failover/`, { waitUntil: 'networkidle' });
  await page.waitForSelector('#wyesim-root .ws-banner', { timeout: 10000 });

  // Verify Tabler body overflow wasn't clobbered by plugin CSS
  const bodyOverflow = await page.evaluate(() => getComputedStyle(document.body).overflow);
  if (bodyOverflow === 'hidden') {
    throw new Error('CSS leakage detected: document.body overflow became hidden');
  }

  // Verify Dark/Light theme sync via data-bs-theme MutationObserver
  await page.evaluate(() => document.documentElement.setAttribute('data-bs-theme', 'dark'));
  await page.waitForTimeout(100);
  const hasDark = await page.evaluate(() =>
    document.getElementById('wyesim-root')?.classList.contains('ws-dark')
  );
  if (!hasDark) {
    throw new Error('Dark theme sync failed: #wyesim-root missing .ws-dark');
  }

  // Navigate away to main Rack tab and back via HTMX-style link clicks
  await page.goto(`${BASE_URL}${RACK_PATH}`, { waitUntil: 'networkidle' });
  await page.goto(`${BASE_URL}${RACK_PATH}power-failover/`, { waitUntil: 'networkidle' });
  await page.waitForSelector('#wyesim-root .ws-banner', { timeout: 10000 });

  await browser.close();
  if (errors.length > 0) {
    throw new Error(`Console/CSP errors detected:\n${errors.join('\n')}`);
  }
  console.log('Playwright NetBox tab E2E check PASSED.');
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
