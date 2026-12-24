import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function testSimpleLoad() {
  console.log('Testing simple extension load...\n');
  
  const browser = await chromium.launch({
    headless: false,
    args: ['--no-sandbox', '--disable-gpu'],
  });

  const context = await browser.newContext({
    extension: EXT_PATH,
  });
  
  const page = await context.newPage();
  
  // Check for extension targets via CDP
  const cdp = await page.context().newCDPSession(page);
  const targets = await cdp.send('Target.getTargets');
  console.log('All targets:');
  for (const t of targets.targetInfos) {
    console.log(`  ${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Check if service worker exists
  const sw = targets.targetInfos.find(t => t.type === 'service_worker');
  if (sw) {
    console.log('\n✓ Service worker found:', sw.url);
  } else {
    console.log('\n✗ No service worker found');
  }
  
  // Go to a page
  await page.goto('http://127.0.0.1:8765/greenhouse-careers.html', { waitUntil: 'domcontentloaded' });
  
  // Check if content script injected
  await page.waitForTimeout(2000);
  
  const hasWindowFunctions = await page.evaluate(() => 
    !!(window.runCareerPageWorkflow && window.showConfirmationDialog)
  );
  console.log('Window functions available:', hasWindowFunctions);
  
  const hasJobPilot = await page.evaluate(() => !!window.detectJobPosting);
  console.log('detectJobPosting available:', hasJobPilot);
  
  await browser.close();
}

testSimpleLoad().catch(console.error);
