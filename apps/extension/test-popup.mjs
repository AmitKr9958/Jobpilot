import { CDP } from './tests/cdp-client.mjs';

const c = await CDP.connect(9224);
const ps = await c.attach('6545E11BBA5A0DCE127EE2ACCC1E7E6D');
await c.send('Runtime.enable', {}, ps);
const state = await c.evaluate(ps, `(() => ({
  title: document.title,
  html: document.documentElement.outerHTML.slice(0, 500),
  scripts: Array.from(document.scripts).map(s => s.src)
}))()`);
console.log(JSON.stringify(state, null, 2));
