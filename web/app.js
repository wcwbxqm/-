"use strict";
const $ = (s) => document.querySelector(s);
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const pct = (x) => Math.round(x * 100) + "%";
const opt = (x, v) =>
  "<option " + (x === v ? "selected" : "") + ">" + esc(x) + "</option>";
const chip = (v, cl = "") => `<span class="badge ${cl}">${esc(v)}</span>`;
const bar = (x) => `<div class="bar"><div style="width:${pct(x)}"></div></div>`;
const chain = (a) =>
  '<div class="chain">' +
  a.map((k) => "<span>" + esc(k) + "</span>").join(" → ") +
  "</div>";
const icons = [
  "M4 5h16v16H4z M8 3v4m8-4v4M4 10h16M9 15l2 2 4-4",
  "M5 3h10l4 4v14H5zM12 10v7m-3.5-3.5h7",
  "M3 5q4-2 9 0 5-2 9 0v15q-4-2-9 0-4-2-9 0zM12 5v15",
  "M3 3h6v6H3zM15 3h6v6h-6zM9 16h6v6H9zM6 9v3h12V9m-6 3v4",
  "M4 3v18h17M9 16v-4m5 4V6m5 10V9",
  "M3 6h4m4 0h10M3 12h11m4 0h3M3 18h4m4 0h10M7 4h4v4H7zM14 10h4v4h-4zM7 16h4v4H7z",
];
const pages = [
  "今日复习",
  "录入题目",
  "我的题库",
  "知识图谱",
  "学习报告",
  "复习设置",
];
const ratings = ["忘记", "困难", "记得", "轻松"];
let sub,
  report,
  plan,
  offset = 0,
  page = 0,
  index = 0,
  library = [],
  revision = 0,
  timer,
  busy = false;
const drafts = new Map();
function toast(s) {
  const box = $("#toast");
  if ($("dialog").open) $("dialog").append(box);
  else document.body.append(box);
  box.textContent = s;
  clearTimeout(timer);
  timer = setTimeout(() => (box.textContent = ""), 4400);
}
function modal(html) {
  $("#dialog").innerHTML = html;
  $("dialog").showModal();
}
function closeBox() {
  $("dialog").close();
}
async function api(path, body) {
  const res = await fetch(
    "/api/" + path,
    !body
      ? {}
      : body instanceof FormData
        ? { method: "POST", body }
        : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          },
  );
  const json = await res.json();
  if (!res.ok)
    throw Error(
      typeof json.detail === "string"
        ? json.detail
        : "请检查输入长度、格式和必填项",
    );
  return json;
}
window.addEventListener("unhandledrejection", (e) => {
  toast(e.reason.message || "请求失败，请检查本机服务");
});
async function lock(fn) {
  if (busy) return;
  busy = true;
  const button = document.activeElement;
  if (button?.tagName === "BUTTON") button.disabled = true;
  try {
    await fn();
  } finally {
    busy = false;
    if (button) button.disabled = false;
  }
}
function query(route) {
  return route + "?sub=" + encodeURIComponent(sub);
}
async function boot(selected) {
  const names = await api("subjects");
  sub = selected || names[0];
  $("#sub").innerHTML = names.map((n) => opt(n, sub)).join("");
  $("#sub").onchange = () => {
    sub = $("#sub").value;
    offset = 0;
    go(page);
  };
  await go(selected ? 3 : 0);
}
async function go(n) {
  page = n;
  const ver = ++revision;
  $("nav").innerHTML = pages
    .map(
      (name, i) =>
        `<button class="${i === page ? "active" : ""}" onclick="go(${i})"><svg width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[i]}"/></svg>${name}</button>`,
    )
    .join("");
  $("h1").textContent = pages[n];
  $("#tools").innerHTML = "";
  $("#body").innerHTML = "<small>正在读取…</small>";
  const data = await api(query("report"));
  if (ver !== revision) return;
  report = data;
  $("#date").textContent = new Date(
    report.today + "T12:00:00",
  ).toLocaleDateString("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "long",
  });
  if (n === 0) {
    $("#body").innerHTML = "<small>正在安排练习…</small>";
    const p = await api("plan", { sub, offset });
    if (ver !== revision) return;
    plan = p;
    index = 0;
    review();
  } else if (n === 1) record();
  else if (n === 2) {
    const list = await api(query("items"));
    if (ver !== revision) return;
    library = list;
    showLibrary();
  } else if (n === 3) knowledge();
  else if (n === 4) stats();
  else settings();
}
function wave() {
  const f = (x, j) =>
    116 +
    22 * Math.sin(x / 55 + j * 0.12) -
    54 * Math.exp(-((x - 360 + j * 3) ** 2) / 6400) -
    j * 1.6;
  let s =
    '<svg viewBox="0 0 600 170" preserveAspectRatio="none"><defs><linearGradient id="curve"><stop stop-color="#adc7ff" stop-opacity="0"/><stop offset=".53" stop-color="#b1dfff" stop-opacity=".65"/><stop offset="1" stop-color="#a9efd6" stop-opacity=".8"/></linearGradient></defs>';
  for (let j = 0; j < 28; j++) {
    let d = "";
    for (let x = 0; x <= 600; x += 4)
      d += (x ? "L" : "M") + x + " " + f(x, j).toFixed(1);
    s +=
      '<path d="' +
      d +
      '" stroke="url(#curve)" fill="none" stroke-width="' +
      (j === 16 ? 2 : 0.65) +
      '"/>';
  }
  for (let x of [186, 310, 460])
    s += `<circle cx="${x}" cy="${f(x, 16)}" r="9" fill="#b3ffdf" opacity=".22"/><circle cx="${x}" cy="${f(x, 16)}" r="4" fill="#b3ffdf"/>`;
  return s + "</svg>";
}
function review() {
  $("#tools").innerHTML =
    '<div class="tabs">' +
    ["今天", "明天"]
      .map(
        (v, i) =>
          `<button class="${offset === i ? "active" : ""}" onclick="offset=${i};go(0)">${v}</button>`,
      )
      .join("") +
    "</div>";
  const tasks = plan.tasks,
    done = plan.done.length,
    total = done + tasks.length;
  const q = tasks[index];
  $("#body").innerHTML =
    `<div class="banner">${wave()}<small>${esc(sub)}　/　${offset ? "明日预排 · " + plan.day : "今日进度"}</small><div><b>${offset ? total : done}</b><span>${offset ? "道练习" : " / " + total + " 道已完成"}</span></div>${offset ? "<small>随今日评分更新</small>" : bar(total ? done / total : 0)}</div>
  ${total < plan.quota ? '<p class="notice">当前可安排 ' + total + " 道。请在题库补充答案，或录入带答案的例题。</p>" : ""}
  ${
    !q
      ? `<div class="panel"><h2>${done ? "已完成今日练习" : "暂时没有可复习的题目"}</h2><button class="primary spaced" onclick="go(${done ? 4 : 1})">${done ? "查看学习报告" : "录入题目"}</button></div>`
      : `<div class="grid"><div class="panel list"><div class="between"><h2>练习清单</h2><small>剩余 ${tasks.length} 道</small></div>
  <div class="queue">${tasks.map((v, i) => `<button class="task ${i === index ? "active" : ""}" onclick="index=${i};review()"><span class="num">${String(i + 1).padStart(2, "0")}</span><div><strong>${esc(v.topic)}</strong><small>${esc(v.reason)} · ${v.level}</small></div><em>›</em></button>`).join("")}</div>
  ${plan.done.map((v) => `<div class="task"><span class="num ok">✓</span><small>${esc(v.topic)} · ${ratings[v.grade]}</small></div>`).join("")}</div>
  <div class="panel problem"><div class="between"><div class="row">${chip(q.kind, q.kind === "错题" ? "warn" : "ok")}<strong>${esc(q.topic)}</strong></div><small>${esc(q.source)}</small></div>
  <div class="question">${esc(q.text)}</div>
  <div class="sep"></div><div class="between"><h3>复习顺序</h3><button class="link" onclick="trace(${q.id})">查看溯源 ↗</button></div>${chain(q.chain)}
  <small>掌握估计 ${pct(q.mastery)}　·　${q.recall == null ? "未自评" : "留存估计 " + pct(q.recall)}</small>
  <div id="reveal" class="spaced"><button class="primary full" onclick="reveal()">查看参考答案</button></div></div></div>`
  }`;
  const active = $(".task.active");
  if (active)
    active.parentNode.scrollLeft =
      active.offsetLeft - active.parentNode.offsetLeft;
}
function reveal() {
  const q = plan.tasks[index];
  $("#reveal").innerHTML =
    `<div class="answer"><strong>参考答案</strong>\n${esc(q.answer)}</div>${source(q)}
  ${offset ? "<small>预排题目明天可评分</small>" : '<small>“困难”表示答对但不熟练。</small><div class="grades">' + ratings.map((v, i) => `<button onclick="lock(()=>grade(${q.id},${i}))">${v}</button>`).join("") + "</div>"}`;
}
async function grade(id, grade) {
  const r = await api("grade", { id, grade });
  toast("已记录 · 知识掌握 " + pct(r.mastery) + " · 下次复习 " + r.due);
  await go(0);
}
function source(q) {
  return q.url
    ? `<a target="_blank" rel="noreferrer" href="${esc(q.url)}">查看参考来源 ↗</a>`
    : "";
}
async function trace(id) {
  const r = await api("trace/" + id),
    q = r.item;
  modal(`<h2>错题溯源</h2><p>${esc(q.text)}</p><div class="row">${chip(q.mode)}${chip("匹配 " + pct(q.confidence))}${chip(q.level)}${q.cause !== "无" ? chip("可能错因 · " + q.cause, "warn") : ""}</div>
  <div class="sep"></div><h3>复习顺序</h3>${chain(r.chain)}
  <small>先修点掌握估计低于 70% 时，按补漏分排序。</small>
  ${r.candidates.map((v) => `<div class="entry"><div class="between"><b>${esc(v.name)}</b><strong>${v.score.toFixed(3)}</strong></div>${bar(v.score)}<small>掌握 ${pct(v.p)}　·　近 7 天错误 ${v.errors} 次　·　深度 ${v.depth}　·　路径强度 ${v.strength}</small></div>`).join("")}
  <details><summary>评分公式与检索候选</summary><p>补漏分 = [0.6 × (1 − 掌握) + 0.25 × min(错误次数 / 3, 1) + 0.15 × 路径强度] × 0.88 的深度次方</p><small>本科目检索结果 · 匹配值仅供参考</small>
  ${r.retrieval.map((v) => `<p>${esc(v.name)} · 融合分 ${v.score}<small>BM25 ${v.bm25} / 余弦 ${v.cosine} / 命中 ${esc(v.hits.join("、") || "字词片段")}</small></p>`).join("")}</details>`);
}
function record() {
  const draft = drafts.get(sub) || {};
  $("#body").innerHTML =
    `<div class="panel narrow"><div class="between"><h2>录入到${esc(sub)}</h2></div>
  ${report.nodes.length ? "" : '<p class="notice">新科目需要先建立自己的知识点。 <button class="link" onclick="go(3)">建立知识点 →</button></p>'}
  <label>题目类型<select id="kind">${["错题", "例题"].map((v) => opt(v, draft.kind)).join("")}</select></label>
  <small>录入例题不影响掌握度。</small>
  <label>导入图片或文件</label><div class="file"><input id="file" type="file" accept=".jpg,.jpeg,.png,.webp,.bmp,.md,.txt,.docx,.pdf"><button onclick="lock(readFile)">读取文件</button></div>
  <small id="mode">图片、TXT、MD、DOCX、PDF · 最大 12 MB</small>
  <label>题干与答案<textarea id="raw" rows="7" placeholder="每题另起一行，用 1.、2. 编号。小问保留 (1)(2)。题后可写“答案：…”">${esc(draft.text)}</textarea></label>
  <div class="between"><span></span><button class="primary" onclick="lock(preview)">拆题并核对</button></div></div>
  <div id="preview" class="narrow spaced"></div>`;
  $("#raw").oninput = $("#kind").onchange = () => {
    drafts.set(sub, { text: $("#raw").value, kind: $("#kind").value });
    $("#preview").replaceChildren();
  };
}
async function readFile() {
  const file = $("#file").files[0];
  if (!file) return toast("请先选择文件");
  const data = new FormData();
  data.append("sub", sub);
  data.append("file", file);
  const area = $("#raw"),
    status = $("#mode");
  status.textContent = "正在读取，请稍候…";
  try {
    const r = await api("import", data);
    if (area !== $("#raw")) return;
    area.value = (area.value.trim() + "\n" + r.text).trim();
    area.oninput();
    status.textContent = r.mode + " · 已追加到编辑区";
  } catch (e) {
    status.textContent = "请重新选择文件或手动粘贴";
    throw e;
  }
}
async function preview() {
  if (!report.nodes.length) return toast("请先在知识图谱中建立该科知识点");
  const target = $("#preview"),
    rows = await api("preview", { sub, text: $("#raw").value });
  target.innerHTML =
    `<h2>核对 ${rows.length} 道题</h2>` +
    rows
      .map((v, i) => {
        const top = v.candidates[0];
        return `<div class="panel spaced edit"><h3>第 ${i + 1} 题</h3>
    <label>题干<textarea rows="3">${esc(v.text)}</textarea></label>
    <label>主知识点<select><option value="">${top ? "推荐 · " + esc(top.name) + " " + pct(top.confidence) : "请选择"}</option>${report.nodes.map((g) => opt(g.name)).join("")}</select></label>
    <label>参考答案<textarea rows="2" placeholder="补全答案后可加入复习。">${esc(v.answer)}</textarea></label></div>`;
      })
      .join("") +
    '<button class="primary full spaced" onclick="lock(saveRows)">保存并查看溯源</button>';
  target.scrollIntoView({ behavior: "smooth" });
}
async function saveRows() {
  const items = [...document.querySelectorAll(".edit")].map((d) => ({
    text: d.querySelector("textarea").value,
    answer: d.querySelectorAll("textarea")[1].value,
    topic: d.querySelector("select").value,
  }));
  const s = sub;
  const rows = await api("questions", { sub, items, kind: $("#kind").value });
  drafts.delete(s);
  if (sub !== s) return;
  await go(2);
  await trace(rows[0].id);
}
function showLibrary() {
  $("#tools").innerHTML =
    '<button class="primary" onclick="go(1)">＋ 录入题目</button>';
  $("#body").innerHTML =
    `<div class="panel"><div class="grid two"><input type="search" placeholder="搜索题干或知识点" id="search" oninput="filterItems()"><select id="filter" onchange="filterItems()">${["全部题目", "错题", "例题", "练习", "待补答案"].map((v) => opt(v)).join("")}</select></div><div id="results"></div></div>`;
  filterItems();
}
function filterItems() {
  const word = $("#search").value.trim(),
    kind = $("#filter").value;
  const rows = library.filter(
    (q) =>
      (q.topic + q.text).includes(word) &&
      (kind === "全部题目" ||
        q.kind === kind ||
        (kind === "待补答案" && !q.answer)),
  );
  $("#results").innerHTML =
    '<small class="spaced">共 ' +
    rows.length +
    " 道</small>" +
    rows
      .map(
        (
          q,
        ) => `<div class="entry"><div class="between"><div class="row">${chip(q.kind, q.kind === "错题" ? "warn" : "")}<strong>${esc(q.topic)}</strong>${q.answer ? "" : chip("待补答案", "warn")}</div><small>到期 ${q.due}</small></div><p>${esc(q.text)}</p>
  <div class="between"><small>${esc(q.source)} · ${q.mode} · ${q.level}</small><div class="row"><button onclick="editAnswer(${q.id})">${q.answer ? "核对" : "补充"}答案</button><button class="link" onclick="trace(${q.id})">查看溯源 ↗</button></div></div></div>`,
      )
      .join("");
}
function editAnswer(id) {
  const q = library.find((r) => r.id === id);
  modal(
    `<h2>核对答案</h2><p>${esc(q.text)}</p>${source(q)}<textarea id="fix" rows="5">${esc(q.answer)}</textarea><button class="primary spaced" onclick="lock(()=>fix(${id}))">保存答案</button>`,
  );
}
async function fix(id) {
  const r = await api("answer", { id, answer: $("#fix").value });
  Object.assign(
    library.find((q) => q.id === id),
    r,
  );
  closeBox();
  filterItems();
  toast("答案已更新");
}
function newSubject() {
  modal(
    '<h2>新建科目</h2><label>科目名称<input id="newsub" maxlength="50" placeholder="输入新科目"></label><button class="primary spaced" onclick="lock(createSubject)">创建并建立知识点</button>',
  );
}
async function createSubject() {
  const s = await api("subject", { sub: $("#newsub").value });
  closeBox();
  offset = 0;
  await boot(s);
}
function knowledge() {
  const gs = report.nodes;
  $("#tools").innerHTML =
    '<button class="primary" onclick="addChain()">＋ 添加路径</button>';
  $("#body").innerHTML =
    `<div class="panel"><div class="between"><h2>先修关系</h2><small>${gs.length} 个知识点 · ${gs.reduce((s, g) => s + Object.keys(g.parents).length, 0)} 条边</small></div>

  ${!gs.length ? "<p>添加路径时可输入单个知识点，也可按学习顺序输入多级先修关系。</p>" : ""}
  ${gs.map((g, i) => `<div class="entry between"><div class="row">${chip(g.stage)}${Object.keys(g.parents).length ? '<span class="muted">' + esc(Object.keys(g.parents).join("、")) + " → </span>" : ""}<button class="link" onclick="seeTopic(${i})">${esc(g.name)}</button></div><small>掌握 ${pct(g.p)}</small></div>`).join("")}</div>`;
}
async function seeTopic(i) {
  const name = report.nodes[i].name;
  await go(2);
  $("#search").value = name;
  filterItems();
}
async function addChain() {
  const r = await api(query("suggest"));
  modal(`<h2>添加知识点或路径</h2><label>从基础到目标，用 → 或 &gt; 分隔<input id="path" placeholder="先修知识点 > 新知识点"></label><label>末端知识点的检索关键词<input id="keys" placeholder="用空格分隔"></label><small>仅保存到${esc(sub)}。已存在的节点可作为起点。</small>
  ${r.length ? "<p>从已录题干归纳的候选，确认先修方向后再保存。</p>" + r.map((v, i) => `<button class="suggest">${esc(v.path)} · ${v.count} 次</button>`).join("") : ""}
  <button class="primary spaced" onclick="lock(saveChain)">保存路径</button>`);
  document
    .querySelectorAll(".suggest")
    .forEach((b, i) => (b.onclick = () => ($("#path").value = r[i].path)));
}
async function saveChain() {
  await api("chain", {
    sub,
    path: $("#path")
      .value.split(/[→>]/)
      .map((s) => s.trim()),
    keys: $("#keys").value,
  });
  closeBox();
  await go(3);
}
function stats() {
  const gs = report.nodes,
    history = report.history;
  $("#body").innerHTML = `<div class="kpis">${[
    ["知识点", gs.length],
    ["近 7 天错误记录", gs.reduce((s, g) => s + g.errors, 0)],
    ["今日已评", planCount()],
  ]
    .map(([l, v]) => `<div class="panel"><small>${l}</small><b>${v}</b></div>`)
    .join("")}</div>
  <div class="grid two"><div class="panel"><h2>知识掌握估计</h2><small>含初始样题记录</small>${[
    ...gs,
  ]
    .sort((a, b) => a.p - b.p)
    .map(
      (g) =>
        `<div class="entry"><div class="between"><strong>${esc(g.name)}</strong><span>${pct(g.p)}</span></div>${bar(g.p)}</div>`,
    )
    .join("")}</div>
  <div class="panel"><h2>最近自评</h2>${history.length ? history.map((h) => `<div class="entry"><div class="between"><strong>${esc(h.topic)}</strong>${chip(ratings[h.grade], h.grade ? "ok" : "warn")}</div><p>${esc(h.text)}</p><small>${h.day} · 掌握 ${pct(h.before)} → ${pct(h.after)}</small></div>`).join("") : "<p>暂无自评记录</p>"}</div></div>`;
}
function planCount() {
  return report.history.filter((h) => h.day === report.today).length;
}
function settings() {
  const cfg = report.config;
  $("#body").innerHTML =
    `<div class="panel narrow"><h2>${esc(sub)} · 计划偏好</h2>
    <label>每日任务数（含当天已评）<input id="quota" type="number" min="1" max="12" value="${cfg.quota}"></label>
    <label>复习重点<select id="focus">${["先修补漏", "临期巩固"].map((v) => opt(v, cfg.focus)).join("")}</select></label>

    <div class="sep"></div>
    <div class="between"><h3>联网补全</h3>${chip(report.model ? "已配置模型接口" : "规则引擎")}</div>
    <label><input type="checkbox" id="online" ${cfg.online ? "checked" : ""}> 检索例题并调用已配置的模型</label>
    <small>Stack Exchange 接收主题词。模型服务接收题干、候选知识点和偏好。请勿输入个人信息。</small>
    <label>模型提示词<textarea id="prompt" rows="4" maxlength="400" placeholder="以计算题为主，写出关键步骤。">${esc(cfg.prompt)}</textarea></label>

    <button class="primary spaced" onclick="lock(saveConfig)">保存并重新安排</button></div>`;
}
async function saveConfig() {
  await api("config", {
    sub,
    quota: Number($("#quota").value),
    focus: $("#focus").value,
    online: $("#online").checked,
    prompt: $("#prompt").value,
  });
  offset = 0;
  await go(0);
  toast("已按新设置安排");
}
boot();
