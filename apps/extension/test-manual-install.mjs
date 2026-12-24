import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Manual install test...\n');

  const userDataDir = path.resolve(__dirname, './test-user-data4');
  
  // Launch with extension
  const context = await chromium.launchPersistentContext(userDataDir, {
    headless: false,
    args: [
      '--no-sandbox', 
      '--disable-gpu',
      `--load-extension=${EXT_PATH}`,
    ],
  });

  const page = context.pages()[0] || await context.newPage();
  
  // Go to extensions page
  await page.goto('chrome://extensions', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(5000);
  
  // Check if extension is there by evaluating the page
  const extInfo = await page.evaluate(() => {
    // Try to find the extension in the shadow DOM
    const extManager = document.querySelector('extensions-manager');
    if (extManager) {
      const shadow = extManager.shadowRoot;
      if (shadow) {
        const items = shadow.querySelectorAll('extensions-item');
        const results = [];
        items.forEach(item => {
          const itemShadow = item.shadowRoot;
          if (itemShadow) {
            const name = itemShadow.querySelector('#name')?.textContent;
            const id = item.getAttribute('id');
            const enabled = item.getAttribute('enabled') === 'true' || item.hasAttribute('enabled');
            results.push({ name, id, enabled });
          }
        });
        return results;
      }
    }
    return 'No extensions-manager found';
  });
  console.log('Extensions found:', extInfo);
  
  // Now navigate to example.com
  await page.goto('https://example.com', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  
  const result = await page.evaluate(() => ({
    processJobDetection: typeof window.processJobDetection,
    detectJobPosting: typeof window.detectJobPosting,
    documentReady: document.readyState
  }));
  console.log('Content script check:', result);
  
  await context.close();
}

runTest().catch(console.error);
