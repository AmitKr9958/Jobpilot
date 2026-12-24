import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Testing extension with direct CDP...\n');

  const userDataDir = path.resolve(__dirname, './test-user-data7');
  
  const context = await chromium.launchPersistentContext(userDataDir, {
    headless: false,
    args: [
      '--no-sandbox', 
      '--disable-gpu',
      `--load-extension=${EXT_PATH}`,
      '--disable-extensions-file-access-check',
    ],
  });

  const page = context.pages()[0] || await context.newPage();
  
  // Try to navigate to the extension page using the extension ID
  // First wait for extension to load
  await page.waitForTimeout(8000);
  
  const cdp = await context.newCDPSession(page);
  const targets = await cdp.send('Target.getTargets');
  
  console.log('\n--- All Targets ---');
  for (const t of targets.targetInfos) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Check for any extension
  const extTargets = targets.targetInfos.filter(t => 
    t.url.startsWith('chrome-extension://') || 
    t.type === 'service_worker'
  );
  console.log('\n--- Extension-related Targets ---');
  for (const t of extTargets) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Try to get version
  const version = await cdp.send('Browser.getVersion');
  console.log('\n--- Browser Version ---');
  console.log(version);
  
  await context.close();
}

runTest().catch(console.error);
