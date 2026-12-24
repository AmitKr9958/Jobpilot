import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Testing extension load with --load-extension flag...\n');

  // Use load-extension flag directly
  const browser = await chromium.launch({
    headless: false,
    args: [
      '--no-sandbox', 
      '--disable-gpu',
      `--load-extension=${EXT_PATH}`,
      '--enable-logging=stderr',
      '--v=1'
    ],
  });

  const context = await browser.newContext();
  const page = await context.newPage();
  
  // Listen to console
  page.on('console', msg => console.log(`[PAGE]:`, msg.text()));
  page.on('pageerror', err => console.log('[PAGE ERROR]:', err.message));
  
  // Wait for extension to load
  await page.waitForTimeout(3000);
  
  const cdp = await context.newCDPSession(page);
  const targets = await cdp.send('Target.getTargets');
  console.log('\n--- All Targets ---');
  for (const t of targets.targetInfos) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  await page.goto('https://example.com', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  
  // Check content script
  const result = await page.evaluate(() => ({
    processJobDetection: typeof window.processJobDetection,
    detectJobPosting: typeof window.detectJobPosting,
    documentReady: document.readyState
  }));
  console.log('Content script check:', result);
  
  await context.close();
  await browser.close();
}

runTest().catch(console.error);
