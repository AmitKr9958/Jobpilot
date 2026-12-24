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
  
  // Just go to example.com
  await page.goto('https://example.com', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  
  console.log('\n--- Checking if content script ran ---\n');
  
  // Try to evaluate something that would show if content script loaded
  const result = await page.evaluate(() => {
    return {
      processJobDetection: typeof window.processJobDetection,
      detectJobPosting: typeof window.detectJobPosting,
      showConfirmationDialog: typeof window.showConfirmationDialog,
      isCareerPage: typeof window.isCareerPage,
      documentReady: document.readyState
    };
  });
  console.log('Page evaluation:', result);
  
  await context.close();
  await browser.close();
}

runTest().catch(console.error);
