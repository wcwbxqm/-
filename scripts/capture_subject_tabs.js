// 验证数学/物理分科页签
const fs = require('fs');
const path = require('path');
const OUT = process.argv[2];
const BASE = process.argv[3] || 'http://127.0.0.1:8787';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const targets = await (await fetch('http://127.0.0.1:9222/json')).json();
  const page = targets.find((t) => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let seq = 0; const pending = new Map();
  ws.onmessage = (ev) => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } };
  const send = (method, params = {}) => new Promise((res, rej) => {
    const id = ++seq; pending.set(id, res); ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); rej(new Error('timeout ' + method)); } }, 30000);
  });
  await send('Page.enable'); await send('Runtime.enable');
  const js = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
    if (r.result && r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
  };
  const shot = async (name) => {
    const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    fs.writeFileSync(path.join(OUT, name), Buffer.from(r.result.data, 'base64'));
    console.log('shot', name);
  };
  const nav = async (url, wait = 2200) => {
    await send('Page.navigate', { url: url.replace('/#/', `/?tab=${Date.now()}#/`) });
    await sleep(wait);
  };

  await nav(BASE + '/#/review');
  await js('document.querySelector(\'#rSeg button[data-v="物理"]\').click()');
  await sleep(1800);
  await shot('ui_review_physics.png');

  await nav(BASE + '/#/graph');
  await js('document.querySelector(\'#gSeg button[data-v="物理"]\').click()');
  await sleep(2000);
  await shot('ui_graph_physics.png');

  ws.close();
}
main().catch((e) => { console.error(e); process.exit(1); });
