'use strict';

// 这组页面与题库共用登录态。浏览器只提交作答，不计算成绩。
const DX_PHASE = {
  initial:'原题', probe:'对照题', transfer:'迁移练习', practice:'补练',
  waiting:'等待复测', delayed:'延时复测', done:'复测通过', ended:'本轮结束'
};

function diagnosticLink(q) {
  if (!q.diagnostic) return '';
  const latest = q.diagnostic.latest;
  return `<a data-nav="close" href="#/diagnostics/${esc(q.id)}" class="btn primary sm">验证这道题的解法</a>
    ${latest ? `<a data-nav="close" class="btn ghost sm" href="#/diagnostics/${esc(latest)}">最近一次验证</a>` : ''}`;
}

function diagnosticBanner(queue = [], home = false) {
  const item = queue[0];
  if (!home && !item) return '';
  const title = item ? `${item.name} · ${DX_PHASE[item.phase]}` : '错因验证';
  const desc = !item ? '输入你的答案，系统会只改一个条件，检验原来的解法是否还成立。'
    : item.phase === 'waiting' ? `${item.due.slice(0,16)} 开放新题，检验隔天能否独立做对。`
    : item.phase === 'delayed' ? '复测时间已到。请独立完成新题，系统会根据实际作答更新掌握度。'
    : '上次的作答已保存，可以从这里继续。';
  return `<section class="dx-banner"><div><b>${esc(title)}</b><p>${esc(desc)}</p></div>
    <div class="dx-actions">
    ${item ? `<a class="btn ghost sm" href="#/diagnostics">全部验证</a>` : ''}
    <a class="btn primary sm" href="#/diagnostics${item ? '/' + esc(item.id) : ''}">${!item ? '开始验证' : item.phase === 'waiting' ? '查看记录' : '继续作答'}</a>
    </div></section>`;
}

function diagnosticStats(d) {
  if (!d?.runs) return '';
  const fraction = (a, b) => b ? `${a} / ${b}` : '暂无作答';
  return `<div class="card dx-stats"><h3>错因验证 · 累计 ${d.runs} 轮</h3>
    <div><span>原题答对、对照题出错</span><b>${d.collision} 轮</b></div>
    <div><span>迁移首答正确</span><b>${fraction(d.transfer_ok,d.transfer)}</b></div>
    <div><span>延时复测首答正确</span><b>${fraction(d.delayed_ok,d.delayed)}</b></div>
    <a class="btn sm ghost" href="#/diagnostics">查看记录</a></div>`;
}

function dxList(items) {
  return items.map(r => `<a class="dx-record" href="#/diagnostics/${esc(r.id)}">
    <span><b>${esc(r.name)}</b>${r.qid ? ' · '+esc(r.qid) : ''}
    <small>${r.due ? '复测时间 '+esc(r.due.slice(0,16)) : esc(r.updated.slice(0,16))}</small></span>
    <span class="pill ${r.phase==='delayed'?'amber':r.phase==='done'?'green':'cyan'}">${DX_PHASE[r.phase]}</span>
  </a>`).join('');
}

function dxForm(unit, label) {
  return `<form id="dxAnswerForm" class="dx-form">
    <label for="dxAnswer">你的答案${unit ? '（'+esc(unit)+'）' : ''}</label>
    <div><input type="text" id="dxAnswer" maxlength="30" autocomplete="off" placeholder="填数值；分数可写成 3/4，近似题可写小数" required>
      <button type="submit" class="btn primary">${label}</button></div>
    <p class="dx-error" role="alert"></p>
  </form>`;
}

function dxSubmit(root, path, payload) {
  const form = $('#dxAnswerForm',root);
  if (!form) return;
  const btn = $('button', form);
  form.onsubmit = async e => {
    e.preventDefault();
    if (btn.disabled) return;
    btn.disabled = true;
    const url = location.hash;
    try {
      const body = {...payload(), answer: $('#dxAnswer',form).value.trim()};
      const result = await api(path, {method:'POST', body});
      App.state = null;
      App.graph = null;
      if (location.hash !== url || !root.isConnected) return;
      const dest = '#/diagnostics/' + result.id;
      if (dest === url) dxRun(root, result);
      else location.hash = dest;
    } catch (err) {
      $('.dx-error',form).textContent = err.message;
      btn.disabled = false;
    }
  };
}

function dxStart(root, data, source) {
  const topic = source ? data.topics.find(t=>t.id===source.topic) : data.topics[0];
  if (!topic) {
    root.innerHTML = '<p>原题型已停用或无法通过校验，请返回题型列表核对。</p><a href="#/diagnostics">返回题型列表</a>';
    return;
  }
  const subjects = new Set(data.topics.map(t=>t.subject)).size;
  root.innerHTML = `<div class="dx-grid">
    <div class="card dx-main">
      <div class="dx-head"><h3>${source ? esc(source.qid)+' · 验证其中一问' : '选择题型'}</h3>
        <div class="dx-actions">
          <button type="button" id="dxExtend" class="btn ghost sm">用模型扩展题型</button>
          ${source ? '' : '<button type="button" id="dxManage" class="btn ghost sm">管理扩展</button>'}
          ${source ? '<a href="#/diagnostics">自定义练习</a>' : `<span>${subjects} 门课 · ${data.topics.length} 种题型</span>`}
        </div></div>
      ${source ? '' : `<div class="dx-topics">${data.topics.map(t=>`<button type="button" data-topic="${esc(t.id)}">
        <small>${esc(t.subject)}${t.custom ? ' · 模型扩展' : ''}</small>${esc(t.name)}</button>`).join('')}</div>`}
      <div id="dxSetup"></div>
    </div>
    <aside class="card dx-aside"><h3>继续验证</h3>
      ${data.queue.length ? dxList(data.queue) : '<p>尚无进行中的验证。提交原题答案后，进度会自动保存在当前档案。</p>'}
      ${data.past.length ? '<h3>已结束的验证</h3>'+dxList(data.past) : ''}
      <div class="divider"></div>
      <h3>验证方法</h3>
      <ol><li>填写当时算出的结果。</li><li>只改一个条件，区分可能的解法。</li>
      <li>对照计算过程，再做一道新题。</li><li>答对后隔 24 小时独立复测。</li></ol>
      <p>当前有 ${data.topics.length} 类数值题型。内置题型由规则定义，模型扩展题型需确认后加入；若答案无法用已知算法解释，系统会保留“不确定”的结论。</p>
    </aside></div>`;
  function setup(t) {
    const params = source ? source.params : t.params;
    $$('[data-topic]',root).forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.topic===t.id)));
    const slot = $('#dxSetup',root);
    slot.innerHTML = `<section>
      <h2>${esc(t.name)}</h2>
      ${source ? `<div class="dx-original"><h3>题库原文</h3><p>${esc(source.stem)}</p><h3>本次验证的小问</h3></div>` : ''}
      <p class="dx-question" id="dxPrompt"></p>
      ${t.custom ? `<p class="dx-sub">${esc(t.verification)}${t.approx ? '。近似值建议保留至少 5 位有效数字。' : ''}</p>` : ''}
      ${source ? '<p class="dx-sub">请核对数值、单位和限制条件。若题意有变化，请返回题库。</p>' :
        `<details class="dx-reference"><summary>修改题目条件</summary><div class="dx-params">${t.fields.map((label,i)=>`<label>${esc(label)}
          <input type="number" step="1" value="${params[i]}" required></label>`).join('')}</div><p>${esc(t.constraint)}</p></details>`}
      ${dxForm(t.unit,'生成对照题')}
      <p class="dx-sub">先独立作答。对照题完成后再显示计算过程。</p>
    </section>`;
    const inputs = $$('.dx-params input',slot);
    const values = () => source ? params : inputs.map(el=>el.valueAsNumber);
    function update() {
      const x = values();
      $('#dxPrompt',slot).textContent = t.text.replace(/\{(\d+)\}/g, (_,i)=>Number.isFinite(x[i]) ? x[i] : '□').replaceAll('+ -','− ');
    }
    inputs.forEach(el=>el.oninput=update);
    update();
    dxSubmit(slot,'/api/diagnostics',()=>({topic:t.id,params:values(),qid:source?.qid}));
  }
  $$('[data-topic]',root).forEach(b=>b.onclick=()=>setup(data.topics.find(t=>t.id===b.dataset.topic)));
  $('#dxExtend',root).onclick = () => dxOpenExtend(root, data);
  if ($('#dxManage',root)) $('#dxManage',root).onclick = () => dxOpenManage(root);
  setup(topic);
}

async function dxOpenManage(root) {
  const data = await api('/api/diagnostics/families');
  openModal(`${modalHead('管理扩展数值题型','停用后不再出现在题型列表；已有验证记录仍可查看。')}
    <div class="modal-body dx-manage">
      ${data.families.length ? data.families.map(f => `<div class="dx-manage-row">
        <div><b>${esc(f.name)}</b><small>${esc(f.subject)} · v${esc(f.version || 1)} · ${esc(f.updated || f.created || '')}</small></div>
        <div class="dx-actions">
          <button type="button" class="btn ghost sm" data-history-family="${esc(f.id)}">历史</button>
          <button type="button" class="btn ghost sm" data-edit-family="${esc(f.id)}">编辑</button>
          <button type="button" class="btn ${f.enabled ? 'ghost' : 'primary'} sm" data-family="${esc(f.id)}" data-enabled="${f.enabled ? '1' : '0'}">${f.enabled ? '停用' : '启用'}</button>
        </div>
      </div>`).join('') : '<p class="dx-sub">还没有模型扩展题型。</p>'}
      <div class="dx-actions"><button type="button" class="btn ghost modal-close">关闭</button></div>
      <p class="dx-error" role="alert"></p>
    </div>`);
  $$('[data-family]', $('#modalRoot')).forEach(button => {
    button.onclick = async () => {
      if (button.disabled) return;
      button.disabled = true;
      try {
        await api('/api/diagnostics/families/enabled', {method: 'POST', body: {
          id: button.dataset.family, enabled: button.dataset.enabled !== '1',
        }});
        closeModal();
        toast(button.dataset.enabled === '1' ? '题型已停用' : '题型已启用');
        if (root.isConnected) dxStart(root, await api('/api/diagnostics'));
      } catch (err) {
        $('.dx-error', $('#modalRoot')).textContent = err.message;
        button.disabled = false;
      }
    };
  });
  $$('[data-edit-family]', $('#modalRoot')).forEach(button => {
    button.onclick = () => {
      const family = data.families.find(f => f.id === button.dataset.editFamily);
      if (family) dxEditFamily(root, family);
    };
  });
  $$('[data-history-family]', $('#modalRoot')).forEach(button => {
    button.onclick = async () => {
      const family = data.families.find(f => f.id === button.dataset.historyFamily);
      if (family) dxFamilyHistory(root, family);
    };
  });
}

async function dxFamilyHistory(root, family) {
  let data;
  try { data = await api('/api/diagnostics/families/' + encodeURIComponent(family.id) + '/versions'); }
  catch (err) { toast(err.message, 'err'); return; }
  openModal(`${modalHead('版本历史 · ' + family.name, '恢复旧版本会生成一条新版本，不会丢失当前记录。')}
    <div class="modal-body dx-manage">
      ${data.versions.length ? data.versions.map(v => `<div class="dx-manage-row">
        <div><b>v${esc(v.version)}</b><small>${esc(v.subject)} · ${esc(v.name)} · ${esc(v.created)}</small></div>
        ${v.version === family.version ? '<span class="dx-sub">当前版本</span>' : `<button type="button" class="btn ghost sm" data-restore-family="${esc(v.version)}">恢复</button>`}
      </div>`).join('') : '<p class="dx-sub">没有可显示的历史版本。</p>'}
      <div class="dx-actions"><button type="button" class="btn ghost modal-close">关闭</button></div>
      <p class="dx-error" role="alert"></p>
    </div>`);
  $$('[data-restore-family]', $('#modalRoot')).forEach(button => {
    button.onclick = async () => {
      if (button.disabled) return;
      button.disabled = true;
      try {
        await api('/api/diagnostics/families/rollback', {method: 'POST', body: {
          id: family.id, version: Number(button.dataset.restoreFamily),
        }});
        closeModal();
        toast('已恢复旧版本并生成新版本');
        if (root.isConnected) dxStart(root, await api('/api/diagnostics'));
      } catch (err) {
        $('.dx-error', $('#modalRoot')).textContent = err.message;
        button.disabled = false;
      }
    };
  });
}

function dxEditFamily(root, family) {
  let spec;
  try { spec = JSON.parse(family.spec); } catch (err) { toast('题型定义无法读取', 'err'); return; }
  openModal(`${modalHead('编辑扩展数值题型', '保存前会重新校验表达式、参数和模板；成功后版本号增加。')}
    <div class="modal-body dx-spec">
      <div class="field"><label for="dxEditSpec">题型定义（JSON）</label>
        <textarea id="dxEditSpec" maxlength="12000" style="min-height:430px">${esc(JSON.stringify(spec, null, 2))}</textarea></div>
      <p class="dx-note">编辑后会重新核对参考答案。没有本地复算规则的题型须保留至少两组不同参数的 references，例如 <code>[{"params":[2,2],"answer":"4"},{"params":[3,2],"answer":"6"}]</code>。</p>
      <div class="dx-actions"><button type="button" class="btn primary" id="dxSaveSpec">保存</button>
        <button type="button" class="btn ghost modal-close">取消</button></div>
      <p class="dx-error" role="alert"></p>
    </div>`);
  const button = $('#dxSaveSpec');
  const error = $('.dx-error', $('#modalRoot'));
  button.onclick = async () => {
    let next;
    try { next = JSON.parse($('#dxEditSpec').value); }
    catch (err) { error.textContent = 'JSON 格式不正确：' + err.message; return; }
    button.disabled = true;
    error.textContent = '';
    try {
      await api('/api/diagnostics/families/update', {method: 'POST', body: {id: family.id, spec: next}});
      closeModal();
      toast('题型已更新');
      if (root.isConnected) dxStart(root, await api('/api/diagnostics'));
    } catch (err) {
      error.textContent = err.message;
      button.disabled = false;
    }
  };
}

function dxOpenExtend(root, data, previous = {}) {
  const subjects = [...new Set(data.topics.map(t=>t.subject))];
  const suggest = subjects.map(s=>`<option value="${esc(s)}"></option>`).join('');
  openModal(`${modalHead('用模型扩展题型','模型只提出草案；公式、参数和模板由本地校验，确认后才加入题型列表。')}
    <div class="modal-body">
      <form id="dxExtendForm" class="form">
        <div class="field"><label for="dxExtendSubject">学科</label>
          <input id="dxExtendSubject" type="text" list="dxExtendSubjectList" maxlength="40" placeholder="例如：操作系统" required>
          <datalist id="dxExtendSubjectList">${suggest}</datalist></div>
        <div class="field"><label for="dxExtendName">题型名称</label>
          <input id="dxExtendName" type="text" maxlength="40" placeholder="例如：平均等待时间" required></div>
        <div class="field"><label for="dxExtendExample">示例题干（可选）</label>
          <textarea id="dxExtendExample" maxlength="2000" placeholder="给模型一个具体例子，便于提取变量和标准算式"></textarea></div>
        <div class="field"><label for="dxExtendAnswer">示例答案（可选）</label>
          <input id="dxExtendAnswer" type="text" maxlength="60" placeholder="如果有，用它核对标准算式"></div>
        <p class="dx-sub">模型生成的公式必须经过核对。当前支持精确分数和实数近似两类数值题。</p>
        <div class="dx-actions">
          <button type="submit" class="btn primary" id="dxGenerate">生成题型草案</button>
          <button type="button" class="btn ghost modal-close">取消</button>
        </div>
        <p class="dx-error" role="alert"></p>
      </form>
    </div>`);
  const form = $('#dxExtendForm');
  $('#dxExtendSubject', form).value = previous.subject || '';
  $('#dxExtendName', form).value = previous.topic || '';
  $('#dxExtendExample', form).value = previous.example || '';
  $('#dxExtendAnswer', form).value = previous.answer || '';
  const button = $('#dxGenerate', form);
  form.onsubmit = async e => {
    e.preventDefault();
    if (button.disabled) return;
    const error = $('.dx-error', form);
    error.textContent = '';
    const body = {
      subject: $('#dxExtendSubject', form).value.trim(),
      topic: $('#dxExtendName', form).value.trim(),
      example: $('#dxExtendExample', form).value.trim(),
      answer: $('#dxExtendAnswer', form).value.trim(),
    };
    if (!body.subject || !body.topic) {
      error.textContent = '请填写学科和题型名称。';
      return;
    }
    button.disabled = true;
    button.textContent = '生成中…';
    try {
      const result = await api('/api/diagnostics/families/propose', {method:'POST', body});
      if (!$('#dxExtendForm') || !root.isConnected) return;
      dxExtendPreview(root, data, result, body);
    } catch (err) {
      error.textContent = err.message;
      button.disabled = false;
      button.textContent = '生成题型草案';
    }
  };
}

function dxExtendPreview(root, data, result, previous) {
  const s = result.spec;
  const v = result.validation;
  const fields = s.fields.map((name, i)=>`${esc(name)} = ${esc(s.default[i])}`).join('，');
  const wrong = s.wrong.map(rule=>`<tr><th>${esc(rule.name)}</th><td><code>${esc(rule.expression)}</code></td></tr>`).join('');
  openModal(`${modalHead('确认模型题型草案', `${s.subject} · ${s.name}`)}
    <div class="modal-body dx-spec">
      <p class="dx-note">${esc(result.note)}</p>
      <section><h3>默认参数</h3><p>${fields}</p><p>${esc(s.constraint)}</p></section>
      <section><h3>标准解法</h3><p><code>${esc(s.standard_name)}：${esc(s.standard)}</code></p>
        <p class="dx-sub">判分方式：${s.approx ? '近似数值，允许小数误差' : '精确分数'}。</p></section>
      <section><h3>错误解法</h3><table>
        <thead><tr><th>名称</th><th>算式</th></tr></thead><tbody>${wrong}</tbody></table></section>
      <section><h3>题干模板</h3><p>${esc(s.question)}</p>
        <p class="dx-sub">迁移：${esc(s.transfer)}</p>
        <p class="dx-sub">说明：${esc(s.explain)}</p></section>
      <section class="dx-checks"><h3>核对答案</h3>
        ${v.verifier ? `<p>本地按${esc(v.verifier)}独立复算，${v.checked_samples} 组参数结果一致。</p>` :
          '<p>请根据教材或独立计算填写答案。两组不同的参数都通过后才可保存。</p>'}
        ${v.reference_checked ? '<p>已核对你提供的示例答案。</p>' : ''}
        ${v.challenges.map((c,i)=>`<div class="field"><label for="dxCheck${i}">${esc(c.question)}</label>
          <input id="dxCheck${i}" type="text" maxlength="30" autocomplete="off" required placeholder="填写数值或分数${s.unit ? '（'+esc(s.unit)+'）' : ''}"></div>`).join('')}
      </section>
      <div class="dx-actions">
        <button type="button" class="btn primary" id="dxConfirm">确认加入</button>
        <button type="button" class="btn ghost" id="dxBack">返回修改</button>
        <button type="button" class="btn ghost modal-close">取消</button>
      </div>
      <p class="dx-error" role="alert"></p>
    </div>`);
  const error = $('.dx-error', $('#modalRoot'));
  const confirm = $('#dxConfirm');
  confirm.onclick = async () => {
    if (confirm.disabled) return;
    error.textContent = '';
    confirm.disabled = true;
    confirm.textContent = '保存中…';
    try {
      const references = [...s.references];
      v.challenges.forEach((c,i)=>{
        const input = $('#dxCheck'+i);
        const answer = input.value.trim();
        if (!answer) {
          input.focus();
          throw new Error('请填写核对题的答案。');
        }
        references.push({params:c.params, answer});
      });
      const saved = await api('/api/diagnostics/families', {method:'POST', body:{spec:{...s,references}}});
      closeModal();
      toast('题型已加入：' + saved.name);
      if (!root.isConnected) return;
      const catalog = await api('/api/diagnostics');
      if (root.isConnected) dxStart(root, catalog);
    } catch (err) {
      error.textContent = err.message;
      confirm.disabled = false;
      confirm.textContent = '确认加入';
    }
  };
  $('#dxBack').onclick = () => dxOpenExtend(root, data, previous);
}

function dxCounterexample(d) {
  const r = d.result;
  const cells = vals => vals.map(v=>`<td>${esc(v)}</td>`).join('');
  return `<section class="card dx-evidence">
    <h2>${esc(r.title)}</h2><p id="dxConclusion">${esc(r.note)}</p>
    <table><caption>同一组条件下，各种解法会算出什么结果${d.unit ? '（'+esc(d.unit)+'）' : ''}</caption>
    <thead><tr><th>算法</th>${d.evidence.map((a,i)=>`<th>${i?'对照 '+i:'原题'}</th>`).join('')}</tr></thead>
    <tbody><tr class="dx-own"><th>你的作答</th>${cells(d.evidence.map(a=>a.answer))}</tr>
    ${r.rows.map(row=>`<tr class="${row.standard?'dx-standard':row.fits?'dx-match':''}">
      <th>${esc(row.name)}${row.standard?'（标准）':row.fits?'（吻合）':''}</th>${cells(row.values)}</tr>`).join('')}</tbody></table>
    ${d.evidence.map((a,i)=>`<details class="dx-reference" ${i===d.evidence.length-1?'open':''}>
      <summary>${i?'对照题 '+i:'原题'} · ${a.correct?'答对':'答错'}</summary>
      <p>${esc(a.question)}</p><p class="dx-solution">${esc(a.solution)}</p></details>`).join('')}
    ${d.contrast?.rows.length ? `<div id="dxExplore" class="dx-explore"><label for="dxRange">沿用最后一道对照题，改变${esc(d.contrast.field)}</label>
        <input id="dxRange" type="range" min="0" max="${d.contrast.rows.length-1}" step="1">
        <output for="dxRange" id="dxPreview"></output></div>` : ''}
  </section>`;
}

function dxExplorer(root, c) {
  const slider = $('#dxRange', root);
  if (!slider || !c) return;
  const preview = $('#dxPreview', root);
  slider.value = c.rows.findIndex(v=>v.value===c.base);
  slider.oninput = () => {
    const row = c.rows[slider.value];
    slider.setAttribute('aria-valuetext',String(row.value));
    preview.innerHTML = `<b>${esc(c.field)} = ${row.value}</b>
      <div><span>${esc(c.name)}</span><strong>${esc(row.predicted)}</strong></div>
      <div><span>标准计算</span><strong>${esc(row.correct)}</strong></div>
      <p>${esc(row.explain)}</p>`;
  };
  slider.oninput();
}

function dxAttempts(attempts) {
  if (!attempts?.length) return '';
  return `<h3>练习记录</h3>${attempts.map(a=>`<details class="dx-reference" ${a===attempts.at(-1)?'open':''}>
    <summary>${DX_PHASE[a.stage]} · ${a.correct?'答对':'答错'} · ${esc(a.ts.slice(5,16))}</summary>
    <p>${esc(a.question)}</p><p>你填了 ${esc(a.answer)}。${esc(a.solution)}</p>
    ${a.stage==='delayed' ? `<p>${a.update?`掌握度 ${pct(a.update.before)} → ${pct(a.update.after)}`:a.update_note||'该考点今天已更新过，本次只记录作答。'}</p>` : ''}
    </details>`).join('')}`;
}

function dxRun(root, d) {
  const phase = d.phase;
  const step = {probe:1,transfer:2,practice:2,waiting:3,delayed:3,done:4,ended:4}[phase];
  const title = phase==='probe' ? '只改变一个条件' : DX_PHASE[phase];
  let note = '';
  if (phase === 'waiting') note = `本次练习答对。${d.due.slice(0,16)} 后，请回到复习计划完成一道新题。`;
  if (phase === 'done') note = '本轮延时复测已答对。可以在诊断报告中查看首答记录。';
  if (phase === 'ended') note = '本轮可用的新题已做完，可更换题目条件开始新一轮。';
  if (phase === 'practice') note = '上一题没有答对。核对下面的练习记录，再试一次。';
  if (phase === 'delayed') note = '独立完成这道题。每个考点每天只用第一次延时复测更新掌握度。';
  if (phase === 'transfer') note = '换一个情境试试。答对后，系统会安排 24 小时后的独立复测。';
  root.innerHTML = `<div class="dx-head">
    <h3>${esc(d.subject)} · ${esc(d.name)} ${esc(d.qid)}</h3>
    <a href="#/diagnostics">所有验证</a></div>
    <ol class="dx-progress">${['原题','对照题','迁移练习','延时复测'].map((s,i)=>`<li class="${i===step?'active':i<step?'done':''}">${i<step?'✓ ':''}${s}</li>`).join('')}</ol>
    <div class="dx-grid ${d.result?'with-proof':''} ${phase==='delayed'?'dx-alone':''}">
    ${d.result ? dxCounterexample(d) : ''}
    <section class="card dx-main">
      <h2>${title}</h2>
      ${d.changes ? `<p class="dx-change">与原题相比，${esc(d.changes.join('，'))}，其余条件不变。</p>` : ''}
      ${note ? `<p>${esc(note)}</p>` : ''}
      ${d.question ? `<div class="dx-question">${esc(d.question)}</div>
        ${d.approx ? '<p class="dx-sub">近似值建议保留至少 5 位有效数字。</p>' : ''}
        ${dxForm(d.unit,phase==='probe'?'核对解法':'提交答案')}` : ''}
      ${dxAttempts(d.attempts)}
      ${d.contrast?.mini ? `<div class="dx-mini"><h3>一个可以手算的反例</h3>
        <p>${esc(d.contrast.mini.question)}</p>
        <p>按「${esc(d.contrast.name)}」会得到 ${esc(d.contrast.mini.predicted)} ${esc(d.unit)}。</p>
        <p class="dx-solution">${esc(d.contrast.mini.solution)}</p></div>` : ''}
      ${!d.question ? '<div class="dx-actions"><a class="btn primary sm" href="#/review">复习计划</a><a class="btn ghost sm" href="#/report">诊断报告</a></div>' : ''}
    </section>
    ${d.previous ? `<aside class="card dx-aside"><h3>已提交的答案</h3>
      ${d.previous.map(h=>`<p>${esc(h.question)}</p><b>你填了 ${esc(h.answer)} ${esc(d.unit)}</b>`).join('')}
      <div class="divider"></div>
      <p>${d.possibilities>1 ? `有 ${d.possibilities} 种已知算法能算出你的结果。对照题会让它们的结果尽量不同。`
         : '再算一次，检查原来的解法在新条件下能否成立。'}</p></aside>` : ''}
    </div>`;
  dxExplorer(root, d.contrast);
  dxSubmit(root, '/api/diagnostics/'+d.id, ()=>({revision:d.revision}));
  window.scrollTo(0,0);
}

async function renderDiagnostics(view) {
  const key = location.hash.split('/')[2] || '';
  view.innerHTML = '<section id="diagnostics">'+loading()+'</section>';
  const root = $('#diagnostics',view);
  if (/^[a-f0-9]{32}$/.test(key)) {
    const d = await api('/api/diagnostics/'+key);
    if (root.isConnected) dxRun(root,d);
    return;
  }
  const [catalog, question] = await Promise.all([
    api('/api/diagnostics'), /^Q[0-9]+$/.test(key) ? api('/api/questions/'+key) : null
  ]);
  if (!root.isConnected) return;
  if (question && !question.diagnostic) {
    dxQuestionMatch(root, catalog, question);
    return;
  }
  dxStart(root, catalog, question ? {...question.diagnostic, stem: question.stem} : null);
}

function dxQuestionMatch(root, catalog, question) {
  root.innerHTML = `<div class="card">
    <h3>这道题没有内置数值题型</h3>
    <p class="dx-sub">可以在已确认的模型扩展题型中尝试匹配，匹配结果仍需核对题目条件和参数。</p>
    <div class="dx-actions"><button type="button" id="dxMatch" class="btn primary">用模型匹配动态题型</button>
      <a class="btn ghost" href="#/diagnostics">手动选择题型</a></div>
    <p class="dx-error" role="alert"></p>
  </div>`;
  const button = $('#dxMatch', root);
  button.onclick = async () => {
    if (button.disabled) return;
    const error = $('.dx-error', root);
    error.textContent = '';
    button.disabled = true;
    button.textContent = '匹配中…';
    try {
      const result = await api('/api/diagnostics/match', {method: 'POST', body: {qid: question.id}});
      if (!root.isConnected) return;
      dxStart(root, catalog, {qid: question.id, stem: question.stem, topic: result.topic, params: result.params});
    } catch (err) {
      error.textContent = err.message;
      button.disabled = false;
      button.textContent = '用模型匹配动态题型';
    }
  };
}
