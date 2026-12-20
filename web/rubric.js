'use strict';

// 文本/证明题由模型按参考答案和评分要点评价，不参与数值信息增益判断。
const RB_STAGE = {initial: '原题', contrast: '对照题', transfer: '迁移题', done: '完成'};

function rbVerdict(j) {
  if (!j) return '尚未评分';
  if (j.verdict === 'standard') return '符合参考答案';
  if (j.verdict === 'misconception') return '符合常见误解：' + j.misconception;
  return '暂时无法判断';
}

function rbBadge(j) {
  const cls = j.verdict === 'standard' ? 'green' : j.verdict === 'misconception' ? 'amber' : 'cyan';
  return `<span class="pill ${cls}">${esc(rbVerdict(j))}</span>`;
}

function rbHistory(history) {
  return history.map((item, i) => `<details class="rb-attempt" ${i === history.length - 1 ? 'open' : ''}>
    <summary>${esc(RB_STAGE[item.stage] || item.stage)} · ${esc(rbVerdict(item.judgment))}</summary>
    <p>${esc(item.question)}</p>
    <blockquote>${esc(item.answer)}</blockquote>
    ${rbCriteria(item.judgment)}
    ${rbReview(item.judgment)}
    <p class="rb-reason">模型理由：${esc(item.judgment.reason)}</p>
  </details>`).join('');
}

function rbReview(j) {
  if (!j.double_checked) return '';
  if (j.verdict === 'unclear') return '<p class="rb-note">复核：两次模型评分不一致或未形成可用结论，已标记为需人工复核。</p>';
  return '<p class="rb-note">复核：两次评分结论一致。</p>';
}

function rbCriteria(j) {
  if (!j.criteria || !j.criteria.length) return '';
  const label = {met: '满足', partial: '部分满足', missing: '缺少', unclear: '无法判断'};
  return `<ul class="rb-criteria">${j.criteria.map(c => `<li><span class="pill ${c.status === 'met' ? 'green' : c.status === 'missing' ? 'amber' : 'cyan'}">${esc(label[c.status] || c.status)}</span>
    <span>${esc(c.criterion)}</span>${c.evidence ? `<small>${esc(c.evidence)}</small>` : ''}</li>`).join('')}</ul>`;
}

function rbRecord(r) {
  return `<a class="rb-record" href="#/rubrics/${esc(r.id)}">
    <span><b>${esc(r.name)}</b><small>${esc(r.subject)} · ${esc(r.updated.slice(0, 16))}</small></span>
    <span class="pill ${r.phase === 'done' ? 'green' : 'cyan'}">${esc(RB_STAGE[r.phase] || r.phase)}</span>
  </a>`;
}

function rbHome(root, data) {
  const topic = data.topics[0];
  root.innerHTML = `<div class="rb-grid">
    <div class="card rb-main">
      <div class="rb-head"><h3>文本与证明题</h3>
        <div class="rb-actions">
          <button type="button" id="rbExtend" class="btn ghost sm">用模型扩展文本题型</button>
          <button type="button" id="rbManage" class="btn ghost sm">管理扩展</button>
        </div></div>
      <p class="rb-note">${esc(data.note)}</p>
      ${data.topics.length ? `<div class="rb-topics">${data.topics.map(t => `<button type="button" data-rb-topic="${esc(t.id)}">
          <small>${esc(t.subject)}</small>${esc(t.name)}</button>`).join('')}</div>` :
        empty('还没有文本题型。点击“用模型扩展文本题型”生成并确认一个。')}
      <div id="rbSetup"></div>
    </div>
    <aside class="card rb-aside"><h3>最近评分</h3>
      ${data.runs.length ? data.runs.map(rbRecord).join('') : '<p>还没有文本评分记录。</p>'}
      <div class="divider"></div>
      <h3>使用范围</h3>
      <p>文本评分使用模型判断答案是否达到评分要点。它适合概念解释、证明思路和简答题，不用于数值信息增益判断。</p>
      <p>评分不会更新知识点掌握度，也不能代替教师复核。</p>
    </aside>
  </div>`;
  $('#rbExtend', root).onclick = () => rbOpenExtend(root, data);
  $('#rbManage', root).onclick = () => rbOpenManage(root);
  if (!topic) return;
  const setup = t => {
    $$('[data-rb-topic]', root).forEach(b => b.setAttribute('aria-pressed', String(b.dataset.rbTopic === t.id)));
    const slot = $('#rbSetup', root);
    slot.innerHTML = `<section class="rb-question-card">
      <h2>${esc(t.name)}</h2>
      ${t.shared_guide ? '<p class="rb-note">该旧题型的三道题共用评分标准，请逐题核对。</p>' : ''}
      <div class="rb-question">${esc(t.question)}</div>
      <form id="rbStartForm" class="form">
        <div class="field"><label for="rbAnswer">你的答案</label>
          <textarea id="rbAnswer" maxlength="2000" required placeholder="写出你的解释或证明思路"></textarea></div>
        <div class="rb-actions"><button type="submit" class="btn primary">提交评分</button></div>
        <p class="rb-error" role="alert"></p>
      </form>
    </section>`;
    const form = $('#rbStartForm', slot);
    const btn = $('button', form);
    form.onsubmit = async e => {
      e.preventDefault();
      const answer = $('#rbAnswer', form).value.trim();
      if (!answer) return;
      btn.disabled = true;
      btn.textContent = '评分中…';
      try {
        const result = await api('/api/rubrics/start', {method: 'POST', body: {topic: t.id, answer}});
        location.hash = '#/rubrics/' + result.id;
      } catch (err) {
        $('.rb-error', form).textContent = err.message;
        btn.disabled = false;
        btn.textContent = '提交评分';
      }
    };
  };
  $$('[data-rb-topic]', root).forEach(b => b.onclick = () => setup(data.topics.find(t => t.id === b.dataset.rbTopic)));
  $('#rbExtend', root).onclick = () => rbOpenExtend(root, data);
  setup(topic);
}

async function rbOpenManage(root) {
  const data = await api('/api/rubrics/management');
  openModal(`${modalHead('管理扩展文本题型','停用后不再出现在题型列表；已有评分记录仍可查看。')}
    <div class="modal-body rb-manage">
      ${data.rubrics.length ? data.rubrics.map(r => `<div class="rb-manage-row">
        <div><b>${esc(r.name)}</b><small>${esc(r.subject)} · v${esc(r.version || 1)} · ${esc(r.updated || r.created || '')}</small></div>
        <div class="rb-actions">
          <button type="button" class="btn ghost sm" data-history-rubric="${esc(r.id)}">历史</button>
          <button type="button" class="btn ghost sm" data-edit-rubric="${esc(r.id)}">编辑</button>
          <button type="button" class="btn ${r.enabled ? 'ghost' : 'primary'} sm" data-rubric="${esc(r.id)}" data-enabled="${r.enabled ? '1' : '0'}">${r.enabled ? '停用' : '启用'}</button>
        </div>
      </div>`).join('') : '<p class="rb-note">还没有模型扩展文本题型。</p>'}
      <div class="rb-actions"><button type="button" class="btn ghost modal-close">关闭</button></div>
      <p class="rb-error" role="alert"></p>
    </div>`);
  $$('[data-rubric]', $('#modalRoot')).forEach(button => {
    button.onclick = async () => {
      if (button.disabled) return;
      button.disabled = true;
      try {
        await api('/api/rubrics/enabled', {method: 'POST', body: {
          id: button.dataset.rubric, enabled: button.dataset.enabled !== '1',
        }});
        closeModal();
        toast(button.dataset.enabled === '1' ? '文本题型已停用' : '文本题型已启用');
        if (root.isConnected) rbHome(root, await api('/api/rubrics'));
      } catch (err) {
        $('.rb-error', $('#modalRoot')).textContent = err.message;
        button.disabled = false;
      }
    };
  });
  $$('[data-edit-rubric]', $('#modalRoot')).forEach(button => {
    button.onclick = () => {
      const rubric = data.rubrics.find(r => r.id === button.dataset.editRubric);
      if (rubric) rbEditRubric(root, rubric);
    };
  });
  $$('[data-history-rubric]', $('#modalRoot')).forEach(button => {
    button.onclick = () => {
      const rubric = data.rubrics.find(r => r.id === button.dataset.historyRubric);
      if (rubric) rbRubricHistory(root, rubric);
    };
  });
}

async function rbRubricHistory(root, rubric) {
  let data;
  try { data = await api('/api/rubrics/management/' + encodeURIComponent(rubric.id) + '/versions'); }
  catch (err) { toast(err.message, 'err'); return; }
  openModal(`${modalHead('版本历史 · ' + rubric.name, '恢复旧版本会生成一条新版本，不会丢失当前记录。')}
    <div class="modal-body rb-manage">
      ${data.versions.length ? data.versions.map(v => `<div class="rb-manage-row">
        <div><b>v${esc(v.version)}</b><small>${esc(v.subject)} · ${esc(v.name)} · ${esc(v.created)}</small></div>
        ${v.version === rubric.version ? '<span class="rb-note">当前版本</span>' : `<button type="button" class="btn ghost sm" data-restore-rubric="${esc(v.version)}">恢复</button>`}
      </div>`).join('') : '<p class="rb-note">没有可显示的历史版本。</p>'}
      <div class="rb-actions"><button type="button" class="btn ghost modal-close">关闭</button></div>
      <p class="rb-error" role="alert"></p>
    </div>`);
  $$('[data-restore-rubric]', $('#modalRoot')).forEach(button => {
    button.onclick = async () => {
      if (button.disabled) return;
      button.disabled = true;
      try {
        await api('/api/rubrics/rollback', {method: 'POST', body: {
          id: rubric.id, version: Number(button.dataset.restoreRubric),
        }});
        closeModal();
        toast('已恢复旧版本并生成新版本');
        if (root.isConnected) rbHome(root, await api('/api/rubrics'));
      } catch (err) {
        $('.rb-error', $('#modalRoot')).textContent = err.message;
        button.disabled = false;
      }
    };
  });
}

function rbEditRubric(root, rubric) {
  let spec;
  try { spec = JSON.parse(rubric.spec); } catch (err) { toast('题型定义无法读取', 'err'); return; }
  openModal(`${modalHead('编辑扩展文本题型', '保存前会重新校验题目、参考答案和评分要点；成功后版本号增加。')}
    <div class="modal-body rb-spec">
      <div class="field"><label for="rbEditSpec">题型定义（JSON）</label>
        <textarea id="rbEditSpec" maxlength="12000" style="min-height:430px">${esc(JSON.stringify(spec, null, 2))}</textarea></div>
      <p class="rb-note">修改后点击保存，服务端会重新执行完整校验并记录新版本。</p>
      <div class="rb-actions"><button type="button" class="btn primary" id="rbSaveSpec">保存</button>
        <button type="button" class="btn ghost modal-close">取消</button></div>
      <p class="rb-error" role="alert"></p>
    </div>`);
  const button = $('#rbSaveSpec');
  const error = $('.rb-error', $('#modalRoot'));
  button.onclick = async () => {
    let next;
    try { next = JSON.parse($('#rbEditSpec').value); }
    catch (err) { error.textContent = 'JSON 格式不正确：' + err.message; return; }
    button.disabled = true;
    error.textContent = '';
    try {
      await api('/api/rubrics/update', {method: 'POST', body: {id: rubric.id, spec: next}});
      closeModal();
      toast('文本题型已更新');
      if (root.isConnected) rbHome(root, await api('/api/rubrics'));
    } catch (err) {
      error.textContent = err.message;
      button.disabled = false;
    }
  };
}

function rbOpenExtend(root, data) {
  openModal(`${modalHead('用模型扩展文本题型', '生成原题、对照题、迁移题和评分要点；确认后才加入题型列表。')}
    <div class="modal-body">
      <form id="rbExtendForm" class="form">
        <div class="field"><label for="rbExtSubject">学科</label><input id="rbExtSubject" type="text" maxlength="40" placeholder="例如：操作系统" required></div>
        <div class="field"><label for="rbExtName">题型名称</label><input id="rbExtName" type="text" maxlength="40" placeholder="例如：解释进程与线程的区别" required></div>
        <div class="field"><label for="rbExtExample">示例题干（可选）</label><textarea id="rbExtExample" maxlength="2000" placeholder="可以放一道代表题"></textarea></div>
        <div class="field"><label for="rbExtAnswer">参考答案（可选）</label><textarea id="rbExtAnswer" maxlength="2000" placeholder="用于约束模型的参考答案"></textarea></div>
        <p class="rb-note">这一模式由模型生成题目并评分，不计算信息增益。题目、参考答案和评分要点需要核对。</p>
        <div class="rb-actions"><button class="btn primary" id="rbGenerate" type="submit">生成题型草案</button>
          <button class="btn ghost modal-close" type="button">取消</button></div>
        <p class="rb-error" role="alert"></p>
      </form>
    </div>`);
  const form = $('#rbExtendForm');
  const button = $('#rbGenerate', form);
  form.onsubmit = async e => {
    e.preventDefault();
    if (button.disabled) return;
    const error = $('.rb-error', form);
    error.textContent = '';
    const body = {
      subject: $('#rbExtSubject', form).value.trim(),
      topic: $('#rbExtName', form).value.trim(),
      example: $('#rbExtExample', form).value.trim(),
      answer: $('#rbExtAnswer', form).value.trim(),
    };
    if (!body.subject || !body.topic) {
      error.textContent = '请填写学科和题型名称。';
      return;
    }
    button.disabled = true;
    button.textContent = '生成中…';
    try {
      const result = await api('/api/rubrics/propose', {method: 'POST', body});
      if ($('#rbExtendForm') && root.isConnected) rbExtendPreview(root, data, result);
    } catch (err) {
      error.textContent = err.message;
      button.disabled = false;
      button.textContent = '生成题型草案';
    }
  };
}

function rbGuide(stage, question, guide) {
  return `<section class="rb-guide"><h3>${esc(RB_STAGE[stage])}</h3>
    <p>${esc(question)}</p><p><b>参考答案</b>　${esc(guide.reference_answer)}</p>
    <b>评分要点</b><ol>${guide.rubric.map(x=>`<li>${esc(x)}</li>`).join('')}</ol></section>`;
}

function rbExtendPreview(root, data, result) {
  const s = result.spec;
  openModal(`${modalHead('确认文本题型草案', `${s.subject} · ${s.name}`)}
    <div class="modal-body rb-spec">
      <p class="rb-note">${esc(result.note)}</p>
      ${rbGuide('initial',s.question,s)}
      ${rbGuide('contrast',s.contrast,s.contrast_guide)}
      ${rbGuide('transfer',s.transfer,s.transfer_guide)}
      <section><h3>常见误解</h3><ul>${s.misconceptions.map(x => `<li><b>${esc(x.name)}</b>：${esc(x.description)}</li>`).join('')}</ul></section>
      <div class="rb-actions"><button class="btn primary" id="rbConfirm" type="button">确认加入</button>
        <button class="btn ghost" id="rbBack" type="button">返回修改</button>
        <button class="btn ghost modal-close" type="button">取消</button></div>
      <p class="rb-error" role="alert"></p>
    </div>`);
  const error = $('.rb-error', $('#modalRoot'));
  const button = $('#rbConfirm');
  button.onclick = async () => {
    if (button.disabled) return;
    error.textContent = '';
    button.disabled = true;
    button.textContent = '保存中…';
    try {
      const saved = await api('/api/rubrics', {method: 'POST', body: {spec: s}});
      closeModal();
      toast('文本题型已加入：' + saved.name);
      const catalog = await api('/api/rubrics');
      if (root.isConnected) rbHome(root, catalog);
    } catch (err) {
      error.textContent = err.message;
      button.disabled = false;
      button.textContent = '确认加入';
    }
  };
  $('#rbBack').onclick = () => rbOpenExtend(root, data);
}

function rbRun(root, d) {
  root.innerHTML = `<div class="rb-run">
    <div class="rb-head"><div><h2>${esc(d.name)}</h2><p class="rb-note">${esc(d.subject)} · ${esc(d.note)}</p></div>
      <a class="btn ghost sm" href="#/rubrics">所有文本题型</a></div>
    <div class="rb-grid">
      <div class="card rb-main">
        ${d.question ? `<section class="rb-question-card"><h3>${esc(d.phase === 'contrast' ? '对照题' : '迁移题')}</h3>
          <div class="rb-question">${esc(d.question)}</div>
          <form id="rbAnswerForm" class="form">
            <div class="field"><label for="rbAnswer">你的答案</label><textarea id="rbAnswer" maxlength="2000" required></textarea></div>
            <div class="rb-actions"><button class="btn primary" type="submit">提交评分</button></div>
            <p class="rb-error" role="alert"></p>
          </form></section>` : `<section class="rb-question-card"><h3>本轮已完成</h3>
          <p class="rb-note">下面是参考答案和评分要点，请对照模型评分自行核对。</p>
          ${d.guides.map(g=>rbGuide(g.stage,g.question,g)).join('')}
          <h3>常见误解</h3><ul>${(d.misconceptions || []).map(x => `<li><b>${esc(x.name)}</b>：${esc(x.description)}</li>`).join('')}</ul>
          <div class="rb-actions"><a class="btn primary sm" href="#/rubrics">重新选择</a></div></section>`}
      </div>
      <aside class="card rb-aside"><h3>本次记录</h3>${rbHistory(d.history)}</aside>
    </div>
  </div>`;
  const form = $('#rbAnswerForm', root);
  if (form) {
    const button = $('button', form);
    form.onsubmit = async e => {
      e.preventDefault();
      const answer = $('#rbAnswer', form).value.trim();
      if (!answer) return;
      button.disabled = true;
      button.textContent = '评分中…';
      try {
        const result = await api('/api/rubrics/' + d.id, {method: 'POST', body: {revision: d.revision, answer}});
        rbRun(root, result);
      } catch (err) {
        $('.rb-error', form).textContent = err.message;
        button.disabled = false;
        button.textContent = '提交评分';
      }
    };
  }
}

async function renderRubrics(view) {
  view.innerHTML = '<section id="rubrics">' + loading() + '</section>';
  const root = $('#rubrics', view);
  const key = location.hash.split('/')[2] || '';
  try {
    if (/^[0-9a-f]{32}$/.test(key)) {
      const d = await api('/api/rubrics/' + key);
      if (root.isConnected) rbRun(root, d);
      return;
    }
    const catalog = await api('/api/rubrics');
    if (root.isConnected) rbHome(root, catalog);
  } catch (err) {
    if (root.isConnected) root.innerHTML = empty(esc(err.message));
  }
}
