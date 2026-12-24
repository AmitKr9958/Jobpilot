import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Checking extension service worker...\n');

  const browser = await chromium.launch({
    headless: false,
    args: ['--no-sandbox', '--disable-gpu', '--enable-logging=stderr', '--v=1'],
  });

  const context = await browser.newContext({
    extension: EXT_PATH,
  });
  
  const page = await context.newPage();
  
  // Listen to ALL console messages
  page.on('console', msg => console.log(`[PAGE CONSOLE ${msg.type()}]:`, msg.text()));
  page.on('pageerror', err => console.log('[PAGE ERROR]:', err.message));
  
  // Get browser CDP
  const cdp = await context.newCDPSession(page);
  
  // Wait and check targets
  await page.waitForTimeout(2000);
  
  const targets = await cdp.send('Target.getTargets');
  console.log('\n--- All Targets ---');
  for (const t of targets.targetInfos) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Find service worker
  const sw = targets.targetInfos.find(t => t.type === 'service_worker');
  if (sw) {
    console.log('\n--- Service Worker Found ---');
    const attachResult = await cdp.send('Target.attachToTarget', {
      targetId: sw.targetId,
      flatten: true
    });
    console.log('SW attach result:', attachResult);
    
    const swSessionId = attachResult.sessionId;
    
    // Enable runtime and get console
    await cdp.send('Runtime.enable', {}, swSessionId);
    await cdp.send('Log.enable', {}, swSessionId);
    
    // Set up log listener
    cdp.on('Log.entryAdded', (entry) => {
      console.log(`[SW LOG]: ${entry.entry.text}`);
    });
    cdp.on('Runtime.consoleAPICalled', (entry) => {
      console.log(`[SW CONSOLE]:`, entry.args.map(a => a.value).join(' '));
    });
    
    // Wait for logs
    await page.waitForTimeout(3000);
  }
  
  await page.goto('https://example.com', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  
  await context.close();
  await browser.close();
}

runTest().catch(console.error);
