import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, 'dist');

async function testContentScript() {
  console.log('Testing content script injection...\n');
  
  const userDataDir = path.resolve(__dirname, 'test-user-data-2');
  
  const context = await chromium.launchPersistentContext(userDataDir, {
    headless: false,
    args: [
      `--load-extension=${EXT_PATH}`,
      `--no-sandbox`,
      `--disable-gpu`,
      `--disable-extensions-except=${EXT_PATH}`,
    ],
  });
  
  const page = await context.newPage();
  
  // Listen to console messages
  page.on('console', msg => {
    console.log(`[CONSOLE ${msg.type()}]: ${msg.text()}`);
  });
  
  page.on('pageerror', err => {
    console.log(`[PAGE ERROR]: ${err.message}`);
  });
  
  // Navigate to a test page
  await page.goto('http://127.0.0.1:8765/greenhouse-careers.html', { waitUntil: 'domcontentloaded' });
  console.log('\nNavigated to fixture page');
  
  // Check for window functions
  for (let i = 0; i < 30; i++) {
    await page.waitForTimeout(500);
    const hasFunctions = await page.evaluate(() =>
      !!(window.runCareerPageWorkflow && window.showConfirmationDialog)
    );
    if (hasFunctions) {
      console.log(`✓ Window functions available after ${(i+1)*500}ms`);
      break;
    }
    console.log(`  ... waiting, ${(i+1)*500}ms elapsed`);
  }
  
  // Check if content script log appears
  const contentScriptLoaded = await page.evaluate(() => {
    return !!(window.processJobDetection || window.detectJobPosting || window.isCareerPage);
  });
  console.log(`\nContent script functions exposed: ${contentScriptLoaded}`);
  
  await context.close();
}

testContentScript().catch(console.error);
