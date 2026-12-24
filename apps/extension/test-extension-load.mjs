import { CDP } from './tests/cdp-client.mjs';

const c = await CDP.connect(9224);
const targets = await c.targets();
console.log('All targets:');
for (const t of targets) {
  console.log(`  ${t.type}: ${t.url} (${t.targetId})`);
}

// Find service worker
const sw = targets.find(t => t.type === 'service_worker');
if (sw) {
  console.log('\nFound service worker:', sw.targetId, sw.url);
  const ps = await c.attach(sw.targetId);
  await c.send('Runtime.enable', {}, ps);
  const result = await c.evaluate(ps, `(() => ({
    chrome: typeof chrome !== 'undefined',
    runtime: typeof chrome?.runtime !== 'undefined',
    manifest: chrome?.runtime?.getManifest?.(),
  }))()`);
  console.log('Service worker state:', JSON.stringify(result, null, 2));
}
