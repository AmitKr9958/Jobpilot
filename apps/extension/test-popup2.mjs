import { CDP } from './tests/cdp-client.mjs';

const c = await CDP.connect(9224);
const ps = await c.attach('6545E11BBA5A0DCE127EE2ACCC1E7E6D');
await c.send('Runtime.enable', {}, ps);
const state = await c.evaluate(ps, `(() => ({
  title: document.title,
  bodyText: document.body.innerText.slice(0, 500),
  rootHTML: document.querySelector('#root')?.outerHTML || 'NO ROOT'
}))()`);
console.log(JSON.stringify(state, null, 2));
