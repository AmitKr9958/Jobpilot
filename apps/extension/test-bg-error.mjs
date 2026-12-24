import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Testing extension background errors...\n');

  const userDataDir = path.resolve(__dirname, './test-user-data3');
  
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
  
  // Listen to all console messages
  page.on('console', msg => console.log(`[PAGE]:`, msg.text()));
  page.on('pageerror', err => console.log('[PAGE ERROR]:', err.message));
  
  // Wait for extension to install
  await page.waitForTimeout(5000);
  
  const cdp = await context.newCDPSession(page);
  
  // Check for service worker
  const targets = await cdp.send('Target.getTargets');
  console.log('\n--- All Targets ---');
  for (const t of targets.targetInfos) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Check extensions page
  await page.goto('chrome://extensions', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  
  // Get targets again
  const targets2 = await cdp.send('Target.getTargets');
  console.log('\n--- Targets after extensions page ---');
  for (const t of targets2.targetInfos) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Find extension targets
  const extTargets = targets2.targetInfos.filter(t => t.url.startsWith('chrome-extension://'));
  for (const t of extTargets) {
    console.log('\n--- Found extension target ---');
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
    
    if (t.type === 'service_worker') {
      const attachResult = await cdp.send('Target.attachToTarget', {
        targetId: t.targetId,
        flatten: true
      });
      const sessionId = attachResult.sessionId;
      
      await cdp.send('Runtime.enable', {}, sessionId);
      await cdp.send('Log.enable', {}, sessionId);
      await cdp.send('Console.enable', {}, sessionId);
      
      // Listen for logs
      cdp.on('Log.entryAdded', (entry) => {
        console.log(`[SW LOG]: ${entry.entry.text}`);
      });
      cdp.on('Runtime.consoleAPICalled', (entry) => {
        console.log(`[SW CONSOLE]:`, entry.args.map(a => a.value).join(' '));
      });
      
      await page.waitForTimeout(3000);
    }
  }
  
  await context.close();
}

runTest().catch(console.error);
