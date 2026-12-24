import { CDP } from './tests/cdp-client.mjs';

const c = await CDP.connect(9224);
const targets = await c.targets();
for (const t of targets) {
  if (t.type === 'page' && t.url.startsWith('chrome-extension://') && t.url.includes('popup')) {
    console.log('Found popup:', t.targetId, t.url);
    const ps = await c.attach(t.targetId);
    await c.send('Runtime.enable', {}, ps);
    const state = await c.evaluate(ps, `(() => ({
      title: document.title,
      bodyText: document.body.innerText.slice(0, 500),
      rootHTML: document.querySelector('#root')?.outerHTML || 'NO ROOT'
    }))()`);
    console.log(JSON.stringify(state, null, 2));
    break;
  }
}
