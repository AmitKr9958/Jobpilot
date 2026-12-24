import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Checking extension targets...\n');

  const browser = await chromium.launch({
    headless: false,
    args: ['--no-sandbox', '--disable-gpu'],
  });

  const context = await browser.newContext({
    extension: EXT_PATH,
  });
  
  const page = await context.newPage();
  
  // Listen to ALL console messages
  page.on('console', msg => console.log(`[CONSOLE ${msg.type()}]:`, msg.text()));
  page.on('pageerror', err => console.log('[PAGE ERROR]:', err.message));
  
  // Check extension targets
  await page.waitForTimeout(1000);
  
  const targets = context._browserContext._delegate._browserContext._delegate._browserContext._delegate._browserContext._delegate;  // Too complex
  
  // Let's use CDP to check targets
  const cdp = await context.newCDPSession(page);
  
  // Just go to example.com
  await page.goto('https://example.com', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2000);
  
  console.log('\n--- Checking if content script ran ---\n');
  
  // Try to evaluate something that would show if content script loaded
  const result = await page.evaluate(() => {
    return {
      JobPilotLoaded: typeof window.processJobDetection === 'function',
      hasJobPilot: 'JobPilot' in window,
      documentReady: document.readyState
    };
  });
  console.log('Page evaluation:', result);
  
  // Check if there's an error loading the content script
  // Look at the console messages
  await page.waitForTimeout(3000);
  
  await context.close();
  await browser.close();
}

runTest().catch(console.error);
