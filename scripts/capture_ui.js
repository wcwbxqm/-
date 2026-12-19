// 通过 Chrome DevTools Protocol 截取原型界面（用于中期 PPT）
const fs = require('fs');
const path = require('path');

const OUT = process.argv[2];
const BASE = process.argv[3] || 'http://127.0.0.1:8787';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const targets = await (await fetch('http://127.0.0.1:9222/json')).json();
  const page = targets.find((t) => t.type === 'page');
  if (!page) throw new Error('no page target');

  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });

  let seq = 0;
  const pending = new Map();
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    }
  };
  const send = (method, params = {}) => new Promise((res, rej) => {
    const id = ++seq;
    pending.set(id, res);
    ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => {
      if (pending.has(id)) { pending.delete(id); rej(new Error('timeout ' + method)); }
    }, 30000);
  });

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1902, height: 932, deviceScaleFactor: 1, mobile: false });

  let navSeq = 0;
  const nav = async (url, wait = 2500) => {
    navSeq += 1;
    const fresh = url.replace('/#/', `/?shot=${Date.now()}_${navSeq}#/`);
    await send('Page.navigate', { url: fresh });
    await sleep(wait);
  };
  const js = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
    if (r.result && r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  const shot = async (name) => {
    const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    fs.writeFileSync(path.join(OUT, name), Buffer.from(r.result.data, 'base64'));
    console.log('shot', name);
  };

  // 1 首页
  await nav(BASE + '/#/dashboard', 2600);
  await js('document.body.style.zoom="1"');
  await shot('ui_dashboard.png');

  // 2 拍照录入 -> 识别结果
  await nav(BASE + '/#/capture', 3200);
  for (let i = 0; i < 20; i += 1) {
    if (await js('!!document.querySelector("#preSubjectSeg")')) break;
    await sleep(1000);
  }
  await js('document.querySelector(\'#preSubjectSeg button[data-v="数学"]\').click()');
  await sleep(200);
  await js('(function(){const t=document.querySelector("#manualText");t.value="已知二次函数 y=x^2-4x+3，求它的顶点坐标及最小值。";t.dispatchEvent(new Event("input",{bubbles:true}));})()');
  await sleep(400);
  await js('document.querySelector("#recognizeBtn").click()');
  await sleep(5200);
  await js('document.body.style.zoom="0.8"');
  await sleep(700);
  await shot('ui_capture.png');

  // 3 错题详情 + 溯源
  await nav(BASE + '/#/questions', 2200);
  await js('openQuestion("Q001")');
  await sleep(2600);
  await js('document.body.style.zoom="1"');
  await sleep(500);
  await shot('ui_trace.png');
  await js('closeModal()');
  await sleep(400);

  // 4 复习计划
  await nav(BASE + '/#/review', 2400);
  await js('document.body.style.zoom="0.85"');
  await sleep(700);
  await shot('ui_review.png');
  await js('closeModal()');
  await sleep(400);

  // 5 图谱
  await nav(BASE + '/#/graph', 3000);
  await js('document.body.style.zoom="1"');
  await sleep(700);
  await shot('ui_graph.png');

  ws.close();
}

main().catch((e) => { console.error(e); process.exit(1); });


