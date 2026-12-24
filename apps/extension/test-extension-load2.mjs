import { CDP } from './tests/cdp-client.mjs';

const c = await CDP.connect(9224);
const targets = await c.targets();

// Find the extension service worker - try looking at all targets more carefully
console.log('All targets:');
for (const t of targets) {
  console.log(`  ${t.type}: ${t.url} (${t.targetId})`);
}

// Also check chrome://extensions
const extPage = targets.find(t => t.url && t.url.startsWith('chrome://extensions'));
if (extPage) {
  console.log('\nFound extensions page, navigating...');
  const ps = await c.attach(extPage.targetId);
  await c.send('Runtime.enable', {}, ps);
  await c.send('Page.enable', {}, ps);
  await c.send('Page.navigate', { url: 'chrome://extensions' }, ps);
  await new Promise(r => setTimeout(r, 3000));
  
  const result = await c.evaluate(ps, `(() => ({
    html: document.body.innerText.slice(0, 2000)
  }))()`);
  console.log('Extensions page:', result.html);
}
