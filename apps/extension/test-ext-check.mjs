import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, '../dist');

async function runTest() {
  console.log('Testing extension installation...\n');

  const userDataDir = path.resolve(__dirname, './test-user-data2');
  
  // First, launch with the extension to install it
  const context = await chromium.launchPersistentContext(userDataDir, {
    headless: false,
    args: [
      '--no-sandbox', 
      '--disable-gpu',
      `--load-extension=${EXT_PATH}`,
    ],
  });

  const page = context.pages()[0] || await context.newPage();
  
  // Wait for extension to install
  await page.waitForTimeout(5000);
  
  const cdp = await context.newCDPSession(page);
  
  // Check for extension in targets
  const targets = await cdp.send('Target.getTargets');
  console.log('\n--- All Targets ---');
  for (const t of targets.targetInfos) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Check extensions
  const extTargets = targets.targetInfos.filter(t => t.url.startsWith('chrome-extension://'));
  console.log('\n--- Extension Targets ---');
  for (const t of extTargets) {
    console.log(`${t.type}: ${t.url} (${t.targetId})`);
  }
  
  // Now try to see if extension is listed in chrome://extensions
  await page.goto('chrome://extensions', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  
  // Get extension info via CDP
  const extensions = await cdp.send('ExtensionManager.getExtensions');
  console.log('\n--- Installed Extensions ---');
  console.log(JSON.stringify(extensions, null, 2));
  
  await context.close();
}

runTest().catch(console.error);
