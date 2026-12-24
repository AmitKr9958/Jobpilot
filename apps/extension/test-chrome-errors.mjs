import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Checking Chrome logs...\n');

  const userDataDir = path.resolve(__dirname, './test-user-data5');
  
  const context = await chromium.launchPersistentContext(userDataDir, {
    headless: false,
    args: [
      '--no-sandbox', 
      '--disable-gpu',
      `--load-extension=${EXT_PATH}`,
      '--enable-logging=stderr',
      '--v=1'
    ],
  });

  const page = context.pages()[0] || await context.newPage();
  
  // Listen to console
  page.on('console', msg => console.log(`[PAGE]:`, msg.text()));
  page.on('pageerror', err => console.log('[PAGE ERROR]:', err.message));
  
  // Wait for extension to install
  await page.waitForTimeout(5000);
  
  const cdp = await context.newCDPSession(page);
  
  // Try to get browser logs
  const logTypes = await cdp.send('Log.getLogTypes');
  console.log('Log types:', logTypes);
  
  for (const type of logTypes) {
    const entries = await cdp.send('Log.getEntries', { type });
    console.log(`\n--- ${type} logs ---`);
    for (const entry of entries.entries) {
      console.log(entry);
    }
  }
  
  await context.close();
}

runTest().catch(console.error);
