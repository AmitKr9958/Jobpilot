import { CDP } from './tests/cdp-client.mjs';

const c = await CDP.connect(9224);
const targets = await c.targets();
for (const t of targets) {
  if (t.type === 'page' && t.url.startsWith('chrome-extension://') && t.url.includes('popup')) {
    console.log('Found popup:', t.targetId, t.url);
    const ps = await c.attach(t.targetId);
    await c.send('Runtime.enable', {}, ps);
    await c.send('Log.enable', {}, ps);
    await c.send('Console.enable', {}, ps);
    // Reload the page
    await c.send('Page.reload', {}, ps);
    await new Promise(r => setTimeout(r, 5000));
    // Get console messages
    const consoleMsgs = await c.evaluate(ps, `(() => {
      return Array.from(window.__consoleMessages || []).map(m => ({type: m.type, text: m.text}));
    })()`);
    console.log('Console messages:', consoleMsgs);
    const state = await c.evaluate(ps, `(() => ({
      title: document.title,
      bodyText: document.body.innerText.slice(0, 500),
      rootHTML: document.querySelector('#root')?.outerHTML || 'NO ROOT',
      scripts: Array.from(document.scripts).map(s => s.src)
    }))()`);
    console.log(JSON.stringify(state, null, 2));
    break;
  }
}
