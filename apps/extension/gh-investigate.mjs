import { chromium } from 'playwright';
const FIX = 'http://127.0.0.1:8765';
const CDP_URL = "http://127.0.0.1:9225";
const browser = await chromium.connectOverCDP(CDP_URL);
const ctx = browser.contexts()[0];
let EXT_ID = 'gdhdpdnbglgeohcmbdeiegicmallefpj';
const targets = await fetch(CDP_URL + '/json/list').then(r=>r.json());
for (const t of targets) { const m=(t.url||'').match(/chrome-extension:\/\/([a-z2-7]{32})\//); if(m){EXT_ID=m[1];break;} }
console.log('EXT_ID=', EXT_ID);
const uniqueUrl = `${FIX}/greenhouse.html?e2e=investigate-${Date.now()}`;
const p = await ctx.newPage();
await p.goto(uniqueUrl, { waitUntil:'load', timeout:15000 });
await p.waitForTimeout(1500);
const total = await p.evaluate(() => document.querySelectorAll('input:not([type=hidden]),select,textarea').length);
console.log('DOM total fields=', total);
const popup = await ctx.newPage();
await popup.goto(`chrome-extension://${EXT_ID}/popup.html`, { waitUntil:'load', timeout:15000 });
const res = await popup.evaluate(async (url) => {
  const tabs = await chrome.tabs.query({ url });
  if(!tabs.length) return { error:'tab not found' };
  const tabId = tabs[0].id;
  // retry a few times for content script readiness
  let lastErr = null;
  for (let i=0;i<10;i++){
    try {
      const r = await chrome.tabs.sendMessage(tabId, { type:'JOBPILOT_SCAN_FIELDS' });
      return { tabId, attempt:i, response:r, lastError: chrome.runtime.lastError?.message || null };
    } catch (e) {
      lastErr = e?.message;
      await new Promise(r=>setTimeout(r,250));
    }
  }
  return { tabId, error:lastErr, lastError: chrome.runtime.lastError?.message || null };
}, uniqueUrl);
console.log('SCAN response:', JSON.stringify(res).slice(0,500));
// detect count
const det = await popup.evaluate(async (url) => {
  const tabs = await chrome.tabs.query({ url });
  return await chrome.tabs.sendMessage(tabs[0].id, { type:'JOBPILOT_DETECT_FIELDS' });
}, uniqueUrl);
console.log('DETECT response count:', det?.data?.length ?? det?.fields?.length);
// tagged count in DOM
const tagged = await p.evaluate(() => document.querySelectorAll('[data-jobpilot-field-id]').length);
console.log('tagged in DOM after scan:', tagged);
await popup.close(); await p.close();
await browser.close();
