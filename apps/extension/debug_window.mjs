import { chromium } from 'playwright';
import path from 'path';

const EXT_PATH = path.resolve('dist');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    extension: EXT_PATH,
  });
  const page = await context.newPage();

  await page.goto('http://127.0.0.1:8765/greenhouse-careers.html', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('body', { timeout: 5000 });

  // Check immediately what's in window
  const w1 = await page.evaluate(() => ({
    hasRunWorkflow: !!window.runCareerPageWorkflow,
    hasShowConfirmation: !!window.showConfirmationDialog,
    winKeys: Object.keys(window).filter(k => k.includes('Career') || k.includes('Confirm') || k.includes('Job') || k.includes('run') || k.includes('show')).slice(0, 20),
  }));
  console.log('Immediate window check:', w1);

  // Wait a bit and check again
  await page.waitForTimeout(2000);
  const w2 = await page.evaluate(() => ({
    hasRunWorkflow: !!window.runCareerPageWorkflow,
    hasShowConfirmation: !!window.showConfirmationDialog,
  }));
  console.log('After 2s wait:', w2);

  // Try calling the function
  try {
    const result = await page.evaluate(() => {
      if (window.runCareerPageWorkflow) {
        return 'function exists and can be called';
      }
      return 'function not available';
    });
    console.log('Can call function:', result);
  } catch(e) {
    console.log('Error calling function:', e.message);
  }

  // Check if content script DOM elements exist
  const modal = await page.$('#jobpilot-confirmation-modal');
  console.log('Modal DOM exists:', modal !== null);

  // Check for any JobPilot related elements
  const jobPilotElements = await page.$$('[class*="jobpilot"], [id*="jobpilot"]');
  console.log('JobPilot elements found:', jobPilotElements.length);

  await context.close();
  await browser.close();
})().catch(console.error);