import { chromium } from 'playwright';
import path from 'path';

const EXT_PATH = path.resolve('dist');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    extension: EXT_PATH,
  });
  const page = await context.newPage();

  // Listen for console messages from the extension
  page.on('console', msg => {
    console.log('CONSOLE [extension]:', msg.text());
  });

  // Listen for console messages from page
  page.on('page', async (event) => {
    console.log('PAGE event:', event);
  });

  await page.goto('http://127.0.0.1:8765/greenhouse-careers.html', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('body', { timeout: 5000 });

  // Check immediately what's in window
  const w1 = await page.evaluate(() => ({
    hasRunWorkflow: !!window.runCareerPageWorkflow,
    hasShowConfirmation: !!window.showConfirmationDialog,
  }));
  console.log('Immediate window check:', w1);

  // Check if content script has run by looking for any markers
  const hasContentScript = await page.evaluate(() => {
    // Look for any JobPilot related globals or DOM elements
    return !!(window.JobPilot || 
              document.getElementById('jobpilot-confirmation-modal') ||
              document.querySelector('[class*="jobpilot"]'));
  });
  console.log('Content script markers:', hasContentScript);

  // Wait and check again
  await page.waitForTimeout(3000);
  const w2 = await page.evaluate(() => ({
    hasRunWorkflow: !!window.runCareerPageWorkflow,
    hasShowConfirmation: !!window.showConfirmationDialog,
  }));
  console.log('After 3s wait:', w2);

  // Check for any console messages that might indicate errors
  console.log('Done checking');

  await context.close();
  await browser.close();
})().catch(console.error);
