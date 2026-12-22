'use strict';

/* =========================================================
   错因验证 · 自适应复习（原生 JS，无构建、无外部依赖）
   ========================================================= */

const DEV = new URLSearchParams(location.search).has('dev');

const App = {
  state: null,
  page: 'dashboard',
  questions: [],
  filters: { q: '', subject: '' },
  graph: null,
  capture: null,
  routeToken: 0,
  questionSerial: 0,
  timers: [],
};

const PAGES = {
  dashboard: { title: '首页', sub: '', render: renderDashboard },
  courses: { title: '课程练习', sub: '', render: Courses.render },
  capture: { title: '题目录入', sub: '', render: renderCapture },
  diagnostics: { title: '错因验证', sub: '', render: renderDiagnostics },
  rubrics: { title: '文本评分', sub: '', render: renderRubrics },
  questions: { title: '我的题库', sub: '', render: renderQuestions },
  study: { title: '学习分析', sub: '', render: Study.render },
  graph: { title: '知识图谱', sub: '', render: renderGraph },
  review: { title: '复习计划', sub: '', render: renderReview },
  report: { title: '学习报告', sub: '', render: renderReport },
  profile: { title: '用户档案', sub: '', render: renderProfile },
  bench: { title: '开发自查', sub: '', render: renderBench },
};

/* --------------------------------------------------------- utils */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function engineLabel(e) {
  return String(e || '').toLowerCase().includes('llm') ? '模型解析' : '规则解析';
}

function pct(x, digits = 0) {
  const v = Number(x || 0) * 100;
  return v.toFixed(digits) + '%';
}

function fmtDate(s) {
  if (!s) return '—';
  return String(s).slice(0, 10);
}

/* 轻量 LaTeX -> Unicode 渲染：离线环境不依赖 KaTeX，保证题干可读 */
const SUP_MAP = { '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹', '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾', 'n': 'ⁿ', 'i': 'ⁱ' };
const SUB_MAP = { '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄', '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉', '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎', 'n': 'ₙ', 'i': 'ᵢ', 'k': 'ₖ', 'x': 'ₓ' };
const LATEX_MAP = [['\\triangle', '△'], ['\\angle', '∠'], ['\\circ', '°'], ['\\parallel', '∥'], ['\\perp', '⊥'],
  ['\\alpha', 'α'], ['\\beta', 'β'], ['\\gamma', 'γ'], ['\\theta', 'θ'], ['\\lambda', 'λ'], ['\\mu', 'μ'],
  ['\\pi', 'π'], ['\\rho', 'ρ'], ['\\sigma', 'σ'], ['\\omega', 'ω'], ['\\varphi', 'φ'], ['\\Delta', 'Δ'],
  ['\\le', '≤'], ['\\leq', '≤'], ['\\ge', '≥'], ['\\geq', '≥'], ['\\ne', '≠'], ['\\neq', '≠'],
  ['\\times', '×'], ['\\cdot', '·'], ['\\pm', '±'], ['\\infty', '∞'], ['\\approx', '≈'], ['\\sum', '∑'],
  ['\\because', '∵'], ['\\therefore', '∴'], ['\\Rightarrow', '⇒'], ['\\rightarrow', '→'], ['\\degree', '°'],
  ['\\sin', 'sin'], ['\\cos', 'cos'], ['\\tan', 'tan'], ['\\log', 'log'], ['\\ln', 'ln'],
  ['\\left', ''], ['\\right', ''], ['\\,', ' '], ['\\;', ' '], ['\\!', ''], ['\\quad', ' ']];

function _readGroup(t, j) {
  while (j < t.length && t[j] === ' ') j++;
  if (t[j] !== '{') return [null, j];
  let depth = 0;
  for (let k = j; k < t.length; k++) {
    if (t[k] === '{') depth++;
    else if (t[k] === '}') { depth--; if (depth === 0) return [t.slice(j + 1, k), k + 1]; }
  }
  return [null, j];
}

function _renderCmd(t, cmd, wrap) {
  let out = '', i = 0;
  while (i < t.length) {
    if (t.startsWith(cmd, i)) {
      const [a, j] = _readGroup(t, i + cmd.length);
      if (a !== null) { out += wrap(a); i = j; continue; }
    }
    out += t[i++];
  }
  return out;
}

function prettyMath(src) {
  let t = String(src == null ? '' : src);
  t = t.replace(/\$\$?/g, '');
  t = _renderCmd(t, '\\frac', (a) => {
    // 再向后解析一个分母
    return '(' + a + ')/';
  });
  t = _renderCmd(t, '\\sqrt', (a) => '√(' + a + ')');
  t = t.replace(/\\vec\{([^{}]+)\}/g, '向量$1');
  t = t.replace(/\\mathrm\{([^{}]+)\}/g, '$1').replace(/\\text\{([^{}]+)\}/g, '$1');
  LATEX_MAP.forEach(([k, v]) => { t = t.split(k).join(v); });
  t = t.replace(/\^\{([^{}]+)\}/g, (m, g) => [...g].map((ch) => SUP_MAP[ch] || ch).join(''));
  t = t.replace(/\^([0-9n])/g, (m, g) => SUP_MAP[g] || g);
  t = t.replace(/_\{([^{}]+)\}/g, (m, g) => [...g].map((ch) => SUB_MAP[ch] || ch).join(''));
  t = t.replace(/_([0-9nkx])/g, (m, g) => SUB_MAP[g] || g);
  t = t.replace(/[{}]/g, '').replace(/\^/g, '').replace(/_/g, '');
  return t.replace(/\s{2,}/g, ' ').trim();
}

function todayStr() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function signIn() {
  if ($('#signIn')) return;
  const dialog = document.createElement('dialog');
  dialog.id='signIn';
  dialog.innerHTML=`<form class="form">
    <h2>课程备考</h2>
    <div class="field"><label for="loginCode">本机登录码</label>
      <input type="password" autocomplete="current-password" id="loginCode" required autofocus placeholder="输入本机账户的登录码">
    </div>
    <button type="submit" class="btn primary">登录</button>
    <span role="alert" class="tiny muted"></span>
  </form>`;
  document.body.append(dialog);
  dialog.oncancel=e=>e.preventDefault();
  dialog.querySelector('form').onsubmit=async e=>{
    e.preventDefault();
    try {
      await api('/api/login',{method:'POST',body:{code:$('#loginCode').value}});
      location.reload();
    } catch(error) {
      dialog.querySelector('[role=alert]').textContent=error.message;
    }
  };
  dialog.showModal();
}

document.addEventListener('click',e=>{
  const link=e.target.closest('[data-nav]');
  if (!link) return;
  closeModal();
  if (link.dataset.nav === 'graph') {
    e.preventDefault();
    App.graphFocus = {id: link.dataset.kp, type: link.dataset.type};
    if (location.hash === '#/graph') route();
    else location.hash = '#/graph';
    return;
  }
  if(link.dataset.nav==='reload') location.reload();
  if(link.dataset.nav==='next') route();
  if(link.dataset.nav==='capture') location.hash='#/capture';
});

async function api(path, opts = {}) {
  if (opts.method==='POST' && !opts.body) opts.body={};
  const init = { ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.body && typeof opts.body !== 'string') {
    init.body = JSON.stringify(opts.body);
    init.headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(path, init);
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch (e) { data = { raw: text }; }
  if (!res.ok) {
    if(res.status===401) signIn();
    throw new Error((data && data.error) || `请求失败 (${res.status})`);
  }
  return data;
}

function toast(msg, type = 'ok') {
  const wrap = $('#toastWrap');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const mark = type === 'err'
    ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 8v5M12 17h.01"/><circle cx="12" cy="12" r="9"/></svg>'
    : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4.5 4.5L19 7"/></svg>';
  el.innerHTML = `<span class="ti">${mark}</span><span>${esc(msg)}</span>`;
  wrap.appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateX(16px)'; }, 3600);
  setTimeout(() => el.remove(), 4000);
}

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

function loading(text = '数据加载中…') {
  return `<div class="loading"><div class="spinner"></div><span>${esc(text)}</span></div>`;
}

function empty(text) { return `<div class="empty">${text}</div>`; }

function masteryColor(m) {
  const v = Math.max(0, Math.min(1, Number(m || 0)));
  return v < .4 ? '#a54a4a' : v < (App.state?.preferences?.gate ?? .6) ? '#946426' : '#3f7a5c';
}

function difficultyBars(d) {
  const n = Math.max(1, Math.min(5, Math.round(Number(d || 0) * 5)));
  return `<span class="diff" title="难度 ${Number(d || 0).toFixed(2)}">${Array.from({ length: 5 }, (_, i) => `<i class="${i < n ? 'on' : ''}"></i>`).join('')}</span>`;
}

function meter(value, color) {
  const v = Math.max(0, Math.min(1, Number(value || 0)));
  const c = color || (v >= (App.state?.preferences?.gate ?? .6) ? '#3f7a5c' : v >= 0.4 ? '#946426' : '#a54a4a');
  return `<div class="meter"><i style="width:${(v * 100).toFixed(1)}%;background:${c}"></i></div>`;
}

/* --------------------------------------------------------- icons */
const I = {
  camera: '<svg viewBox="0 0 24 24"><path d="M4 7h3l2-2h6l2 2h3v12H4V7Zm8 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z"/></svg>',
  search: '<svg viewBox="0 0 24 24"><path d="M10 4a6 6 0 1 0 3.9 10.6l4.7 4.7 1.4-1.4-4.7-4.7A6 6 0 0 0 10 4Zm0 2a4 4 0 1 1 0 8 4 4 0 0 1 0-8Z"/></svg>',
  refresh: '<svg viewBox="0 0 24 24"><path d="M12 5V2L7 6.5 12 11V8a5 5 0 1 1-5 5H5a7 7 0 1 0 7-8Z"/></svg>',
  arrow: '<svg viewBox="0 0 24 24"><path d="M13 5l7 7-7 7v-5H4v-4h9V5Z"/></svg>',
  doc: '<svg viewBox="0 0 24 24"><path d="M6 2h9l5 5v15H6V2Zm8 1.5V8h4.5L14 3.5Z"/></svg>',
};

/* --------------------------------------------------------- modal */
function openModal(html, opts = {}) {
  const root = $('#modalRoot');
  root.innerHTML = `<div class="modal ${opts.sm ? 'sm' : ''}" role="dialog" aria-modal="true">${html}</div>`;
  root.classList.add('open');
  root.scrollTop=0;
  document.body.classList.toggle('focus-mode', Boolean(opts.focus));
  root.onclick = (e) => { if (e.target === root) closeModal(); };
  $$('.modal-close', root).forEach((b) => b.onclick = closeModal);
  document.addEventListener('keydown', escClose);
}

function closeModal() {
  App.questionSerial += 1;
  const root = $('#modalRoot');
  root.classList.remove('open');
  root.innerHTML = '';
  document.body.classList.remove('focus-mode');
  document.removeEventListener('keydown', escClose);
}

function escClose(e) { if (e.key === 'Escape') closeModal(); }

function modalHead(title, sub) {
  return `<div class="modal-head"><div><h3>${esc(title)}</h3>${sub ? `<p>${esc(sub)}</p>` : ''}</div>
    <button class="modal-close" aria-label="关闭">×</button></div>`;
}

/* --------------------------------------------------------- charts */
function barList(items) {
  if (!items || !items.length) return empty('暂无分布数据');
  const max = Math.max(1, ...items.map(i => Number(i.ratio ?? i.count ?? 0)));
  return `<div class="chart-bars">${items.map(item => {
    const value = Number(item.ratio ?? item.count ?? 0);
    return `<div class="chart-bar-row">
      <span>${esc(item.type || item.label || '')}</span>
      <span class="bar-track"><i style="width:${Math.max(0, Math.min(100, value / max * 100)).toFixed(1)}%"></i></span>
      <b>${item.ratio != null ? pct(item.ratio) : esc(value)}</b>
    </div>`;
  }).join('')}</div>`;
}

function curveSvg(curve, opts = {}) {
  const W = opts.width || 620, H = opts.height || 220;
  const pad = { l: 42, r: 14, t: 14, b: 28 };
  const iw = W - pad.l - pad.r, ih = H - pad.t - pad.b;
  const pts = curve.map((p) => {
    const x = pad.l + (Number(p.day) / 30) * iw;
    const y = pad.t + (1 - Number(p.retention)) * ih;
    return [x, y];
  });
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  const area = `${line} L${pad.l + iw},${pad.t + ih} L${pad.l},${pad.t + ih} Z`;
  const yTicks = [1, 0.9, 0.75, 0.5];
  const grids = yTicks.map((v) => {
    const y = pad.t + (1 - v) * ih;
    return `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y}" y2="${y}" stroke="var(--line)" stroke-dasharray="3 5"/>
      <text x="${pad.l - 8}" y="${y + 3}" text-anchor="end" fill="var(--muted)" font-size="9">${Math.round(v * 100)}%</text>`;
  }).join('');
  const xTicks = [0, 7, 14, 21, 30].map((d) => {
    const x = pad.l + (d / 30) * iw;
    return `<text x="${x}" y="${H - 8}" text-anchor="middle" fill="var(--muted)" font-size="9">${d}天</text>`;
  }).join('');
  const target=App.state?.preferences?.retention??.9;
  const targetY = pad.t + (1 - target) * ih;
  const last = pts[pts.length - 1] || [0, 0];
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block" role="img" aria-label="未来三十天记忆保留趋势">
    ${grids}${xTicks}
    <path d="${area}" fill="var(--primary-soft)"/>
    <path d="${line}" fill="none" stroke="var(--primary)" stroke-width="2" stroke-linecap="round"/>
    <line x1="${pad.l}" x2="${W - pad.r}" y1="${targetY}" y2="${targetY}" stroke="var(--green)" stroke-width="1" stroke-dasharray="5 5" opacity=".7"/>
    <text x="${W - pad.r - 2}" y="${targetY - 5}" text-anchor="end" fill="var(--green)" font-size="9">目标保留率 ${pct(target)}</text>
    <circle cx="${last[0]}" cy="${last[1]}" r="3.5" fill="var(--primary)"/>
  </svg>`;
}

/* --------------------------------------------------------- trace view */
function traceChainHtml(trace) {
  if (!trace || trace.error) return empty('暂无溯源结果');
  const labels = { start: '补漏起点', dominant: '主要薄弱点', mid: '中间环节', target: '本题考点', root: '薄弱环节' };
  return `
    <div class="chain">
      ${trace.chain.map((c) => `
        <div class="chain-node ${c.role}">
          <span class="cn-dot"></span>
          <div class="cn-body">
            <b>${esc(c.name)}</b>
            <small>${labels[c.role] || '相关知识'} · 掌握度 ${pct(c.mastery)}</small>
          </div>
          <span class="cn-val">${c.role === 'dominant' ? `排序权重 ${pct(trace.confidence)}` : c.role === 'start' ? `起点 ${pct(c.mastery)}` : ''}</span>
        </div>`).join('')}
    </div>
    ${trace.factors ? `<details class="trace-evidence"><summary>排序依据</summary>
        <p>掌握缺口 ${pct(trace.factors.deficit)} · 路径强度 ${pct(trace.factors.path_weight)} · 深度系数 ${pct(trace.factors.depth_factor)} · 近 30 天复习失误 ${trace.factors.recent_errors} 次</p>
        <p>候选权重只用于本条路径内排序，未经概率校准。</p>
        ${(trace.alternatives||[]).map(a=>`<div>${esc(a.name)} · ${pct(a.confidence)}</div>`).join('')}</details>` : ''}
    ${(trace.branches||[]).slice(1).map(b=>`<details class="trace-evidence"><summary>关联考点 · ${esc(b.target_name)}</summary>${traceChainHtml(b)}</details>`).join('')}
    <div class="step-notes">${trace.action ? `<div>${esc(trace.action)}</div>` : ''}</div>
  `;
}

function traceModal(trace, question) {
  openModal(`${modalHead(question ? `溯源结果 · ${question.id}` : '可解释溯源', `主要薄弱点：${trace.root_name} · 排序权重 ${pct(trace.confidence)}${trace.start_kp && trace.start_kp !== trace.root_cause ? ` · 建议起点：${trace.start_name}` : ''}`)}
    <div class="modal-body">
      ${question ? `<div class="kv"><span>题干</span><b>${esc(prettyMath(question.stem))}</b></div><div class="divider"></div>` : ''}
      ${traceChainHtml(trace)}
    </div>`);
}

/* --------------------------------------------------------- router */
function setNav(page) {
  $$('.nav-item, .side-link[data-page]').forEach((a) => a.classList.toggle('active', a.dataset.page === (page === 'graph' ? 'study' : page)));
  const cfg = PAGES[page] || PAGES.dashboard;
  $('#pageTitle').textContent = cfg.title;
  const sub = $('#pageSub');
  if (sub) sub.textContent = cfg.sub || '';
  document.title = `${cfg.title} · 课程备考`;
}

async function route() {
  const token = ++App.routeToken;
  closeModal();
  const hash = location.hash.replace(/^#\//, '');
  const page = hash.startsWith('diagnostics/') ? 'diagnostics'
    : hash.startsWith('rubrics/') ? 'rubrics'
    : (PAGES[hash] ? hash : 'dashboard');
  App.page = page;
  closeMobileNav();
  setNav(page);
  const view = $('#view');
  view.innerHTML = loading();
  try {
    await PAGES[page].render(view);
  } catch (e) {
    if (App.routeToken !== token) return;
    console.error(e);
    view.innerHTML = empty(`页面加载失败：${esc(e.message)}<br><br><button class="btn ghost" data-nav="reload">重试</button>`);
  }
}

/* --------------------------------------------------------- state */
async function loadState() {
  App.state = await api('/api/state');
  renderLlmBadge(App.state.llm);
  const user=App.state.user.name;
  $('#profileName').textContent=user;
  $('#avatar').textContent=user.charAt(0).toUpperCase();
  $('#todayLabel').textContent = App.state.today || todayStr();
}

/* --------------------------------------------------------- theme / navigation */
function applyTheme(theme) {
  const next = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('cuoti-theme', next); } catch (e) {}
  const btn = $('#themeToggle');
  if (btn) {
    btn.innerHTML = next === 'dark'
      ? '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>'
      : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z"/></svg>';
    btn.title = next === 'dark' ? '切换到浅色' : '切换到深色';
    btn.setAttribute('aria-label', btn.title);
  }
}

function setSidebar(collapsed) {
  document.body.classList.toggle('sidebar-collapsed', collapsed);
  try { localStorage.setItem('cuoti-sidebar', collapsed ? '1' : '0'); } catch (e) {}
  const btn = $('#sidebarToggle');
  if (btn) btn.setAttribute('aria-expanded', String(!collapsed));
}

function closeMobileNav() {
  document.body.classList.remove('nav-open');
}

function renderLlmBadge(llm) {
  const badge = $('#llmBadge');
  if (!badge || !llm) return;
  const offline = llm.mode !== 'llm';
  badge.classList.toggle('offline', offline);
  badge.innerHTML = `<span class="dot"></span><span class="llm-text">${offline ? '规则引擎' : '模型接口'}</span>`;
  badge.title = offline ? '当前使用规则引擎' : '当前使用模型接口';
}

/* =========================================================
   1. 概览
   ========================================================= */
async function renderDashboard(view) {
  if (!App.state) await loadState();
  const s = App.state;
  const st = s.stats || {};
  const plan = s.plan || {};
  const due = s.due_preview || [];
  const weak = s.weak_points || [];
  const recent = s.recent_questions || [];
  const diagnostics = s.diagnostics || [];

  const retests = diagnostics.filter(d => ['waiting', 'delayed'].includes(d.phase));
  const remain = Number(plan.remaining || 0);
  const total = Number(plan.total || 0);
  const progress = total ? Number(plan.progress ?? (plan.done || 0) / total) : 0;
  const phaseLabel = (phase) => (typeof DX_PHASE !== 'undefined' && DX_PHASE[phase]) || phase || '待处理';

  const taskRows = due.map((q, i) => `
    <div class="task-item">
      <span class="task-index">${String(i + 1).padStart(2, '0')}</span>
      <div class="task-main">
        <b>${esc(q.paper_item?.title || prettyMath(q.stem || '').slice(0,106))}</b>
        <div class="task-meta">
          ${q.kp_name ? `<span class="chip">${esc(q.kp_name)}</span>` : ''}
          ${q.subject ? `<span>${esc(q.subject)}</span>` : ''}
          ${q.kind ? `<span class="pill">${esc(q.kind)}</span>` : ''}
        </div>
      </div>
      <div class="task-side">
        <small>${q.minutes ? q.minutes + ' 分钟' : ''}</small>
        <button class="btn primary sm" type="button" data-today="${i}">开始</button>
      </div>
    </div>`).join('');

  const diagRows = (items, emptyText) => items.length ? items.slice(0, 4).map(d => `
    <a class="diag-item" href="#/diagnostics/${esc(d.id)}">
      <div class="diag-main">
        <b>${esc(d.name || d.topic)}${d.qid ? ' · ' + esc(d.qid) : ''}</b>
        <small>${esc(d.subject || '')}${d.due ? ' · ' + esc(String(d.due).slice(0, 16)) : (d.updated ? ' · ' + esc(String(d.updated).slice(0, 16)) : '')}</small>
      </div>
      <span class="pill cyan phase">${esc(phaseLabel(d.phase))}</span>
    </a>`).join('') : `<p class="hint">${esc(emptyText)}</p>`;

  const weakRows = weak.length ? weak.slice(0, 5).map((w,i) => `
    <button type="button" class="side-row recent-row" data-weak="${i}">
      <div class="side-main">
        <b>${esc(w.name)}</b>
        ${meter(w.mastery)}
        <small>${w.question_count} 道题 · 稳定性 ${w.stability} 天</small>
      </div>
      <span class="side-meta mono">${pct(w.mastery)}</span>
    </button>`).join('') : empty('暂无薄弱知识点');

  const recentRows = recent.length ? recent.slice(0, 5).map(q => `
    <button class="side-row recent-row" type="button" data-open-question="${esc(q.id)}">
      <span class="side-main">
        <b>${esc(prettyMath(q.stem || ''))}</b>
        <small>${esc(q.subject || '')} · ${esc(q.kp_name || q.kp_primary || '')}</small>
      </span>
      <span class="side-meta">${fmtDate(q.created_at)}</span>
    </button>`).join('') : empty('还没有录入题目');

  view.innerHTML = `
    <div class="dash-head">
      <div>
        <span class="eyebrow">${esc(s.today || todayStr())}</span>
        <h1>${total ? (remain ? `今天还有 ${remain} 项复习` : '今天的复习已完成') : '今天还没有复习安排'}</h1>
        <p>${total ? `${s.exams?.length ? esc(s.exams.map(g=>g.subject).join("、"))+" · 考前计划 · " : ""}剩余约 ${Math.max(0, plan.minutes - plan.done_minutes)} 分钟` : (s.exams?.length?'当前考试范围内暂无可安排的课程题目。':'可先录入课程题目。')}</p>
      </div>
      <div class="dash-head-actions">
        <a class="btn ghost" href="#/courses">课程练习</a>
        <a class="btn primary" href="#/review">${remain ? '开始复习' : '查看复习计划'}</a>
        <a class="btn ghost" href="#/capture">${I.camera} 录入题目</a>
      </div>
    </div>

    <div class="dash-grid">
      <div class="dash-main">
        ${Courses.home(s.courses || [])}
        <section class="panel today-plan">
          <div class="panel-head">
            <h3>今日复习</h3>
            <a class="panel-link" href="#/review">查看全部</a>
          </div>
          <div class="plan-title"><b>${plan.done || 0}/${total}</b><span class="muted">项完成</span></div>
          <div class="plan-progress"><i style="width:${Math.max(0, Math.min(100, progress * 100)).toFixed(1)}%"></i></div>
          ${taskRows ? `<div class="task-list">${taskRows}</div>` : empty(total ? '今天没有待完成的复习题' : '暂无今日复习任务')}
        </section>

        ${retests.length ? `<section class="panel">
          <div class="panel-head"><h3>已安排的复测</h3></div>
          <div class="diag-list">${diagRows(retests,'')}</div>
        </section>` : ''}
      </div>

      <aside class="dash-side">
        <section class="panel">
          <div class="panel-head">
            <h3>薄弱知识点</h3>
            <a class="panel-link" href="#/study">学习分析</a>
          </div>
          <div class="side-list">${weakRows}</div>
        </section>
        <section class="panel">
          <div class="panel-head">
            <h3>最近录入</h3>
            <a class="panel-link" href="#/questions">我的题库</a>
          </div>
          <div class="side-list">${recentRows}</div>
        </section>
      </aside>
    </div>

    <section class="panel trend-panel">
      <div class="panel-head">
        <h3>记忆保留趋势</h3>
        <a class="panel-link" href="#/report">学习报告</a>
      </div>
      <div class="trend-wrap">${curveSvg(s.retention_curve || [])}</div>
      <div class="trend-metrics">
        <span>连续学习 <b>${st.streak || 0}</b> 天</span>
        <span>近七天复习 <b>${st.week_reviews || 0}</b> 次</span>
        <span>平均掌握度 <b>${st.avg_mastery == null ? '暂无记录' : pct(st.avg_mastery)}</b></span>
        <span>${s.retention_curve_basis === 'reviewed' ? '按当前记忆状态预测' : '初始记忆模型'}</span>
      </div>
    </section>`;

  $$('[data-course]',view).forEach(b=>b.onclick=()=>Courses.navigate(b.dataset.course));
  Study.bindHome(view,s);
  $$('[data-weak]', view).forEach(b => b.onclick = () => {
    const w = weak[Number(b.dataset.weak)];
    Study.go(w.subject, 'matrix', w.id);
  });
  $$('[data-open-question]', view).forEach(el => el.onclick = () => openQuestion(el.dataset.openQuestion));
}

/* =========================================================
   2. 拍照录入
   ========================================================= */
async function renderCapture(view) {
  App.capture = { dataUrl: null, demo: null, capture: null, understanding: null, selected: new Set(), subject: '' };
  const st = App.state || await api('/api/state');
  App.state = st;
  const subjectOptions = [...new Set([...(st.courses || []).map(c=>c.subject), ...(st.subjects || []), '数学', '物理'])].filter(Boolean);
  view.innerHTML = `
    <div class="capture-grid">
      <section class="card capture-panel">
        <div>
          <h2>添加课程题目</h2>
          <p class="sub">上传图片、粘贴截图，或直接输入题干。</p>
        </div>
        <div class="dropzone" id="dropzone" role="button" tabindex="0" aria-label="上传题目图片">
          <div class="dz-icon">${I.camera}</div>
          <h4>拖拽、点击或粘贴图片</h4>
          <p>JPG / PNG，单张不超过 8 MB</p>
          <span class="paste-hint">也可以按 <kbd>Ctrl</kbd> / <kbd>⌘</kbd> + <kbd>V</kbd> 粘贴截图</span>
          <input type="file" id="fileInput" accept="image/*" hidden>
        </div>
        <div class="field">
          <label>题目所属科目</label>
          <div class="seg" id="preSubjectSeg">
            ${subjectOptions.map((s) => `<button type="button" data-v="${esc(s)}" class="${App.capture.subject === s ? 'on' : ''}">${esc(s)}</button>`).join('')}
            <button type="button" data-v="__custom" class="${App.capture.subject && !subjectOptions.includes(App.capture.subject) ? 'on' : ''}">其他</button>
          </div>
          <input type="text" id="preCustomSubject" value="${App.capture.subject && !subjectOptions.includes(App.capture.subject) ? esc(App.capture.subject) : ''}" placeholder="填写科目名称" style="margin-top:8px;${App.capture.subject && !subjectOptions.includes(App.capture.subject) ? '' : 'display:none'}">
        </div>
        <div class="field">
          <label>题干文本</label>
          <textarea id="manualText" placeholder="例如，写出二分查找的最坏时间复杂度并说明理由。"></textarea>
        </div>
        <div class="capture-actions">
          <button class="btn primary" id="recognizeBtn" disabled>开始识别</button>
          <button class="btn ghost" id="clearBtn" type="button">清空</button>
          <span class="hint" id="recognizeHint">先选择图片或粘贴题干</span>
        </div>
        <details class="advanced">
          <summary>更多方式与选项</summary>
          <div class="advanced-body">
            <div class="field">
              <label>从文件导入多道题 <span class="hint">TXT / MD / DOCX / PDF</span></label>
              <input type="file" id="importFile" accept=".txt,.md,.docx,.pdf,image/*">
              <div class="row wrap" style="margin-top:8px">
                <button class="btn ghost sm" id="importBtn" disabled type="button">解析文件</button>
                <span class="hint" id="importHint"></span>
              </div>
            </div>
            <label class="formula-toggle"><input type="checkbox" id="formulaOnly"> 单条公式图片转 LaTeX（需裁剪）</label>
          </div>
        </details>
        <div class="divider"></div>
        <div class="steps" id="stepList" aria-live="polite">
          ${['图像质检', '文本识别', '公式识别', '题干解析', '知识关联'].map((s, i) => `
            <div class="step" data-step="${i}"><span class="st-ico">${i + 1}</span>
            <div class="st-body"><b>${s}</b><small>等待中</small></div></div>`).join('')}
        </div>
      </section>

      <section class="card result-panel" id="resultCard">
        <div class="result-head">
          <h2>识别结果</h2>
          <span class="hint">可校对后再保存</span>
        </div>
        <div id="resultBody" aria-live="polite">${empty('上传图片、导入文件或粘贴题干后点击「开始识别」')}</div>
      </section>
    </div>`;

  const dz = $('#dropzone');
  const recognizeBtn = $('#recognizeBtn');
  const manual = $('#manualText');

  const updateHint = () => {
    const hasContent = App.capture.dataUrl || manual.value.trim();
    const ok = hasContent && App.capture.subject;
    recognizeBtn.disabled = !ok;
    $('#recognizeHint').textContent = !App.capture.subject
      ? '先选择题目所属科目'
      : (App.capture.dataUrl ? '已选择本地图片' : (manual.value.trim() ? '将直接使用手写题干' : '先选择一张图片或粘贴题干'));
  };

  const openPicker = () => $('#fileInput')?.click();
  const bindFileInput = () => {
    const fi = $('#fileInput');
    if (fi) fi.onchange = () => applyImageFile(fi.files && fi.files[0]);
  };
  const applyImageFile = async (f) => {
    if (!f) return;
    if (!String(f.type || '').startsWith('image/')) { toast('请选择图片文件', 'err'); return; }
    if (f.size > 8 * 1024 * 1024) { toast('图片超过 8MB，请压缩后重试', 'err'); return; }
    const dataUrl = await new Promise((res) => {
      const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(f);
    });
    App.capture.dataUrl = dataUrl;
    dz.classList.remove('drag');
    dz.innerHTML = `<img class="preview" src="${dataUrl}" alt="题目图片预览"><p>点击可重新选择图片</p><input type="file" id="fileInput" accept="image/*" hidden>`;
    bindFileInput();
    updateHint();
  };
  bindFileInput();
  dz.onclick = (e) => { if (e.target?.id === 'fileInput') return; openPicker(); };
  dz.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPicker(); } };
  dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('drag'); });
  dz.addEventListener('dragleave', () => dz.classList.remove('drag'));
  dz.addEventListener('drop', (e) => {
    e.preventDefault();
    dz.classList.remove('drag');
    applyImageFile(e.dataTransfer?.files?.[0]);
  });
  if (App.capturePasteHandler) document.removeEventListener('paste', App.capturePasteHandler);
  App.capturePasteHandler = (e) => {
    if (App.page !== 'capture') return;
    const item = [...(e.clipboardData?.items || [])].find(x => String(x.type || '').startsWith('image/'));
    if (!item) return;
    const file = item.getAsFile();
    if (file) { e.preventDefault(); applyImageFile(file); }
  };
  document.addEventListener('paste', App.capturePasteHandler);

  $$('#preSubjectSeg button').forEach((b) => b.onclick = () => {
    $$('#preSubjectSeg button').forEach((x) => x.classList.remove('on'));
    b.classList.add('on');
    const custom = b.dataset.v === '__custom';
    $('#preCustomSubject').style.display = custom ? 'block' : 'none';
    App.capture.subject = custom ? $('#preCustomSubject').value.trim() : b.dataset.v;
    if (custom) $('#preCustomSubject').focus();
    updateHint();
  });
  $('#preCustomSubject').oninput = () => {
    App.capture.subject = $('#preCustomSubject').value.trim();
    updateHint();
  };
  manual.oninput = updateHint;
  const importFile = $('#importFile');
  const importBtn = $('#importBtn');
  importFile.onchange = () => {
    const f = importFile.files && importFile.files[0];
    importBtn.disabled = !f;
    $('#importHint').textContent = f ? `${f.name} · ${Math.round(f.size / 1024)} KB` : '';
  };
  importBtn.onclick = async () => {
    const f = importFile.files && importFile.files[0];
    if (!f) return;
    if (!App.capture.subject) { toast('请先选择题目所属科目', 'err'); return; }
    if (f.size > 20 * 1024 * 1024) { toast('文件超过 20MB', 'err'); return; }
    importBtn.disabled = true;
    importBtn.textContent = '解析中…';
    try {
      const dataUrl = await new Promise((res, rej) => {
        const r = new FileReader();
        r.onload = () => res(r.result);
        r.onerror = rej;
        r.readAsDataURL(f);
      });
      const data = await api('/api/import', {
        method: 'POST',
        body: { filename: f.name, data: dataUrl, subject: App.capture.subject },
      });
      openImportBatch(data.items || [], f.name, App.capture.subject);
    } catch (e) {
      toast(e.message, 'err');
    } finally {
      importBtn.disabled = false;
      importBtn.textContent = '解析文件';
    }
  };
  $('#clearBtn').onclick = () => route();

  recognizeBtn.onclick = async () => {
    recognizeBtn.disabled = true;
    recognizeBtn.textContent = '识别中…';
    resetSteps();
    setStep(0, 'ok', '图片解码与清晰度评估');
    $('#resultBody').innerHTML = loading('正在识别与理解…');
    try {
      if (!App.capture.subject) {
        toast('请先选择题目所属科目', 'err');
        recognizeBtn.disabled = false;
        recognizeBtn.textContent = '开始识别';
        return;
      }
      const body = { text: manual.value.trim(), subject: App.capture.subject };
      if (App.capture.dataUrl) {
        body.image = App.capture.dataUrl;
        body.formula_only = $('#formulaOnly').checked;
      }
      const data = await api('/api/capture', { method: 'POST', body });
      App.capture.capture = data.capture;
      App.capture.understanding = data.understanding;
      await animateSteps(data);
      renderUnderstanding(data);
      toast('识别完成，请校对结构化结果');
    } catch (e) {
      toast(e.message, 'err');
      $('#resultBody').innerHTML = empty(`识别失败：${esc(e.message)}<br>可在左侧手动粘贴题干后重试`);
    } finally {
      recognizeBtn.disabled = false;
      recognizeBtn.textContent = '重新识别';
    }
  };
  updateHint();
}

function resetSteps() {
  $$('#stepList .step').forEach((s) => { s.className = 'step'; s.querySelector('small').textContent = '等待中'; });
}
function setStep(i, status, detail) {
  const el = $(`#stepList .step[data-step="${i}"]`);
  if (!el) return;
  el.className = `step ${status === 'ok' ? 'done' : status === 'warn' ? 'warn done' : ''}`;
  el.querySelector('small').textContent = detail || '';
}

async function animateSteps(data) {
  const capture = data.capture || {};
  const u = data.understanding;
  const q = capture.quality;
  setStep(0, q && q.level === 'low' ? 'warn' : 'ok',
    q ? `清晰度 ${q.score} · 亮度 ${q.brightness}${q.level === 'low' ? ' · 建议重拍' : ''}` : '已使用手动题干');
  setStep(1, capture.text ? 'ok' : 'warn', capture.text ? `${capture.engine==='manual'?'手动录入':capture.confidence==null ? '请核对公式' : 'OCR '+pct(capture.confidence)}` : '未识别到文字');
  setStep(2, (capture.formulas || []).length ? 'ok' : 'warn', `还原 ${(capture.formulas || []).length} 处公式`);
  if (u) {
    const kp = (u.knowledge_points || [])[0];
    setStep(3, 'ok', `${engineLabel(u.engine)} · 主知识点 ${kp ? kp.name : '未命中'}`);
    setStep(4, 'ok', u.auto_supplemented
      ? `建议添加 ${(u.auto_created_points || []).filter(k => k.id.startsWith('draft_')).length} 个知识点`
      : `匹配到 ${(u.knowledge_points || []).length} 个相关知识点`);
  } else {
    setStep(3, 'warn', capture.steps?.at(-1)?.detail || '请检查图片');
    setStep(4, 'warn', '可在左侧补充题干');
  }
}

function renderUnderstanding(data) {
  const u = data.understanding;
  const cap = data.capture || {};
  if (!u) {
    $('#resultBody').innerHTML = empty('未得到结构化结果：请补充题干后重试');
    return;
  }
  App.capture.selected = new Set((u.knowledge_points || []).slice(0, 1).map((k) => k.id));
  const kps = [...(u.knowledge_points || [])];
  // 保留模型推荐的顺序，其余待选知识点也应可见。
  for (const point of u.auto_created_points || []) {
    if (!kps.some(k => k.id === point.id)) kps.push(point);
  }
  const steps = u.solution_steps || [];
  const subjectOptions = [...new Set([...(App.state?.subjects || []), '数学', '物理', u.subject])].filter(Boolean);
  const body = $('#resultBody');
  const warningLine = (cap.warnings||[]).map(msg=>`<div class="action-box">${esc(msg)}</div>`).join('');
  const autoNames = kps.filter(k => k.id.startsWith('draft_')).map(k => k.name).join('、');
  const autoLine = u.auto_supplemented && autoNames
    ? `<div class="action-box">建议添加「${esc(autoNames)}」。保存时只添加选中的知识点，也可以自定义名称。</div>`
    : '';
  body.innerHTML = `
    <div class="row wrap" style="margin-bottom:10px">
      <span class="pill cyan">${engineLabel(u.engine)}</span>
      <span class="pill ${u.confidence > 0.75 ? 'green' : 'amber'}">${esc(u.answer_status || '请核对答案')}</span>
      ${cap.image_size ? `<span class="pill">${esc(cap.image_size)}</span>` : ''}
      ${(cap.warnings || []).map((w) => `<span class="pill amber">${esc(w)}</span>`).join('')}
    </div>
    ${warningLine}
    ${autoLine}
    <div class="form">
      <div class="field"><label>学科</label>
        <div class="seg" id="subjectSeg">
          ${subjectOptions.map((s) => `<button data-v="${esc(s)}" class="${u.subject === s ? 'on' : ''}">${esc(s)}</button>`).join('')}
          <button data-v="__custom" class="${subjectOptions.includes(u.subject) ? '' : 'on'}">其他</button>
        </div>
        <input type="text" id="customSubject" value="${subjectOptions.includes(u.subject) ? '' : esc(u.subject || '')}" style="margin-top:8px;${subjectOptions.includes(u.subject) ? 'display:none' : ''}">
      </div>
      <div class="field"><label>题干 <span class="tiny muted">支持 $LaTeX$</span></label>
        <textarea id="fStem">${esc(u.stem || cap.text || '')}</textarea>
      </div>
      <div class="field"><label>识别到的公式 <span class="tiny muted">共 ${(u.formulas || []).length} 处</span></label>
        <div>${(u.formulas || []).map((f) => `<span class="chip mono">${esc(prettyMath(f))}</span>`).join('') || '<span class="tiny muted">无</span>'}</div>
      </div>
      <div class="row" style="gap:12px">
        <div class="field" style="width:120px"><label>难度 <b class="mono" id="diffVal">${Number(u.difficulty || 0).toFixed(2)}</b></label>
          <input type="range" id="fDiff" min="0.2" max="0.95" step="0.01" value="${Number(u.difficulty || 0.5)}">
        </div>
      </div>
      <div class="field"><label>关联知识点</label>
        <div class="kp-picker" id="kpPicker">
          ${kps.map((k) => `<button class="kp-opt ${App.capture.selected.has(k.id) ? 'on' : ''}" data-id="${esc(k.id)}">
            ${esc(k.name)}${k.id.startsWith("draft_") ? ' <span class="conf">待添加</span>' : ''}</button>`).join('')}
        </div>
        ${kps.length ? '' : '<div class="hint" style="color:var(--amber)">暂无匹配知识点；保存时系统自动补充</div>'}
        <input type="text" id="customKp" placeholder="可选，填写自定义知识点可替换上面的选择" style="margin-top:8px">
      </div>
      <div class="field"><label>参考答案</label><input type="text" id="fAnswer" value="${esc(u.answer || '')}" placeholder="缺答案的题目暂不排入复习"></div>
      ${steps.length ? `<div class="field"><label>解题步骤</label>
        <div class="tiny" style="line-height:1.9;color:var(--txt-2)">${steps.map((s, i) => `${i + 1}. ${esc(s)}`).join('<br>')}</div></div>` : ''}
      <div class="row" style="margin-top:4px">
        <button class="btn primary" id="saveQBtn">保存到题库</button>

      </div>
    </div>`;

  $$('#subjectSeg button').forEach((b) => b.onclick = () => {
    $$('#subjectSeg button').forEach((x) => x.classList.remove('on'));
    b.classList.add('on');
    $('#customSubject').style.display = b.dataset.v === '__custom' ? 'block' : 'none';
  });
  const diff = $('#fDiff');
  diff.oninput = () => $('#diffVal').textContent = Number(diff.value).toFixed(2);
  $$('#kpPicker .kp-opt').forEach((b) => b.onclick = () => {
    const id = b.dataset.id;
    if (App.capture.selected.has(id)) App.capture.selected.delete(id);
    else App.capture.selected.add(id);
    b.classList.toggle('on', App.capture.selected.has(id));
  });
  $('#saveQBtn').onclick = () => saveQuestion(u);
}

async function saveQuestion(u) {
  const btn = $('#saveQBtn');
  let kpIds = Array.from(App.capture.selected);
  const customKp = $('#customKp').value.trim();
  let subject = $('#subjectSeg button.on')?.dataset.v || u.subject;
  if (subject === '__custom') {
    subject = $('#customSubject').value.trim();
    if (!subject) { toast('请填写新科目名称', 'err'); return; }
  }
  // 识别后切换了科目时，不把旧科目的知识点带过去；由后端按新科目自动补充。
  if (subject !== u.subject || customKp) kpIds = [];
  if (u.auto_supplemented && subject === u.subject && !customKp && !kpIds.length) {
    toast('请选一个候选知识点或填写自定义名称', 'err');
    return;
  }
  const stem = $('#fStem').value.trim();
  if (!stem) { toast('题干不能为空', 'err'); return; }
  btn.disabled = true; btn.textContent = '保存中…';
  try {
    const payload = {
      subject,
      stem,
      formulas: u.formulas || [],
      question_type: '普通题',
      answer: $('#fAnswer').value.trim(),
      difficulty: Number($('#fDiff').value),
      kp_ids: kpIds,
      custom_kp: customKp,
      solution_steps: u.solution_steps || [],
      image_path: App.capture.capture?.image_url || '',
      ocr_engine: App.capture.capture?.engine || 'manual',
      ocr_confidence: App.capture.capture?.confidence ?? null,
      engine: u.engine,
    };
    const res = await api('/api/questions', { method: 'POST', body: payload });
    toast(res.duplicate ? '题库中已有该题，未重复保存' : '已保存');
    App.state = null;
    App.graph = null;
    App.questions = [];
    showSaved(res);
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    btn.disabled = false;
    btn.textContent = '保存到题库';
  }
}

function graphLink(q, label) {
  return `<a class="btn ghost sm" href="#/graph" data-nav="graph"
    data-kp="${esc(q.kp_primary)}"
    data-type="${esc(q.error_type || q.question_type)}">${esc(label)}</a>`;
}

function showSaved(res) {
  const q = res.question;
  App.reviewSubject = q.subject;
  const updates = res.mastery_updates || {};
  const upRows = Object.entries(updates).map(([kp, v]) =>
    `<span class="pill ${v.after < v.before ? 'red' : 'green'}">${esc(v.name || kp)} ${pct(v.before)} → ${pct(v.after)}</span>`).join('');
  openModal(`${modalHead((res.duplicate?'已收录 · ':'已保存 · ') + q.id, q.answer_status)}
    <div class="modal-body">
      <div class="row wrap" style="margin-bottom:8px">${upRows || '<span class="pill">掌握度无变化</span>'}</div>
      <div class="divider"></div>
      <p>已归入「${esc(q.kp_names.join('、'))}」。</p>
      <div class="row wrap" style="margin-top:16px">
        <button class="btn primary" type="button" id="learnSaved">课程练习</button>
        <a class="btn ghost" href="#/review" data-nav="close">复习计划</a>
        <a class="btn ghost" href="#/questions" data-nav="close">查看题库</a>
        <button class="btn ghost" data-nav="capture">再录一题</button>
        <a class="btn ghost" data-nav="close" href="#/study">学习分析</a>
      </div>
    </div>`);
  $('#learnSaved').onclick=()=>{ closeModal(); Courses.navigate(q.subject); };
}

/* =========================================================
   3. 题库
   ========================================================= */
async function renderQuestions(view) {
  const routeToken = App.routeToken;
  if (!App.questions.length) {
    const data = await api('/api/questions?limit=300');
    if (App.routeToken !== routeToken) return;
    App.questions = data.items || [];
  }
  if (!App.state) {
    await loadState();
    if (App.routeToken !== routeToken) return;
  }
  if (!App.graph) {
    App.graph = await api('/api/kg');
    if (App.routeToken !== routeToken) return;
  }
  let reviewByQ = {};
  try {
    const today = await api('/api/review/today');
    if (App.routeToken !== routeToken) return;
    (today.plan?.tasks || []).forEach(t => { if (t.question_id) reviewByQ[t.question_id] = t; });
  } catch (e) { if (App.routeToken !== routeToken) return; }
  App.filters.kp = App.filters.kp || '';
  App.filters.sort = App.filters.sort || 'new';
  const qsubjects = App.state.subjects || [];
  const kpNodes = new Map((App.graph?.nodes || []).map(n => [n.id, n]));
  const kpNames = [...new Map(App.questions.map(q => [q.kp_primary, q.kp_name || q.kp_primary])).entries()]
    .filter(([id]) => id).sort((a, b) => String(a[1]).localeCompare(String(b[1]), 'zh'));
  const masteryFor = (q) => {
    const node = kpNodes.get(q.kp_primary);
    return node?.assessed ? Number(node.mastery) : null;
  };

  view.innerHTML = `
    <div class="page-tools">
      <div class="search">${I.search}<input id="qSearch" placeholder="搜索题号、题干或知识点…" value="${esc(App.filters.q)}"></div>
      <select id="qSubject" class="select" aria-label="学科">${['', ...qsubjects].map(s => `<option value="${esc(s)}" ${App.filters.subject === s ? 'selected' : ''}>${esc(s || '全部学科')}</option>`).join('')}</select>
      <select id="qKp" class="select" aria-label="知识点"><option value="">全部知识点</option>${kpNames.map(([id, name]) => `<option value="${esc(id)}" ${App.filters.kp === id ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select>
      <select id="qSort" class="select" aria-label="排序">
        <option value="new" ${App.filters.sort === 'new' ? 'selected' : ''}>最近录入</option>
        <option value="mastery" ${App.filters.sort === 'mastery' ? 'selected' : ''}>掌握度低到高</option>
        <option value="difficulty" ${App.filters.sort === 'difficulty' ? 'selected' : ''}>难度高到低</option>
        <option value="kp" ${App.filters.sort === 'kp' ? 'selected' : ''}>按知识点</option>
      </select>
      <a class="btn primary" href="#/capture">+ 录入题目</a>
    </div>
    <div class="row" style="margin-bottom:10px"><span class="hint" id="qCount"></span><span class="hint">点击题目查看答案与关联复习路径</span></div>
    <div class="q-list" id="qList"></div>`;

  let serial = 0, timer;
  const draw = async () => {
    const ticket = ++serial;
    const q = App.filters.q.trim(), subject = App.filters.subject, kp = App.filters.kp;
    const params = new URLSearchParams({q, subject, kp, limit: q ? 50 : 300});
    let list;
    try {
      list = (!q && !subject && !kp) ? App.questions : (await api('/api/questions?' + params)).items;
    } catch (err) { toast(err.message, 'err'); return; }
    if (ticket !== serial || App.page !== 'questions' || App.routeToken !== routeToken) return;
    const sortMode = App.filters.sort;
    list = [...list].sort((a, b) => {
      if (sortMode === 'difficulty') return Number(b.difficulty || 0) - Number(a.difficulty || 0);
      if (sortMode === 'mastery') return (masteryFor(a) ?? 2) - (masteryFor(b) ?? 2);
      if (sortMode === 'kp') return String(a.kp_name || a.kp_primary || '').localeCompare(String(b.kp_name || b.kp_primary || ''), 'zh');
      return String(b.created_at || '').localeCompare(String(a.created_at || ''));
    });
    $('#qCount').textContent = `${list.length} 道题`;
    const qList = $('#qList');
    if (!list.length) {
      qList.innerHTML = `<div class="q-empty">${empty('没有匹配的题目，换一个关键词或筛选条件试试。')}</div>`;
      return;
    }
    const rowHtml = (q) => {
      const mastery = masteryFor(q);
      const gate = App.state?.preferences?.gate ?? .6;
      const task = reviewByQ[q.id];
      const reviewPill = task
        ? `<span class="pill ${task.done ? 'green' : 'amber'}">${task.done ? '今日完成' : '今日复习'}</span>`
        : mastery == null ? '<span class="pill">暂无记录</span>'
        : `<span class="pill ${mastery < gate ? 'amber' : 'green'}">${mastery < gate ? '待巩固' : '达标'}</span>`;
      return `<article class="q-row" data-id="${esc(q.id)}" tabindex="0" role="button">
        <div class="q-row-main">
          <div><span class="q-row-id">${esc(q.id)}</span>${difficultyBars(q.difficulty)}</div>
          <div class="q-row-stem">${esc(prettyMath(q.stem))}</div>
          <div class="q-row-sub"><span class="q-date">${fmtDate(q.created_at)}</span>${(q.kp_tags || []).length > 1 ? `<span class="hint">+${q.kp_tags.length - 1} 个关联点</span>` : ''}</div>
        </div>
        <div class="q-row-cell">
          <b>${esc(q.subject)}</b>
          ${mastery == null ? '' : `<span class="hint">掌握 ${pct(mastery)}</span>${meter(mastery)}`}
        </div>
        <div class="q-row-cell">
          <b>${esc(q.kp_name || q.kp_primary || '未关联')}</b>
          <span class="hint">${(q.kp_tags || []).length > 1 ? '多知识点' : '单一知识点'}</span>
        </div>
        <div class="q-row-state">
          ${reviewPill}
          ${q.answer_status ? `<span class="pill">${esc(q.answer_status)}</span>` : ''}
        </div>
      </article>`;
    };
    qList.innerHTML = `<div class="q-list-head"><span>题目</span><span>学科 / 掌握</span><span>知识点</span><span>状态</span></div>${list.map(rowHtml).join('')}`;
    $$('.q-row', qList).forEach(el => {
      el.onclick = () => openQuestion(el.dataset.id);
      el.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openQuestion(el.dataset.id); } };
    });
  };
  $('#qSearch').oninput = (e) => { App.filters.q = e.target.value; clearTimeout(timer); timer = setTimeout(draw, 180); };
  $('#qSubject').onchange = (e) => { App.filters.subject = e.target.value; App.filters.kp = ''; $('#qKp').value = ''; draw(); };
  $('#qKp').onchange = (e) => { App.filters.kp = e.target.value; draw(); };
  $('#qSort').onchange = (e) => { App.filters.sort = e.target.value; draw(); };
  draw();
}

function simulationHtml(question) {
  const topics = question.simulation_options || [];
  if (!topics.length) return '';
  return `<details class="simulation" id="simulation">
    <summary>掌握度试算</summary>
    <p>调整一项掌握度，比较主考点的复习路径。不会修改学习记录或今日计划。</p>
    <div class="sim-controls">
      <select id="simTopic" aria-label="试算知识点">
        ${topics.map(k => `<option value="${esc(k.id)}">${esc(k.name)}</option>`).join('')}
      </select>
      <input aria-label="假设掌握度" type="range" id="simLevel" min="0" max="100" step="1">
      <output id="simValue" for="simLevel"></output>
      <button id="simReset" class="btn ghost sm">恢复当前值</button>
    </div>
    <div id="simResult" aria-live="polite"></div>
  </details>`;
}

function bindSimulation(question) {
  const panel = $('#simulation');
  if (!panel) return;
  const topic = $('#simTopic'), level = $('#simLevel'), value = $('#simValue'), result = $('#simResult');
  let serial = 0, timer;
  function show(current, simulated, base) {
    const row = (label, path) => `<div class="sim-path">
        <span>${label}</span><strong>${path.map(esc).join(' → ')}</strong>
      </div>`;
    result.innerHTML = row('当前 ' + pct(base), current) + row('试算 ' + value.textContent, simulated);
  }
  function reset() {
    serial++;
    clearTimeout(timer);
    result.removeAttribute('aria-busy');
    const selected = question.simulation_options[topic.selectedIndex];
    level.value = Math.round(selected.mastery * 100);
    value.textContent = level.value + '%';
    const path = question.trace.chain.map(c => c.name);
    show(path, path, selected.mastery);
  }
  topic.onchange = reset;
  $('#simReset').onclick = reset;
  level.oninput = () => {
    clearTimeout(timer);
    const ticket = ++serial;
    value.textContent = level.value + '%';
    result.setAttribute('aria-busy', 'true');
    timer = setTimeout(async () => {
      if (!panel.isConnected) return;
      try {
        const out = await api(`/api/questions/${encodeURIComponent(question.id)}/simulate`, {
          method: 'POST', body: {kp_id: topic.value, mastery: Number(level.value) / 100},
        });
        if (ticket === serial) show(out.current.path, out.simulated.path, out.topic.mastery);
      } catch (e) {
        if (ticket === serial) result.textContent = e.message;
      } finally {
        if (ticket === serial) result.removeAttribute('aria-busy');
      }
    }, 110);
  };
  reset();
}

async function openQuestion(id) {
  const serial = ++App.questionSerial;
  openModal(`${modalHead('加载中…', id)}<div class="modal-body">${loading()}</div>`);
  try {
    const q = await api('/api/questions/' + encodeURIComponent(id));
    if (serial !== App.questionSerial) return;
    const t = q.trace || {};
    openModal(`${modalHead(`${q.id} · ${q.subject}`, `录入于 ${q.created_at} · ${q.ocr_engine || 'manual'}`)}
      <div class="modal-body">
        <div class="row wrap" style="margin-bottom:10px">
          <span class="pill">难度 ${Number(q.difficulty).toFixed(2)}</span>
          ${(q.kp_details || []).map((k) => `<span class="chip">${esc(k.name)}</span>`).join('')}
        </div>
        <div class="structured-input">
          <div class="q-detail">${Courses.prompt(q)}</div>
          ${q.formulas && q.formulas.length ? `<div style="margin-top:10px">${q.formulas.map((f) => `<span class="chip mono">${esc(prettyMath(f))}</span>`).join('')}</div>` : ''}
          ${q.paper_item ? `<details class="dx-reference"><summary>参考答案与解题要点</summary>${Courses.solution(q)}</details>`:''}
          <details class="dx-reference"><summary>${q.paper_item?'编辑参考答案':'查看或编辑参考答案'}</summary>
          <div class="field"><label for="editedAnswer">参考答案 · ${esc(q.answer_status)}</label>
            <textarea id="editedAnswer" maxlength="${q.paper_item ? 8000 : 1800}">${esc(q.answer||'')}</textarea>
            <button class="btn ghost sm" id="editAnswer">保存答案</button></div>
          </details>
          ${q.diagnostic ? `<details class="dx-reference"><summary>可选练习 · 对照题</summary><div class="dx-actions">${diagnosticLink(q)}</div></details>` : ''}
        </div>
        <details class="dx-reference"><summary>查看关联复习路径</summary>
        <h4 style="margin:6px 0 2px;font-size:13px">关联复习路径</h4>
        <p class="tiny muted" style="margin:0 0 6px">建议复习 ${esc(t.root_name || '—')} · 排序权重 ${pct(t.confidence || 0)}</p>
        ${traceChainHtml(t)}
        ${simulationHtml(q)}
        </details>
        <div class="divider"></div>
        <div class="grid-2 even" style="margin-top:0">
          <div>
            <h4 style="font-size:12.5px;margin:0 0 6px">本题复习记录</h4>
            ${(q.reviews || []).length ? q.reviews.map((r) => `<div class="kv"><span class="mono">${fmtDate(r.ts)}</span><b>${r.correct ? '自评通过' : '待复习'}</b><span class="right tiny">间隔 ${r.interval_days} 天</span></div>`).join('') : '<div class="tiny muted">暂无复习记录</div>'}
          </div>
          <div>
            <h4 style="font-size:12.5px;margin:0 0 6px">相似题目</h4>
            ${(q.similar || []).length ? q.similar.map((s) => `<div class="kv"><span>${esc(prettyMath(s.stem).slice(0, 34))}…</span></div>`).join('') : '<div class="tiny muted">暂无</div>'}
          </div>
        </div>
        <div class="row" style="margin-top:14px">
          <button class="btn ghost sm" id="retraceBtn">重新计算溯源</button>
          ${graphLink(q, '在图谱中查看')}
        </div>
      </div>`);
    bindSimulation(q);
    $('#editAnswer').onclick=async()=>{
      try {
        await api(`/api/questions/${encodeURIComponent(id)}/answer`,{method:'POST',body:{answer:$('#editedAnswer').value}});
        App.state=null;
        App.graph=null;
        App.questions=[];
        await route();
        await openQuestion(id);
        toast('答案已保存');
      } catch(e){toast(e.message,'err');}
    };
    $('#retraceBtn').onclick = async () => {
      const btn = $('#retraceBtn'); btn.disabled = true; btn.textContent = '计算中…';
      try {
        const r = await api(`/api/questions/${encodeURIComponent(id)}/trace`, { method: 'POST' });
        toast('溯源已更新');
        traceModal(r.trace, q);
      } catch (e) { toast(e.message, 'err'); btn.disabled = false; btn.textContent = '重新计算溯源'; }
    };
  } catch (e) {
    if (serial !== App.questionSerial) return;
    openModal(`${modalHead('加载失败', e.message)}<div class="modal-body">${empty('请稍后重试')}</div>`);
  }
}

/* =========================================================
   4. 溯源图谱
   ========================================================= */
async function renderGraph(view) {
  const routeToken = App.routeToken;
  if (!App.state) {
    await loadState();
    if (App.routeToken !== routeToken) return;
  }
  const data = App.graph || await api('/api/kg');
  if (App.routeToken !== routeToken) return;
  App.graph = data;
  const subjects = data.stats.subjects && data.stats.subjects.length ? data.stats.subjects : ['数学'];
  const focusSubject = data.nodes.find(n => n.id === App.graphFocus?.id)?.subject;
  const defaultSubject = [...subjects]
    .map(name => ({ name, count: data.nodes.filter(n => n.subject === name).length }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, 'zh'))[0]?.name;
  const subject = focusSubject || (subjects.includes(App.graphFilter) ? App.graphFilter : defaultSubject || subjects[0]);
  App.graphFilter = subject;
  const focus = App.graphFocus;
  App.graphFocus = null;
  App.graphHot = null;
  App.graphSel = null;
  view.innerHTML = `<div class="st-tools" style="margin-bottom:12px"><a class="btn ghost sm" href="#/study">返回学习分析</a></div><div class="graph-shell">
    <section class="card graph-card">
      <div class="graph-toolbar">
        <select id="gSubject" class="select" aria-label="学科">
          ${subjects.map((s) => `<option value="${esc(s)}" ${subject === s ? 'selected' : ''}>${esc(s)}</option>`).join('')}
        </select>
        <div class="search">${I.search}<input id="gSearch" placeholder="搜索知识点" aria-label="搜索知识点"></div>
        <button class="icon-btn" id="gZoomOut" type="button" aria-label="缩小" title="缩小">−</button>
        <button class="icon-btn" id="gZoomIn" type="button" aria-label="放大" title="放大">+</button>
        <button class="btn ghost sm" id="gFit" type="button">还原视图</button>
        <button class="btn ghost sm" id="enrichKg" type="button">归纳先修关系</button>
      </div>
      <div class="graph-canvas">
        <svg class="graph-svg" id="graphSvg" viewBox="0 0 1100 700" role="img" aria-label="知识图谱">
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--line-strong)"/>
            </marker>
          </defs>
          <g id="viewport"></g>
        </svg>
      </div>
      <div class="graph-legend">
        <span><i style="background:var(--muted)"></i>暂无记录</span>
        <span><i style="background:#a54a4a"></i>薄弱 &lt;40%</span>
        <span><i style="background:#946426"></i>待巩固 40% 至 ${pct(App.state?.preferences?.gate??.6)}</span>
        <span><i style="background:#3f7a5c"></i>达标 ≥${pct(App.state?.preferences?.gate??.6)}</span>
        <span>拖拽平移 · 滚轮缩放 · 名称常显 · 点击查看详情</span>
      </div>
    </section>
    <aside class="graph-side" id="graphSide"></aside>
  </div>`;

  App.graphQuery = '';

  const svg = $('#graphSvg');
  const side = $('#graphSide');
  const nodes = data.nodes.filter((n) => n.subject === subject).map((n) => ({ ...n }));
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const edges = data.edges.filter((e) => byId[e.source] && byId[e.target]).map((e) => ({ ...e }));
  const deg = {};
  edges.forEach((e) => { deg[e.source] = (deg[e.source] || 0) + 1; deg[e.target] = (deg[e.target] || 0) + 1; });

  const W = 1100, H = 700;
  // 初始布局：数学在左、物理在右，按章节分层
  const layoutSubjects = [...new Set(nodes.map((n) => n.subject))];
  nodes.forEach((n, i) => {
    const si = layoutSubjects.indexOf(n.subject);
    const col = layoutSubjects.length > 1 ? si / (layoutSubjects.length - 1) : 0.5;
    n.x = 120 + col * (W - 240) + (Math.random() - 0.5) * 260;
    n.y = 90 + ((i * 97) % (H - 180)) + (Math.random() - 0.5) * 60;
    n.r = 7 + Math.min(10, (deg[n.id] || 1) * 1.1) + (n.weak ? 2 : 0);
  });

  const sim = () => {
    for (let it = 0; it < 260; it++) {
      const k = 1 - it / 300;
      for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const a = nodes[i], b = nodes[j];
          let dx = b.x - a.x, dy = b.y - a.y;
          let d2 = dx * dx + dy * dy;
          if (d2 < 1) { d2 = 1; dx = Math.random() - 0.5; dy = Math.random() - 0.5; }
          const d = Math.sqrt(d2);
          const f = Math.min(6, 2600 / d2) * k;
          const ux = dx / d, uy = dy / d;
          a.x -= ux * f; a.y -= uy * f; b.x += ux * f; b.y += uy * f;
        }
      }
      edges.forEach((e) => {
        const a = byId[e.source], b = byId[e.target];
        if (!a || !b) return;
        const dx = b.x - a.x, dy = b.y - a.y;
        const d = Math.max(1, Math.hypot(dx, dy));
        const target = 88 + (1 - e.weight) * 60;
        const f = ((d - target) / d) * 0.035 * k;
        a.x += dx * f; a.y += dy * f; b.x -= dx * f; b.y -= dy * f;
      });
      nodes.forEach((n) => {
        n.x += (W / 2 - n.x) * 0.0016 * k;
        n.y += (H / 2 - n.y) * 0.0022 * k;
        n.x = Math.max(50, Math.min(W - 50, n.x));
        n.y = Math.max(40, Math.min(H - 40, n.y));
      });
    }
  };
  if(nodes.length<=100) sim();
  else {
    const cols=Math.ceil(Math.sqrt(nodes.length*W/H));
    const rows=Math.ceil(nodes.length/cols);
    nodes.forEach((n,i)=>{
      n.x=(i%cols+.5)*W/cols;
      n.y=(Math.floor(i/cols)+.5)*H/rows;
      n.r=Math.min(n.r,W/(3*cols));
    });
  }

  const viewport = $('#viewport');
  const xs = nodes.map((n) => n.x), ys = nodes.map((n) => n.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const pad = 70;
  const kFit = Math.min((W - pad * 2) / Math.max(1, maxX - minX), (H - pad * 2) / Math.max(1, maxY - minY), 1.22);
  let vt = {
    k: kFit,
    x: (W - (maxX + minX) * kFit) / 2,
    y: (H - (maxY + minY) * kFit) / 2,
  };
  const initialView = { ...vt };
  const forceLabel = nodes.length <= 8;
  let dragNode = null, panning = false, moved = 0, start = null;

  const render = () => {
    const query = String(App.graphQuery || '').trim().toLowerCase();
    const matches = query ? new Set(nodes.filter(n => String(n.name || '').toLowerCase().includes(query)).map(n => n.id)) : null;
    const edgeHtml = edges.map((e) => {
      const a = byId[e.source], b = byId[e.target];
      if (!a || !b) return '';
      const hot = App.graphHot && App.graphHot.has(e.source) && App.graphHot.has(e.target);
      return `<line class="edge ${e.cross ? 'cross' : ''} ${hot ? 'hot' : ''}" data-s="${e.source}" data-t="${e.target}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/>`;
    }).join('');
    const nodeHtml = nodes.map((n) => {
      const dim = (App.graphFilter && n.subject !== App.graphFilter) || (matches && !matches.has(n.id) && !(App.graphHot && App.graphHot.has(n.id)));
      const hot = App.graphHot && App.graphHot.has(n.id);
      const selected = n.id === App.graphSel;
      const matched = matches && matches.has(n.id);
      return `<g class="node ${dim ? 'dim' : ''} ${hot ? 'hot' : ''} ${selected ? 'selected' : ''} ${matched ? 'match' : ''} ${forceLabel ? 'label' : ''}" data-id="${n.id}" transform="translate(${n.x.toFixed(1)},${n.y.toFixed(1)})">
        <circle r="${n.r.toFixed(1)}" fill="${n.assessed ? masteryColor(n.mastery) : 'var(--muted)'}" opacity="${n.weak ? 0.95 : 0.8}"/>
        <title>${esc(n.name)} · ${n.assessed ? '掌握度 '+pct(n.mastery) : '暂无记录'} · ${esc(n.subject)}${esc(n.stage)}</title>
        <text class="node-label" y="${(n.r + 11).toFixed(1)}">${esc(n.name.length > 9 ? n.name.slice(0, 9) + '…' : n.name)}</text>
      </g>`;
    }).join('');
    // 平移和缩放只由外层 #viewport 承担，避免内层再应用一次同样的变换。
    viewport.innerHTML = `<g>${edgeHtml}${nodeHtml}</g>`;
  };

  const applyTransform = () => {
    viewport.setAttribute('transform', `translate(${vt.x},${vt.y}) scale(${vt.k})`);
  };
  const fitView = () => {
    vt = { ...initialView };
    applyTransform();
  };
  const zoomBy = (factor) => {
    const next = Math.max(0.45, Math.min(2.6, vt.k * factor));
    vt.x = W / 2 - (W / 2 - vt.x) * (next / vt.k);
    vt.y = H / 2 - (H / 2 - vt.y) * (next / vt.k);
    vt.k = next;
    applyTransform();
  };

  // 使用两层 g：外层 pan/zoom 直接改 viewport 属性
  const renderOuter = () => {
    render();
    applyTransform();
  };
  renderOuter();

  const pointerPos = (evt) => {
    const rect = svg.getBoundingClientRect();
    const x = (evt.clientX - rect.left) / rect.width * W;
    const y = (evt.clientY - rect.top) / rect.height * H;
    return { x: (x - vt.x) / vt.k, y: (y - vt.y) / vt.k, sx: x, sy: y };
  };

  svg.addEventListener('pointerdown', (evt) => {
    const nodeEl = evt.target.closest('.node');
    const p = pointerPos(evt);
    start = { ...p, vx: vt.x, vy: vt.y, lastX: p.sx, lastY: p.sy };
    moved = 0;
    if (nodeEl) {
      dragNode = byId[nodeEl.dataset.id];
      svg.setPointerCapture(evt.pointerId);
    } else {
      panning = true;
      svg.classList.add('dragging');
    }
  });
  svg.addEventListener('pointermove', (evt) => {
    if (!start) return;
    const p = pointerPos(evt);
    const dx = p.sx - start.lastX, dy = p.sy - start.lastY;
    start.lastX = p.sx;
    start.lastY = p.sy;
    moved += Math.abs(dx) + Math.abs(dy);
    if (dragNode) {
      dragNode.x += dx / vt.k;
      dragNode.y += dy / vt.k;
      renderOuter();
    } else if (panning) {
      vt.x += dx;
      vt.y += dy;
      applyTransform();
    }
  });
  svg.addEventListener('pointerup', (evt) => {
    if (dragNode && moved < 5) selectNode(dragNode.id);
    else if (panning && moved < 5) {
      const n = evt.target.closest('.node');
      if (n) selectNode(n.dataset.id);
    }
    dragNode = null; panning = false; start = null;
    svg.classList.remove('dragging');
  });
  svg.addEventListener('pointerleave', () => { dragNode = null; panning = false; start = null; svg.classList.remove('dragging'); });
  svg.addEventListener('wheel', (evt) => {
    evt.preventDefault();
    const rect = svg.getBoundingClientRect();
    const mx = (evt.clientX - rect.left) / rect.width * W;
    const my = (evt.clientY - rect.top) / rect.height * H;
    const factor = evt.deltaY < 0 ? 1.12 : 0.89;
    const k2 = Math.max(0.45, Math.min(2.6, vt.k * factor));
    vt.x = mx - (mx - vt.x) * (k2 / vt.k);
    vt.y = my - (my - vt.y) * (k2 / vt.k);
    vt.k = k2;
    applyTransform();
  }, { passive: false });

  async function selectNode(id, type) {
    App.graphSel = id;
    const n = byId[id];
    side.innerHTML = `<div class="card">${loading('分析薄弱点…')}</div>`;
    try {
      const params = new URLSearchParams({kp: id});
      if (type) params.set('type', type);
      const t = await api('/api/kg/trace?' + params);
      if (App.graphSel !== id || !side.isConnected) return;
      App.graphHot = new Set((t.chain || []).map((c) => c.kp));
      renderOuter();
      side.innerHTML = `
        <div class="card">
          <button class="btn ghost sm" type="button" id="graphBack" style="margin-bottom:10px">返回知识点列表</button>
          <div class="row" style="margin-bottom:6px">
            <span class="pill ${n.subject === '数学' ? 'cyan' : 'violet'}">${esc(n.subject)} · ${esc(n.stage)}</span>
            ${n.assessed ? `<span class="pill ${n.weak ? 'red' : 'green'}">掌握度 ${pct(n.mastery)}</span>` : '<span class="pill">暂无记录</span>'}
          </div>
          <h3 style="font-size:16px;margin-bottom:2px">${esc(n.name)}</h3>
          <p class="sub">${esc(n.chapter)} · 稳定性 ${n.stability} 天 · 相关题目 ${n.question_count}</p>
          <div class="gstat"><span>知识准备度估计</span><b>${pct(t.readiness.score)}</b></div>
          ${meter(t.readiness.score)}
          <div class="divider"></div>
          <h4 style="font-size:12px;margin:0 0 4px">直接前置</h4>
          ${t.readiness.prereqs.length ? t.readiness.prereqs.map((p) => `
            <div class="ready-row"><span class="dot" style="background:${p.pass ? 'var(--green)' : 'var(--red)'}"></span>
              <span style="flex:1">${esc(p.name)}</span><b class="mono" style="font-size:11px;color:${p.pass ? 'var(--green)' : 'var(--red)'}">${pct(p.mastery)}</b></div>`).join('') : '<div class="tiny muted">无先修依赖（起点知识点）</div>'}
          <div class="divider"></div>
          <h4 style="font-size:12px;margin:0 0 4px">推测路径</h4>
          <div class="chain">
            ${(t.chain || []).map((c) => `<div class="chain-node ${c.role}">
              <span class="cn-dot"></span>
              <div class="cn-body"><b>${esc(c.name)}</b><small>${c.role === 'root' ? '根因' : c.role === 'target' ? '本身' : '中间节点'} · ${pct(c.mastery)}</small></div>
            </div>`).join('')}
          </div>
          <div class="divider"></div>
          <h4 style="font-size:12px;margin:0 0 4px">建议复习</h4>
          <p class="hint">${t.readiness.prereqs.some(p => !p.pass) ? '先补齐未达标的前置知识点，再回到当前知识点。' : '当前前置知识已达标，可以安排一次巩固练习。'}</p>
          <a class="btn ghost sm" href="#/review" style="margin-top:4px">打开复习计划</a>
        </div>
        <div class="card">
          <h3 style="font-size:13px">相关题目 <span class="pill">${(t.questions || []).length}</span></h3>
          ${(t.questions || []).length ? t.questions.map((q) => `<div class="kv" data-q="${esc(q.id)}" style="cursor:pointer;border-bottom:1px dashed var(--line)"><span>${esc(prettyMath(q.stem).slice(0, 38))}…</span></div>`).join('') : '<div class="tiny muted">该知识点暂无题目</div>'}
        </div>`;
      bindSide();
    } catch (e) {
      if (App.graphSel === id && side.isConnected) {
        side.innerHTML = `<div class="card"><button class="btn ghost sm" type="button" id="graphBack" style="margin-bottom:10px">返回知识点列表</button>${empty(esc(e.message))}</div>`;
        bindSide();
      }
    }
  }

  function bindSide() {
    $$('[data-q]', side).forEach((el) => el.onclick = () => openQuestion(el.dataset.q));
    $$('[data-gnode]', side).forEach((el) => el.onclick = () => selectNode(el.dataset.gnode));
    const back = $('#graphBack', side);
    if (back) back.onclick = showOverview;
  }

  function showOverview() {
    App.graphSel = null;
    App.graphHot = null;
    renderOuter();
    const weak = [...nodes].filter((n) => n.weak).sort((a, b) => a.mastery - b.mastery)[0];
    const ordered = [...nodes].sort((a, b) =>
      String(a.chapter || '').localeCompare(String(b.chapter || ''), 'zh') ||
      String(a.name || '').localeCompare(String(b.name || ''), 'zh'));
    side.innerHTML = `
      <div class="card">
        <h3>图谱概览</h3>
        <div class="gstat"><span>知识点</span><b>${nodes.length}</b></div>
        <div class="gstat"><span>先修关联</span><b>${edges.length}</b></div>
        <div class="gstat"><span>学科</span><b>${esc(subject)}</b></div>
        <div class="divider"></div>
        <p class="tiny muted" style="line-height:1.8">点击图上节点或右侧列表项，查看前置知识、掌握度和相关题目。</p>
        ${edges.length === 0 ? '<p class="tiny muted" style="line-height:1.8">本学科目前没有先修边。图谱按独立知识点排布；可上传课程资料提取先修关系，或点击「归纳先修关系」生成候选后人工确认。</p>' : edges.length < nodes.length / 2 ? `<p class="tiny muted" style="line-height:1.8">本学科先修关系较少（${edges.length} 条），可继续补充课程资料或使用「归纳先修关系」。</p>` : ''}
        ${weak ? `<button class="btn primary sm" id="weakBtn" style="width:100%;margin-top:10px">定位最薄弱点 · ${esc(weak.name)}</button>` : ''}
      </div>
      <div class="card graph-index-card">
        <div class="graph-index-head"><h3>知识点列表</h3><span class="pill">${ordered.length}</span></div>
        ${ordered.map((n) => `<button class="graph-index-item" type="button" data-gnode="${esc(n.id)}">
          <span class="dot" style="background:${n.assessed ? masteryColor(n.mastery) : 'var(--muted)'}"></span>
          <span class="gi-text"><b>${esc(n.name)}</b><small>${esc(n.chapter || '未分章')} · 先修 ${n.prereq_count || 0} · 后续 ${n.descendant_count || 0} · ${n.assessed ? '掌握度 ' + pct(n.mastery) : '暂无记录'}</small></span>
        </button>`).join('')}
      </div>`;
    bindSide();
    if (weak) $('#weakBtn', side).onclick = () => selectNode(weak.id);
  }

  showOverview();

  $('#gSubject').onchange = (e) => {
    App.graphFilter = e.target.value;
    renderGraph(view);
  };
  $('#gSearch').oninput = (e) => {
    App.graphQuery = e.target.value;
    renderOuter();
  };
  $('#gSearch').onkeydown = (e) => {
    if (e.key !== 'Enter') return;
    const q = e.target.value.trim().toLowerCase();
    const first = nodes.find(n => String(n.name || '').toLowerCase().includes(q));
    if (first) selectNode(first.id);
  };
  $('#gZoomIn').onclick = () => zoomBy(1.18);
  $('#gZoomOut').onclick = () => zoomBy(0.85);
  $('#gFit').onclick = fitView;
  $('#enrichKg').onclick = async () => {
    const btn = $('#enrichKg');
    btn.disabled = true;
    btn.textContent = '补全中…';
    try {
      const r = await api('/api/kg/enrich', { method: 'POST', body: { subject } });
      const proposal=r.result;
      if(!proposal.nodes?.length) {toast(proposal.message || '没有新增候选');return;}
      const preview=proposal.nodes.map(n=>`${n.name}（${n.chapter}）\n${n.description}\n别名 ${n.aliases.join('、') || '无'}\n先修 ${n.prerequisites.join('、') || '无'}`).join('\n\n');
      if(!confirm('确认写入以下知识点和先修关系？\n\n'+preview))return;
      const result=await api('/api/kg/confirm',{method:'POST',body:{subject,proposal_id:proposal.proposal_id}});
      toast(`已核对 ${result.result.nodes.length} 个知识点，新增 ${result.result.edges} 条先修关系`);
      App.state=null;
      App.graph = null;
      await renderGraph(view);
    } catch (e) {
      toast(e.message, 'err');
    } finally {
      btn.disabled = false;
      btn.textContent = '归纳先修关系';
    }
  };
  if (focus && byId[focus.id]) await selectNode(focus.id, focus.type);
}

/* =========================================================
   5. 复习计划
   ========================================================= */
function kindPill(kind) {
  const cls = { '补漏': 'red', '巩固': 'amber', '重做': 'violet', '新练': 'cyan', '模型新题': 'cyan' }[kind] || '';
  return `<span class="pill ${cls}">${esc(kind)}</span>`;
}

let reviewSerial = 0;
async function renderReview(view) {
  const serial = ++reviewSerial;
  const routeToken = App.routeToken;
  const state = App.state || await api('/api/state');
  if (serial !== reviewSerial || App.routeToken !== routeToken) return;
  App.state = state;
  const subjects = state.subjects && state.subjects.length ? state.subjects : ['数学'];
  const subject = subjects.includes(App.reviewSubject) ? App.reviewSubject : (state.exams?.[0]?.subject || state.courses?.[0]?.subject || state.study_counts?.[0]?.subject || subjects[0]);
  App.reviewSubject = subject;
  const data = await api(`/api/review/today?subject=${encodeURIComponent(subject)}`);
  if (serial !== reviewSerial || App.routeToken !== routeToken) return;
  const plan = data.plan || { tasks: [], total: 0, done: 0, remaining: 0, minutes: 0, progress: 0 };
  const tasks = plan.tasks || [];
  const course = plan.course_items || [];
  const extra = course.filter(q => !q.today);
  const kpItems = plan.exam ? (data.items || []).filter(it =>
    tasks.some(t => t.kp_id === it.kp_id)) : (data.items || []);
  const diagQueue = data.diagnostics || [];
  const diagRows = diagQueue.length ? diagQueue.map(d => `
    <a class="diag-item" href="#/diagnostics/${esc(d.id)}">
      <div class="diag-main"><b>${esc(d.name || d.topic)}${d.qid ? ' · ' + esc(d.qid) : ''}</b>
        <small>${esc(d.subject || '')}${d.due ? ' · ' + esc(String(d.due).slice(0, 16)) : ''}</small></div>
      <span class="pill cyan phase">${esc((typeof DX_PHASE !== 'undefined' && DX_PHASE[d.phase]) || d.phase)}</span>
    </a>`).join('') : '';
  view.innerHTML = `
    <div class="review-head" style="margin-bottom:14px">
      <div><h3>复习安排</h3><p class="hint">${course.length ? esc(subject)+' · 课程题目 '+course.length+' 道' : '按记忆状态和先修关系排列'}${App.state?.llm?.enabled?' · 模型会按薄弱点补充新题':''}</p></div>
      <div class="seg" id="rSeg">
        ${subjects.map((s) => `<button type="button" data-v="${esc(s)}" class="${subject === s ? 'on' : ''}">${esc(s)}</button>`).join('')}
      </div>
    </div>
    ${Study.examHeader(plan)}
    <div class="review-summary">
      <div class="rs"><div class="n">${plan.total}<small>项</small></div><div class="l">今日计划</div></div>
      <div class="rs"><div class="n">${plan.done}<small>项</small></div><div class="l">已完成</div></div>
      <div class="rs"><div class="n">${plan.remaining}<small>项</small></div><div class="l">待完成</div></div>
      <div class="rs"><div class="n">${plan.minutes}<small>分钟</small></div><div class="l">预计用时</div></div>
    </div>
    ${diagRows ? `<section class="panel section-gap">
      <div class="panel-head"><h3>进行中的可选练习</h3><a class="panel-link" href="#/diagnostics">全部</a></div>
      <div class="diag-list">${diagRows}</div>
    </section>` : ''}

    <div class="card section-gap">
      <div class="review-head" style="margin-bottom:8px">
        <h3>今日题目 · ${esc(subject)}</h3>
        <span class="pill cyan">${plan.done}/${plan.total}</span>
        <span class="spacer"></span>
        ${plan.remaining ? '<button class="btn primary sm" id="continueReview" type="button">继续复习</button>' : ''}
        <button class="btn ghost sm" id="replanBtn" type="button">重新规划</button>
      </div>

      <div class="plan-progress"><i style="width:${Math.max(0, Math.min(100, Number(plan.progress || 0) * 100)).toFixed(1)}%"></i></div>
      <div class="plan-list" id="planList">
        ${tasks.length ? tasks.map((t, i) => {
          const raw = t.paper_item?.title || prettyMath(t.stem);
          const short = raw.length > 74 ? raw.slice(0, 74) + '…' : raw;
          return `<div class="plan-task ${t.done ? 'done' : ''}" data-q="${esc(t.question_id)}" data-kp="${esc(t.kp_id)}">
            <span class="pt-num">${String(i + 1).padStart(2, '0')}</span>
            <div class="pt-main">
              <div class="pt-stem">${esc(short)}</div>
              <div class="pt-meta">
                <span class="chip">${esc(t.kp_name)}</span>
                <span class="chip">${t.paper_item ? esc(t.question_id) : esc(t.stage || "")}</span>
                ${kindPill(t.kind)}
              </div>
              ${t.reason ? `<div class="pt-reason">${esc(t.reason)}</div>` : ''}
            </div>
            <div class="pt-side">
              <span class="tiny muted">约 ${t.minutes} 分钟</span>
              <button class="btn sm ${t.done ? 'ghost' : 'primary'}" data-start>${t.done ? '再看一遍' : '开始'}</button>
            </div>
          </div>`;
        }).join('') : empty(plan.exam?'当前范围内没有待练习的课程题目，请检查章节和参考答案。':'暂无今日任务')}
      </div>
    </div>

    ${extra.length ? `<section class="panel section-gap" id="otherQuestions">
      <div class="panel-head"><h3>其余课程题目 · ${extra.length} 道</h3>
        <button type="button" class="btn ghost sm" id="allCourseQuestions">查看全部 ${course.length} 道</button>
      </div>
      ${extra.map((q,i) => {
        const label = !q.ready ? '待补答案' : !q.in_scope ? '考试范围外' :
          q.grade == null ? '未练' : q.grade >= 3 ? '已达标' : '需巩固';
        return `<div class="co-row">
          <button type="button" class="co-name" data-other-info="${i}">
            <span class="co-meta">${esc(q.qid)} · ${esc(q.chapter)}${q.number?' · 第 '+q.number+' 题 · '+q.score+' 分':''}</span>
            <b>${esc(q.title)}</b>
          </button>
          <span class="pill">${label}</span>
          <button class="btn ghost sm" data-other-start="${i}" type="button">${q.ready?'练习':'补答案'}</button>
        </div>`;
      }).join('')}
    </section>` : ''}
    <p class="st-more"><a class="panel-link" href="#/diagnostics">可选练习 · 对照题与复测</a></p>
    <details class="card section-gap review-more">
      <summary>按知识点查看优先级（${kpItems.length} 个）</summary>
      <p class="sub" style="margin-top:8px">系统按遗忘程度、掌握情况与学习先后排序；具体练习以上面的题目清单为准。</p>
      <div class="queue-list">
        ${kpItems.map((it, i) => `
          <div class="review-item" data-kp="${esc(it.kp_id)}">
            <span class="ri-num">${String(i + 1).padStart(2, '0')}</span>
            <div class="ri-name">
              <b>${esc(it.name)} <span class="pill ${it.mastery < 0.4 ? 'red' : it.mastery < (App.state?.preferences?.gate ?? .6) ? 'amber' : 'green'}">掌握 ${pct(it.mastery)}</span></b>
              <p>${esc(it.subject)} · ${esc(it.chapter)} · ${it.question_count} 道关联题</p>
              <div class="ri-reasons">${(it.reasons || []).map((r) => `<span>${esc(r.text)}</span>`).join('')}</div>
            </div>
            <div class="ri-bars">
              <div class="bar-line"><span>记忆</span>${meter(it.retrievability, '#355f8d')}<b>${pct(it.retrievability)}</b></div>
              <div class="bar-line"><span>掌握</span>${meter(it.mastery, '#65558f')}<b>${pct(it.mastery)}</b></div>
            </div>
          </div>`).join('')}
      </div>
    </details>

`;

  Study.bindReview(view,subject);
  if (extra.length) {
    $('#allCourseQuestions',view).onclick = () => {
      App.filters.subject = subject;
      App.filters.kp = '';
      App.filters.q = '';
      location.hash = '#/questions';
    };
    $$('[data-other-info]',view).forEach(b => b.onclick = () => openQuestion(extra[b.dataset.otherInfo].qid));
    $$('[data-other-start]',view).forEach(b => b.onclick = async () => {
      const q = extra[b.dataset.otherStart];
      if (!q.ready) return openQuestion(q.qid);
      try {
        const params = new URLSearchParams({subject, qid:q.qid, kp:q.kp});
        openTask(await api('/api/study/task?' + params));
      } catch(e) { toast(e.message,'err'); }
    });
  }
  $$('#planList .plan-task').forEach((el) => {
    const task = tasks.find((t) => t.question_id === el.dataset.q);
    if (task) el.onclick = () => openTask(task);
  });

  $$('#rSeg button').forEach((b) => b.onclick = () => {
    App.reviewSubject = b.dataset.v;
    renderReview(view).catch(e => toast(e.message, 'err'));
  });
  $('#continueReview')?.addEventListener('click', () => {
    const next = tasks.find(t => !t.done);
    if (next) openTask(next);
  });

  $('#replanBtn').onclick = async () => {
    if (!confirm('重新规划会替换今天剩余的题目，确定继续吗？')) return;
    const btn = $('#replanBtn');
    btn.disabled = true;
    btn.textContent = '规划中…';
    try {
      await api(`/api/review/plan?refresh=1&subject=${encodeURIComponent(subject)}`);
      toast('已重新规划今日练习');
      App.state = null;
      await renderReview(view);
    } catch (e) {
      toast(e.message, 'err');
      btn.disabled = false;
      btn.textContent = '重新规划';
    }
  };
}

function openImportBatch(items, filename, subject) {
  const rows = items.map((it, i) => `
    <div class="queue-item" style="align-items:flex-start">
      <label style="margin-top:4px"><input type="checkbox" class="import-check" data-i="${i}" checked></label>
      <div class="qi-main">
        <textarea class="import-stem" data-i="${i}" style="min-height:54px">${esc(it.stem || '')}</textarea>
        <input class="import-answer" data-i="${i}" value="${esc(it.answer || '')}" placeholder="参考答案（选填）">
      </div>
    </div>`).join('');
  openModal(`${modalHead(`文件解析 · ${items.length} 道题`, `${esc(filename)} · ${esc(subject)}`)}
    <div class="modal-body">
      <div class="row" style="justify-content:space-between;margin-bottom:8px">
        <label class="tiny"><input type="checkbox" id="importAll" checked> 全选</label>

      </div>
      <div style="max-height:52vh;overflow:auto">${rows || empty('没有解析到题目')}</div>
      <div class="row" style="margin-top:14px">
        <button class="btn primary" id="saveImport">保存选中</button>
        <span class="tiny muted" id="importProgress"></span>
      </div>
      <div id="importErrors" class="tiny" style="color:var(--red);margin-top:8px"></div>
    </div>`);
  $('#importAll').onchange = () => {
    $$('.import-check').forEach((x) => x.checked = $('#importAll').checked);
  };
  $('#saveImport').onclick = async () => {
    const picks = $$('.import-check').filter((x) => x.checked).map((x) => Number(x.dataset.i));
    if (!picks.length) { toast('请至少选择一道题', 'err'); return; }
    const btn = $('#saveImport');
    btn.disabled = true;
    let ok = 0;
    const failures = [];
    for (let n = 0; n < picks.length; n += 1) {
      const i = picks[n];
      const stem = $(`.import-stem[data-i="${i}"]`).value.trim();
      if (!stem) { failures.push({ i, message: '题干为空' }); continue; }
      $('#importProgress').textContent = `保存中 ${n + 1}/${picks.length}`;
      try {
        const cap = await api('/api/capture', { method: 'POST', body: { text: stem, subject } });
        const u = cap.understanding || {};
        const kps = (u.knowledge_points || []).slice(0, 1);
        const ansEl = $(`.import-answer[data-i="${i}"]`);
        await api('/api/questions', {
          method: 'POST',
          body: {
            subject,
            stem,
            answer: ansEl?.value.trim() || u.answer || '',
            kp_ids: kps.map((k) => k.id),
            question_type: '普通题',
            difficulty: u.difficulty ?? 0.5,
            engine: 'file-import',
          },
        });
        ok += 1;
        const check = $(`.import-check[data-i="${i}"]`);
        if (check) check.checked = false;
      } catch (e) {
        failures.push({ i, message: e.message || '保存失败' });
      }
    }
    App.state = null;
    App.graph = null;
    App.questions = [];
    if (failures.length) {
      btn.disabled = false;
      $('#importProgress').textContent = `已保存 ${ok} 道，${failures.length} 道失败`;
      $('#importErrors').textContent = failures.slice(0, 5)
        .map(f => `第 ${f.i + 1} 道：${f.message}`).join('；')
        + (failures.length > 5 ? `；另有 ${failures.length - 5} 道失败` : '');
      toast(`已保存 ${ok} 道，${failures.length} 道失败`, 'err');
      return;
    }
    closeModal();
    toast(`已保存 ${ok} 道题`, ok ? 'ok' : 'err');
    if (ok) location.hash = '#/questions';
  };
}

function openTask(t) {
  openModal(`${modalHead(`今日练习 · ${t.kp_name}`, `${t.kind} · 预计 ${t.minutes} 分钟`)}
    <div class="modal-body">
      <div class="row wrap" style="margin-bottom:10px">
        ${kindPill(t.kind)}
        ${difficultyBars(t.difficulty)}
        ${t.personal || t.paper_item || t.kind==='首次练习' ? '' : `<span class="pill">掌握 ${pct(t.mastery)}</span>`}
      </div>
      ${t.reason ? `<p class="pt-reason">${esc(t.reason)}</p>` : ''}
      <div class="task-stem">${Courses.prompt(t)}</div>
      <textarea rows="3" class="co-notes" placeholder="作答草稿，关闭本题后清除。也可在纸上作答。" aria-label="作答草稿"></textarea>
      ${(t.formulas || []).length ? `<div class="task-formulas">${t.formulas.map((f) => `<span class="chip mono">${esc(prettyMath(f))}</span>`).join('')}</div>` : ''}
      <div class="divider"></div>
      <button class="btn ghost sm" id="showAnswerBtn">查看参考答案</button>
      <div id="answerBox" class="answer-box" style="display:none">${t.verification ? `<p>${esc(t.verification)}</p>` : ''}${Courses.solution(t)}</div>
      ${t.reference_url ? `<div class="action-box" style="margin-top:8px"><b>延伸阅读 · </b><a href="${esc(t.reference_url)}" target="_blank" rel="noreferrer">${esc(t.reference_title || t.reference_url)}</a></div>` : ''}
      <div class="divider"></div>
      <p class="tiny muted">做完后，按实际感受选择：</p>
      <div class="grade-row" id="gradeRow">
        <button class="grade-btn g1" data-grade="1"><b>忘了</b><small>完全没思路</small></button>
        <button class="grade-btn g2" data-grade="2"><b>困难</b><small>想了一会儿</small></button>
        <button class="grade-btn g3" data-grade="3"><b>良好</b><small>基本做对</small></button>
        <button class="grade-btn g4" data-grade="4"><b>轻松</b><small>很快完成</small></button>
      </div>
    </div>`, { focus: true });

  $('#showAnswerBtn').onclick = () => {
    const box = $('#answerBox');
    box.style.display = box.style.display === 'none' ? 'block' : 'none';
    $('#showAnswerBtn').textContent = box.style.display === 'none' ? '查看参考答案' : '收起参考答案';
  };

  if(t.done){$('#gradeRow').textContent='今天已评分';return;}
  $$('#gradeRow .grade-btn').forEach((b) => b.onclick = async () => {
    const grade = Number(b.dataset.grade);
    $$('#gradeRow .grade-btn').forEach((x) => x.disabled = true);
    try {
      const res = await api('/api/review/grade', {
        method: 'POST',
        body: { kp_id: t.kp_id, question_id: t.question_id, grade, personal: !!t.personal },
      });
      App.state = null;
      App.graph = null;
      closeModal();
      await route();
      showTaskResult(res.result);
    } catch (e) {
      toast(e.message, 'err');
      $$('#gradeRow .grade-btn').forEach((x) => x.disabled = false);
    }
  });
}

function showTaskResult(r) {
  openModal(`${modalHead(`已完成 · ${r.name}`, '系统已更新下一次复习时间')}
    <div class="modal-body">
      <div class="metric-grid" style="grid-template-columns:repeat(3,1fr);margin-top:0">
        <div class="metric"><div class="m-label">掌握度</div><div class="m-num">${pct(r.mastery_after)}</div><div class="tiny muted">之前 ${pct(r.mastery_before)}</div></div>
        <div class="metric"><div class="m-label">记忆强度</div><div class="m-num">${r.stability_after}<small> 天</small></div><div class="tiny muted">之前 ${r.stability_before} 天</div></div>
        <div class="metric"><div class="m-label">下次复习</div><div class="m-num">${r.interval_days}<small> 天后</small></div><div class="tiny muted">${esc(r.next_review)}</div></div>
      </div>
      <div class="action-box" style="margin-top:14px"><b>已记录 · </b>${esc(r.explain)}</div>
      <div class="row" style="margin-top:14px">
        <button class="btn primary" data-nav="close">返回列表</button>
        <a class="btn ghost" href="#/graph" data-nav="graph" data-kp="${esc(r.kp_id)}">查看图谱</a>
      </div>
    </div>`, { focus: true });
  toast(`已记录：${r.name} · ${r.status}`, 'ok');
}

/* =========================================================
   6. 诊断报告
   ========================================================= */
let reportSerial = 0;
async function renderReport(view) {
  const serial = ++reportSerial;
  const routeToken = App.routeToken;
  let drawTicket = 0;
  view.innerHTML = `<div class="week-head">
      <div><span class="pill violet">学习周报</span> <span class="tiny muted" id="reportTime"></span></div>
      <div class="row">
        <select id="savedWeeks" aria-label="历史周报" class="btn ghost sm"><option value="">当前周报</option></select>
        <button class="btn ghost sm" id="refreshReport">${I.refresh} 重新生成</button>
        <a class="btn primary sm" href="/api/report/weekly?format=md" target="_blank">${I.doc} 导出 Markdown</a>
      </div>
    </div>
    <div id="reportBody">${loading('正在生成学习周报…')}</div>`;

  const draw = async (snapshot) => {
    const ticket = ++drawTicket;
    const r = snapshot || await api('/api/report/weekly?ts=' + Date.now());
    if (ticket !== drawTicket || App.routeToken !== routeToken || serial !== reportSerial) return;
    $('a[href*="format=md"]').hidden=!!snapshot;
    $('#reportTime').textContent = `生成于 ${r.generated_at} · ${r.week_label}`;
    const s = r.summary;
    $('#reportBody').innerHTML = `
      <div class="diagnosis">${esc(r.diagnosis)}</div>
      ${r.courses?.length?`<section class="panel section-gap"><div class="panel-head"><h3>课程进度</h3></div>
        ${r.courses.map(c=>`<div class="co-home"><b>${esc(c.subject)}</b><span>已练 ${c.practiced} / ${c.total}</span><span>需巩固 ${c.practiced-c.passed} 题</span>
        <span>待补答案 ${c.missing} 题</span>${meter(c.practiced/c.total,'var(--primary)')}</div>`).join('')}</section>`:''}
      ${r.diagnostics?.runs?diagnosticStats(r.diagnostics):''}
      <div class="stat-grid" style="margin-top:16px">
        <div class="stat"><div class="label">近七天录入题目</div><div class="num">${s.new_questions}<small>道</small></div><div class="delta">已录入 ${s.personal_errors ?? '—'} 道</div></div>
        <div class="stat green"><div class="label">完成复习</div><div class="num">${s.reviews_done}<small>次</small></div><div class="delta">${s.reviews_done ? `自评通过率 ${pct(s.accuracy)}` : '暂无自评记录'}</div></div>
        <div class="stat amber"><div class="label">低于达标线的知识点</div><div class="num">${s.weak_count}<small>个</small></div><div class="delta">掌握度 &lt; ${pct(s.gate ?? .6)}</div></div>
        <div class="stat violet"><div class="label">计划用时</div><div class="num">${s.planned_minutes}<small>分钟</small></div><div class="delta">平均掌握度 ${s.assessed===0?'暂无记录':pct(s.mastery_avg)}</div></div>
      </div>
      <div class="grid-2">
        <div class="card">
          <h3>已录入题目涉及的知识点</h3>

          ${r.weak_points.length ? r.weak_points.map((w) => `
            <div class="weak-row">
              <span class="weak-name">${esc(w.name)} ${w.ready.ready ? '' : '<span class="pill red">前置未掌握</span>'}</span>
              <span class="weak-bar">${meter(w.mastery)}</span>
              <span class="weak-val">${pct(w.mastery)}</span>
            </div>`).join('') : empty('数据不足')}
        </div>
        <div class="card">
          <h3>错因类型分布</h3>

          ${barList(r.type_distribution)}
        </div>
      </div>
      <div class="grid-2">
        <div class="card">
          <h3>薄弱点分析</h3>

          ${r.traces.length ? r.traces.map((t, i) => `
            <div style="margin-top:${i ? '16px' : '4px'}">
              <div class="row"><b style="font-size:13px">${esc(t.target_name)}</b><span class="pill ${t.root_cause !== t.target_kp ? 'amber' : 'green'}">主要薄弱点 ${esc(t.root_name)}</span><span class="tiny muted right">排序权重 ${pct(t.confidence)}</span></div>
              <div class="chain" style="margin-top:4px">${t.chain.map((c) => `<div class="chain-node ${c.role}"><span class="cn-dot"></span><div class="cn-body"><b>${esc(c.name)}</b><small>${pct(c.mastery)}</small></div></div>`).join('')}</div>

            </div>`).join('<div class="divider"></div>') : empty('暂无可溯源数据')}
        </div>
        <div class="card">
          <h3>明日行动清单</h3>

          <div class="plan-list">
            ${r.plan.map((p, i) => `<div class="plan-item"><span class="pn">${i + 1}</span><div><b>${esc(p.name)}</b></div><span class="min">${p.minutes}′</span></div>`).join('') || empty('暂无计划')}
          </div>
        </div>
      </div>
      <div class="grid-2 even">
        <div class="card">
          <h3>近 14 天复习趋势</h3>

          ${trendSvg(r.trend)}
        </div>
        <div class="card">
          <h3>近七天录入题目</h3>

          ${r.error_questions.length ? r.error_questions.map((q) => `<div class="kv" data-q="${esc(q.id)}" style="cursor:pointer;border-bottom:1px dashed var(--line)">
            <span style="flex:1">${esc(prettyMath(q.stem))}…</span><span class="pill">${esc(q.kp_name)}</span></div>`).join('') : '<div class="tiny muted">本周没有新增题目</div>'}
        </div>
      </div>`;
    $$('#reportBody [data-q]').forEach((el) => el.onclick = () => openQuestion(el.dataset.q));
  };
  $('#refreshReport').onclick = async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    try {
      $('#savedWeeks').value = '';
      $('#reportBody').innerHTML = loading('重新计算…');
      await draw();
      toast('报告已更新');
    } catch (err) {
      toast(err.message, 'err');
      if ($('#reportBody')) $('#reportBody').innerHTML = empty('报告生成失败：' + esc(err.message));
    } finally {
      if (btn.isConnected) btn.disabled = false;
    }
  };
  await draw();
  if (App.routeToken !== routeToken || serial !== reportSerial) return;
  try {
    const history=(await api('/api/report/history')).reports;
    if (App.routeToken !== routeToken || serial !== reportSerial) return;
    const menu=$('#savedWeeks');
    if (!menu)return;
    menu.hidden=history.length<=1;
    history.slice(1).forEach((r,i)=>menu.add(new Option(r.week,i+1)));
    menu.onchange=()=>{
      const selected=history[menu.value];
      $('a[href*="format=md"]').hidden=!!selected;
      draw(selected?.report).catch(e=>toast(e.message,'err'));
    };
  } catch (err) {
    // 历史快照失败不应覆盖已经生成的本周报告。
    const menu=$('#savedWeeks');
    if (menu) menu.hidden = true;
    toast('历史周报暂时无法读取：' + err.message, 'err');
  }
}

function trendSvg(trend) {
  const W = 620, H = 190, pad = { l: 34, r: 12, t: 12, b: 24 };
  const iw = W - pad.l - pad.r, ih = H - pad.t - pad.b;
  const max = Math.max(1, ...trend.map((t) => t.reviews));
  const bw = iw / trend.length * 0.55;
  const bars = trend.map((t, i) => {
    const x = pad.l + (i + 0.5) * (iw / trend.length) - bw / 2;
    const h = (t.reviews / max) * ih;
    return `<rect x="${x}" y="${pad.t + ih - h}" width="${bw}" height="${Math.max(1, h)}" rx="2" fill="var(--primary-soft)"><title>${t.date} · ${t.reviews} 次</title></rect>`;
  }).join('');
  const pts = trend.map((t, i) => {
    if (t.accuracy == null) return null;
    const x = pad.l + (i + 0.5) * (iw / trend.length);
    const y = pad.t + (1 - t.accuracy) * ih;
    return [x, y];
  }).filter(Boolean);
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  const ticks = [0, 0.5, 1].map((v) => {
    const y = pad.t + (1 - v) * ih;
    return `<text x="${pad.l - 6}" y="${y + 3}" text-anchor="end" fill="var(--muted)" font-size="8">${v * 100}%</text>`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" width="100%">
    ${bars}${ticks}
    <path d="${line}" fill="none" stroke="var(--primary)" stroke-width="1.8" stroke-linejoin="round"/>
    ${pts.map((p) => `<circle cx="${p[0]}" cy="${p[1]}" r="2.6" fill="var(--primary)"/>`).join('')}
    ${trend.map((t, i) => (i % 3 === 0 ? `<text x="${pad.l + (i + 0.5) * (iw / trend.length)}" y="${H - 6}" text-anchor="middle" fill="var(--muted)" font-size="8">${t.label}</text>` : '')).join('')}
  </svg>`;
}

/* =========================================================
   7. 离线评测
   ========================================================= */
async function renderBench(view) {
  view.innerHTML = `
    <div class="bench-hero">
      <div>
        <h3>可复现的开发自查</h3>
        <p>知识点检索使用题库标签。溯源与排期使用合成样本，结果仅用于开发检查。</p>
      </div>
      <button class="btn primary" id="runBench">运行评测</button>
    </div>
    <div id="benchBody" style="margin-top:16px">${loading('读取最近一次评测结果…')}</div>`;

  const draw = (r) => {
    const tr = r.trace || {}, re = r.retrieval || {}, sc = r.scheduling || {};
    const pol = sc.policies || {};
    const rows = Object.entries(pol).map(([k, v]) => `<tr class="${k === 'dual' ? 'hl' : ''}">
      <td>${esc(v.label)}</td>
      <td><b>${pct(v.avg_retention_at_review, 1)}</b></td>
      <td><b>${v.reviews_per_kp}</b></td>
      <td><b>${pct(v.final_mastery, 1)}</b></td>
      <td><b>${v.efficiency}</b></td>
      <td><b>${pct(v.gate_violation_rate, 1)}</b></td>
    </tr>`).join('');
    const better = (a, b) => a > b ? 'good' : 'warn';
    $('#benchBody').innerHTML = `
      <div class="metric-grid">
        <div class="metric ${better(tr.top1, tr.baseline_direct_top1)}"><div class="m-label">溯源 Top-1</div><div class="m-num">${pct(tr.top1, 1)}</div><div class="tiny muted">直接知识点基线 ${pct(tr.baseline_direct_top1, 1)}</div></div>
        <div class="metric good"><div class="m-label">溯源 Top-3</div><div class="m-num">${pct(tr.top3, 1)}</div><div class="tiny muted">MRR ${tr.mrr}</div></div>
        <div class="metric ${better(re.recall_at_5, 0.8)}"><div class="m-label">检索 Recall@5</div><div class="m-num">${pct(re.recall_at_5, 1)}</div><div class="tiny muted">Recall@1 ${pct(re.recall_at_1, 1)}</div></div>
        <div class="metric"><div class="m-label">排期效率</div><div class="m-num">${(pol.dual || {}).efficiency || '—'}</div><div class="tiny muted">保留率 / 每点复习次数</div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3>根因溯源 · 合成自查</h3>
          <p class="sub">${tr.samples} 个合成案例 · seed ${tr.config ? tr.config.seed : 42} · 上游根因 ${(tr.upstream_cases || 0)} 例 / 自身根因 ${(tr.direct_cases || 0)} 例</p>
          <table class="bench-table">
            <tr><th>指标</th><th>数值</th><th>说明</th></tr>
            <tr><td>Top-1 准确率</td><td><b>${pct(tr.top1, 1)}</b></td><td>根因排第一</td></tr>
            <tr><td>Top-3 准确率</td><td><b>${pct(tr.top3, 1)}</b></td><td>根因进入前三</td></tr>
            <tr><td>MRR</td><td><b>${tr.mrr}</b></td><td>平均倒数排名</td></tr>
            <tr><td>上游根因 Top-1</td><td><b>${pct(tr.upstream_top1, 1)}</b></td><td>${tr.upstream_cases} 例，根因不在本题</td></tr>
            <tr><td>自身根因 Top-1</td><td><b>${pct(tr.direct_top1, 1)}</b></td><td>${tr.direct_cases} 例，根因即本题</td></tr>
            <tr><td>直接知识点基线</td><td><b>${pct(tr.baseline_direct_top1, 1)}</b></td><td>不做溯源</td></tr>
            <tr><td>最低掌握度基线</td><td><b>${pct(tr.baseline_min_mastery_top1, 1)}</b></td><td>只看掌握度</td></tr>
            <tr><td>排序权重（命中/未命中）</td><td><b>${tr.mean_confidence_hit} / ${tr.mean_confidence_miss}</b></td><td>权重未校准</td></tr>
          </table>
        </div>
        <div class="card">
          <h3>知识点混合检索</h3>
          <p class="sub">${esc(re.route || '')} · ${re.queries} 条查询</p>
          <table class="bench-table">
            <tr><th>指标</th><th>数值</th></tr>
            <tr><td>Recall@1</td><td><b>${pct(re.recall_at_1, 1)}</b></td></tr>
            <tr><td>Recall@3</td><td><b>${pct(re.recall_at_3, 1)}</b></td></tr>
            <tr><td>Recall@5</td><td><b>${pct(re.recall_at_5, 1)}</b></td></tr>
            <tr><td>MRR</td><td><b>${re.mrr}</b></td></tr>
          </table>
          <div class="bench-notes">知识图谱 ${r.graph ? r.graph.nodes : '—'} 个节点 / ${r.graph ? r.graph.edges : '—'} 条边；检索后端 ${esc(r.embedding_backend)}，使用 RRF 合并候选。</div>
        </div>
      </div>

      <div class="card section-gap">
        <h3>复习排期模拟 · 90 天</h3>
        <p class="sub">${sc.kp_count} 个知识点 × ${sc.seeds ? sc.seeds.length : 3} 个随机种子；同一记忆模型下比较不同策略</p>
        <table class="bench-table">
          <tr><th>策略</th><th>复习时点保留率</th><th>每知识点复习次数</th><th>最终掌握度</th><th>效率</th><th>先修违规率</th></tr>
          ${rows}
        </table>
        <div class="bench-note">${esc(sc.note || '')} </div>
      </div>

      <div class="card section-gap">
        <h3>样例（溯源）</h3>
        <table class="bench-table">
          <tr><th>错题关联点</th><th>合成标签</th><th>系统输出</th><th>排序权重</th><th>命中</th></tr>
          ${(tr.examples || []).map((e) => `<tr><td>${esc(e.target)}</td><td>${esc(e.true_root)}</td><td><b>${esc(e.predicted)}</b></td><td>${pct(e.confidence)}</td><td>${e.hit ? '<span class="pill green">是</span>' : '<span class="pill red">否</span>'}</td></tr>`).join('')}
        </table>
        <div class="bench-note">结果生成于 ${esc(r.generated_at)}，运行耗时 ${r.runtime_sec}s。实验为模拟学生数据上的方法对比，不等同于真实教学效果。</div>
      </div>`;
  };

  const load = async (run) => {
    try {
      let r;
      if (run) {
        $('#benchBody').innerHTML = loading('正在运行合成自查…');
        r = await api('/api/bench', { method: 'POST' });
      } else {
        r = await api('/api/bench');
      }
      draw(r);
    } catch (e) {
      $('#benchBody').innerHTML = `
        <div class="card">${empty(`还没有评测结果：${esc(e.message)}`)}
        <div style="margin-top:12px"><button class="btn primary" id="runBench2">立即运行</button></div></div>`;
      const b = $('#runBench2');
      if (b) b.onclick = () => load(true);
    }
  };
  $('#runBench').onclick = async () => {
    const b = $('#runBench'); b.disabled = true; b.textContent = '运行中…';
    await load(true);
    b.disabled = false; b.textContent = '重新运行';
    toast('开发自查完成');
  };
  await load(false);
}

/* =========================================================
   设置
   ========================================================= */
function openSettings() {
  const par = App.state?.parameters || {};
  const prefs = (App.state && App.state.preferences) || {};
  openModal(`${modalHead('设置', '账户与复习偏好')}
    <div class="modal-body">
      <div class="form">
        <div class="row"><b>${esc(App.state?.user?.name || '')}</b><button class="btn ghost sm" id="signOut">退出登录</button></div>
        <div class="row">
          <div class="field"><label>先修达标线（%）</label><input id="gate" type="number" min="40" max="90" value="${Math.round((prefs.gate??.6)*100)}"></div>
          <div class="field"><label>目标保留率（%）</label><input id="retention" type="number" min="80" max="97" value="${Math.round((prefs.retention??.9)*100)}"></div>
        </div>
        <p class="tiny muted">自评 ${par.n||0} 条 · 知识追踪${par.bkt_fitted?'已校准':'默认参数'} · 记忆稳定性${par.memory_fitted?'已校准':'默认参数'}</p>
        <div class="divider"></div>
        <div class="row" style="gap:12px">
          <div class="field" style="width:150px"><label>每日每科任务数</label>
            <select id="setPer">${Array.from({length:12},(_,i)=>i+1).map((n) => `<option ${Number(prefs.plan_per_subject || 4) === n ? 'selected' : ''}>${n}</option>`).join('')}</select>
          </div>
          <div class="field" style="flex:1"><label>复习重点</label>
            <select id="setFocus">${['均衡', '基础巩固', '提高', '考试冲刺'].map((x) => `<option ${(prefs.focus || '均衡') === x ? 'selected' : ''}>${x}</option>`).join('')}</select>
          </div>
        </div>
        <div class="field"><label>出题提示词</label>
          <textarea id="setPrompt" placeholder="仅用于模型出题，例如限制计算量。">${esc(prefs.study_prompt || '')}</textarea>
        </div>
        <div class="row"><button class="btn primary" id="savePrefs">保存复习偏好</button><span class="tiny muted" id="prefMsg"></span></div>
      </div>
    </div>`, { sm: true });
  $('#signOut').onclick=async()=>{
    await api('/api/logout',{method:'POST'});
    location.reload();
  };
  $('#savePrefs').onclick = async () => {
    try {
      await api('/api/settings/preferences', {
        method: 'POST',
        body: {
          plan_per_subject: Number($('#setPer').value),
          focus: $('#setFocus').value,
          gate: Number($('#gate').value)/100,
          retention: Number($('#retention').value)/100,
          study_prompt: $('#setPrompt').value.trim(),
        },
      });
      App.state = null;
      toast('复习偏好已保存');
      closeModal();
      await loadState();
      await route();
    } catch (e) { $('#prefMsg').textContent = e.message; }
  };
}

/* =========================================================
   用户档案
   ========================================================= */
async function renderProfile(view) {
  if (!App.state) await loadState();
  const s = App.state;
  const st = s.stats || {};
  const prefs = s.preferences || {};
  const par = s.parameters || {};
  view.innerHTML = `
    <div class="grid-2 even">
      <section class="panel">
        <div class="row" style="align-items:flex-start;gap:16px">
          <span class="avatar" style="width:58px;height:58px;font-size:22px">${esc((s.user?.name || '学').charAt(0).toUpperCase())}</span>
          <div style="min-width:0">
            <h2 style="margin:2px 0 4px;font-size:21px">${esc(s.user?.name || '学习档案')}</h2>
            <p class="hint">本机学习档案${s.user?.grade ? ' · ' + esc(s.user.grade) : ''}</p>
            <p class="hint" style="margin-top:4px">所有题目、验证和复习记录保存在当前档案中。</p>
          </div>
        </div>
        <div class="divider"></div>
        <div class="row wrap">
          <button class="btn primary" id="profileSettings" type="button">编辑学习偏好</button>
          <button class="btn ghost" id="profileLogout" type="button">退出登录</button>
        </div>
      </section>
      <section class="panel">
        <div class="panel-head"><h3>学习概况</h3><a class="panel-link" href="#/report">学习报告</a></div>
        <div class="mini-stats">
          <div class="mini-stat"><div class="label">连续学习</div><div class="value">${st.streak || 0}<small>天</small></div></div>
          <div class="mini-stat"><div class="label">近七天复习</div><div class="value">${st.week_reviews || 0}<small>次</small></div></div>
          <div class="mini-stat"><div class="label">平均掌握度</div><div class="value">${st.avg_mastery == null ? '暂无记录' : pct(st.avg_mastery)}</div></div>
        </div>
        <div class="divider"></div>
        <div class="gstat"><span>今日待完成</span><b>${s.plan?.remaining || 0} 项</b></div>
        <div class="gstat"><span>题库题目</span><b>${st.questions || 0} 道</b></div>
        <div class="gstat"><span>薄弱知识点</span><b>${st.weak_count || 0} 个</b></div>
      </section>
    </div>
    <section class="panel section-gap">
      <div class="panel-head"><h3>学习偏好</h3><button class="btn ghost sm" id="profileSettings2" type="button">修改</button></div>
      <div class="grid-3">
        <div><div class="label hint">先修达标线</div><b>${pct(prefs.gate ?? .6)}</b></div>
        <div><div class="label hint">目标保留率</div><b>${pct(prefs.retention ?? .9)}</b></div>
        <div><div class="label hint">每日每科任务</div><b>${prefs.plan_per_subject || 4} 题</b></div>
      </div>
      <div class="divider"></div>
      <p class="hint">模型状态：${s.llm?.mode === 'llm' ? '已接入模型接口' : '使用规则解析'}${par.n ? ' · 自评 ' + par.n + ' 条' : ''}</p>
    </section>`;
  $('#profileSettings')?.addEventListener('click', openSettings);
  $('#profileSettings2')?.addEventListener('click', openSettings);
  $('#profileLogout')?.addEventListener('click', async () => {
    await api('/api/logout', { method: 'POST' });
    location.reload();
  });
}

/* --------------------------------------------------------- boot */
function initChrome() {
  applyTheme(document.documentElement.dataset.theme || 'light');
  let collapsed = false;
  try { collapsed = localStorage.getItem('cuoti-sidebar') === '1'; } catch (e) {}
  setSidebar(collapsed);
  const toggle = (event) => {
    event?.preventDefault();
    if (window.innerWidth <= 900) {
      document.body.classList.toggle('nav-open');
    } else {
      setSidebar(!document.body.classList.contains('sidebar-collapsed'));
    }
  };
  $('#sidebarToggle')?.addEventListener('click', toggle);
  $('#mobileNav')?.addEventListener('click', () => document.body.classList.add('nav-open'));
  $('#sidebarScrim')?.addEventListener('click', closeMobileNav);
  $('#themeToggle')?.addEventListener('click', () => {
    applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  });
  $$('.nav-item, .side-link').forEach(el => el.addEventListener('click', closeMobileNav));
}

$('#settingsBtn').onclick = async()=>{if(!App.state)await loadState();openSettings();};

window.addEventListener('hashchange', route);

(async function boot() {
  $('#todayLabel').textContent = todayStr();
  initChrome();
  if (!DEV) $$('[data-dev]').forEach((el) => { el.style.display = 'none'; });
  try {
    await loadState();
  } catch (e) {
    if($('#signIn'))return;
    toast(e.message, 'err');
  }
  if (!location.hash) history.replaceState(null, '', '#/courses');
  await route();
})();






















