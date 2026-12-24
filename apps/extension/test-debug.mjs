import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');
const FIXTURES = 'http://127.0.0.1:8765';

async function runDebugTest() {
  console.log('Launching debug test...\n');

  const browser = await chromium.launch({
    headless: false,
    args: ['--no-sandbox', '--disable-gpu'],
  });

  const context = await browser.newContext({
    extension: EXT_PATH,
  });
  
  const page = await context.newPage();
  
  // Listen to console messages
  page.on('console', msg => console.log(`[CONSOLE ${msg.type()}]:`, msg.text()));
  page.on('pageerror', err => console.log('[PAGE ERROR]:', err.message));
  
  await page.goto(`${FIXTURES}/greenhouse-careers.html`, { waitUntil: 'domcontentloaded' });
  console.log('Navigated to page\n');
  
  // Wait and check for window functions
  for (let i = 0; i < 30; i++) {
    await page.waitForTimeout(500);
    const hasFunctions = await page.evaluate(() => ({
      runCareerPageWorkflow: !!window.runCareerPageWorkflow,
      showConfirmationDialog: !!window.showConfirmationDialog,
      detectJobPosting: !!window.detectJobPosting,
      isCareerPage: !!window.isCareerPage,
      detectCareerPageAndJobs: !!window.detectCareerPageAndJobs,
      processJobDetection: !!window.processJobDetection,
    }));
    console.log(`Check ${i+1}:`, hasFunctions);
    if (hasFunctions.runCareerPageWorkflow) {
      console.log('Window functions found!');
      break;
    }
  }
  
  // Check extension targets
  const targets = await context.targets();
  console.log('\nAll targets:');
  for (const t of targets) {
    console.log(`  ${t.type()}: ${t.url()}`);
  }
  
  await context.close();
  await browser.close();
}

runDebugTest().catch(console.error);
