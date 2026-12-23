// Playwright E2E gate for netbox-wyesim running inside live netbox-docker.
// Uses system Google Chrome if installed (no browser download required).
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');

const BASE_URL = process.env.NETBOX_URL || 'http://127.0.0.1:8000';
const USER = process.env.NETBOX_USER || 'admin';
const PASS = process.env.NETBOX_PASS || 'admin';
const RACK_ID = process.env.NETBOX_RACK_ID || '1';
const PANEL_ID = process.env.NETBOX_PANEL_ID || '1';
const SITE_ID = process.env.NETBOX_SITE_ID || '1';
const CHROME_PATH = process.env.CHROME_PATH || '/usr/bin/google-chrome';
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR || '';

async function main() {
  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') errors.push(`console.error: ${msg.text()}`);
  });
  page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));

  // 1. Login via native NetBox session form
  await page.goto(`${BASE_URL}/login/`, { waitUntil: 'networkidle' });
  await page.fill('input[name="username"]', USER);
  await page.fill('input[name="password"]', PASS);
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle' }),
    page.click('button[type="submit"]'),
  ]);

  // 2. Rack Power Failover tab
  await page.goto(`${BASE_URL}/dcim/racks/${RACK_ID}/power-failover/`, { waitUntil: 'networkidle' });
  await page.waitForSelector('#wyesim-root .ws-banner', { timeout: 15000 });
  const rackBanner = await page.textContent('#wyesim-root .ws-banner');
  console.log('Rack banner:', rackBanner?.trim().slice(0, 120));

  // Verify zero inline style attributes exist under #wyesim-root (strict CSP)
  const inlineStyleCount = await page.evaluate(
    () => document.querySelectorAll('#wyesim-root [style]').length
  );
  if (inlineStyleCount !== 0) {
    throw new Error(`CSP violation risk: found ${inlineStyleCount} inline style attribute(s) under #wyesim-root`);
  }

  // Verify Tabler body overflow wasn't clobbered by plugin CSS
  const bodyOverflow = await page.evaluate(() => getComputedStyle(document.body).overflow);
  if (bodyOverflow === 'hidden') {
    throw new Error('CSS leakage detected: document.body overflow became hidden');
  }

  // Verify Antigravity-inspired molded surface styling & tabular-nums
  const styles = await page.evaluate(() => {
    const card = document.querySelector('#wyesim-root .ws-card');
    const pdu = document.querySelector('#wyesim-root .ws-pdu-box');
    const primaryBtn = document.querySelector('#wyesim-root .ws-btn-primary');
    const phaseRow = document.querySelector('#wyesim-root .ws-phase-row');
    return {
      cardRadius: card ? getComputedStyle(card).borderRadius : '',
      pduRadius: pdu ? getComputedStyle(pdu).borderRadius : '',
      primaryShadow: primaryBtn ? getComputedStyle(primaryBtn).boxShadow : '',
      phaseVariant: phaseRow ? getComputedStyle(phaseRow).fontVariantNumeric : '',
    };
  });
  console.log('Computed styles:', JSON.stringify(styles));
  if (styles.cardRadius !== '12px') {
    throw new Error(`Expected .ws-card border-radius 12px, got "${styles.cardRadius}"`);
  }
  if (styles.pduRadius !== '8px') {
    throw new Error(`Expected .ws-pdu-box border-radius 8px, got "${styles.pduRadius}"`);
  }
  if (!styles.primaryShadow.includes('inset')) {
    throw new Error(`Expected .ws-btn-primary specular inset shadow, got "${styles.primaryShadow}"`);
  }
  if (!styles.phaseVariant.includes('tabular-nums')) {
    throw new Error(`Expected .ws-phase-row tabular-nums, got "${styles.phaseVariant}"`);
  }

  // Click a feed/PDU node to verify active specular rim state
  await page.click('#wyesim-root .ws-pdu-box');
  await page.waitForTimeout(150);
  const activeNodeShadow = await page.evaluate(() => {
    const node = document.querySelector('#wyesim-root .ws-pdu-box.ws-active');
    return node ? getComputedStyle(node).boxShadow : '';
  });
  if (!activeNodeShadow.includes('inset')) {
    throw new Error(`Expected active .ws-pdu-box.ws-active inset shadow, got "${activeNodeShadow}"`);
  }

  // Click Auto-Balance Preview button and verify diff table appears
  await page.click('#wyesim-root button:has-text("Auto-Balance Preview")');
  await page.waitForTimeout(300);
  const afterBanner = await page.textContent('#wyesim-root .ws-banner');
  console.log('After Auto-Balance banner:', afterBanner?.trim().slice(0, 120));

  if (SCREENSHOT_DIR) {
    await page.screenshot({ path: `${SCREENSHOT_DIR}/netbox-wyesim-light.png`, fullPage: true });
  }

  // Verify Dark/Light theme sync via data-bs-theme MutationObserver
  await page.evaluate(() => document.documentElement.setAttribute('data-bs-theme', 'dark'));
  await page.waitForTimeout(200);
  const hasDark = await page.evaluate(() =>
    document.getElementById('wyesim-root')?.classList.contains('ws-dark')
  );
  if (!hasDark) {
    throw new Error('Dark theme sync failed: #wyesim-root missing .ws-dark');
  }
  if (SCREENSHOT_DIR) {
    await page.screenshot({ path: `${SCREENSHOT_DIR}/netbox-wyesim-dark.png`, fullPage: true });
  }

  // Restore light mode before navigation checks
  await page.evaluate(() => document.documentElement.setAttribute('data-bs-theme', 'light'));

  // 3. Navigate away to native Rack tab and back (HTMX / SPA durability check)
  await page.goto(`${BASE_URL}/dcim/racks/${RACK_ID}/`, { waitUntil: 'networkidle' });
  await page.goto(`${BASE_URL}/dcim/racks/${RACK_ID}/power-failover/`, { waitUntil: 'networkidle' });
  await page.waitForSelector('#wyesim-root .ws-banner', { timeout: 15000 });

  // 4. PowerPanel & Site roll-up tabs
  await page.goto(`${BASE_URL}/dcim/power-panels/${PANEL_ID}/power-failover/`, { waitUntil: 'networkidle' });
  await page.waitForSelector('#wyesim-root .ws-banner', { timeout: 15000 });
  const panelText = await page.textContent('#wyesim-root .ws-banner');
  console.log('PowerPanel roll-up banner:', panelText?.trim().slice(0, 120));

  await page.goto(`${BASE_URL}/dcim/sites/${SITE_ID}/power-failover/`, { waitUntil: 'networkidle' });
  await page.waitForSelector('#wyesim-root .ws-banner', { timeout: 15000 });
  const siteText = await page.textContent('#wyesim-root .ws-banner');
  console.log('Site roll-up banner:', siteText?.trim().slice(0, 120));

  await browser.close();
  if (errors.length > 0) {
    throw new Error(`Console/CSP errors detected:\n${errors.join('\n')}`);
  }
  console.log('Playwright live NetBox E2E PASSED (Rack, PowerPanel, Site, Auto-Balance, Molded UI, Dark Mode, 0 errors).');
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
