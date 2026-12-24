import { chromium } from 'playwright';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXT_PATH = path.resolve(__dirname, 'dist');

async function testPersistentContext() {
  console.log('Testing with persistent context and --load-extension...\n');
  
  const userDataDir = path.resolve(__dirname, 'test-user-data');
  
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
  
  // Check for extension targets via CDP
  const cdp = await context.newCDPSession(page);
  const targets = await cdp.send('Target.getTargets');
  
  console.log('\nAll CDP targets:');
  targets.targetInfos.forEach((t, i) => {
    console.log(`  ${i}: type=${t.type}, title=${t.title}, url=${t.url}`);
  });
  
  const swTargets = targets.targetInfos.filter(t => t.type === 'service_worker');
  console.log(`\nService worker targets: ${swTargets.length}`);
  swTargets.forEach(t => console.log(`  - ${t.url}`));
  
  const extTargets = targets.targetInfos.filter(t => t.url?.startsWith('chrome-extension://'));
  console.log(`\nExtension targets: ${extTargets.length}`);
  extTargets.forEach(t => console.log(`  - ${t.url}`));
  
  // Navigate to a test page
  await page.goto('http://127.0.0.1:8765/greenhouse-careers.html', { waitUntil: 'domcontentloaded' });
  console.log('\nNavigated to fixture page');
  
  // Check for window functions
  for (let i = 0; i < 20; i++) {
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
  
  await context.close();
}

testPersistentContext().catch(console.error);
