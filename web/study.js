'use strict';

// 课程知识点与课程资料页；题目统一保存在题库中。
const Study = (() => {
  const state = { subject: '', tab: 'matrix', focus: '', scope: 'all' };
  const get = (subject, path = '', params = {}) =>
    api('/api/study' + path + '?' + new URLSearchParams({ subject, ...params }));
  const post = (subject, path, fields) =>
    api('/api/study/' + path, { method: 'POST', body: { subject, ...fields } });
  const label = n => n.mastery == null ? '暂无记录' : pct(n.mastery);
  const btn = (action, title, value = '', style = 'ghost sm') =>
    `<button type="button" class="btn ${style}" data-study="${action}" data-value="${esc(value)}">${esc(title)}</button>`;
  const opts = (list, selected) => list.map(n =>
    `<option value="${esc(n.id)}" ${n.id === selected ? 'selected' : ''}>${esc(n.name)}</option>`).join('');
  const menu = (action, items, active) => `<div class="seg st-menu">${items.map(([value, name]) =>
    `<button type="button" data-study="${action}" data-value="${esc(value)}" class="${active === value ? 'on' : ''}" aria-pressed="${active === value}">${esc(name)}</button>`).join('')}</div>`;
  const fileData = file => new Promise((resolve, reject) => {
    if (!file || file.size > 16 * 1024 * 1024) return reject(Error('请选择不超过 16 MB 的文件'));
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(Error('文件读取失败'));
    reader.readAsDataURL(file);
  });
  const group = (list, key) => {
    const groups = new Map();
    list.forEach(item => {
      const name = key(item);
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push(item);
    });
    return Array.from(groups);
  };

  function go(subject, tab, focus = '') {
    closeModal();
    Object.assign(state, { subject, tab, focus, scope: 'all' });
    if (location.hash === '#/study') route();
    else location.hash = '#/study';
  }

  let generation = 0;
  async function render(view) {
    const stamp = ++generation;
    if (!App.state) await loadState();
    const { subjects, exams, study_counts: counts } = App.state;
    const first = exams?.[0]?.subject || App.state.courses?.[0]?.subject || counts?.[0]?.subject || App.reviewSubject || subjects[0];
    const subject = subjects.includes(state.subject) ? state.subject : first;
    const data = await get(subject);
    if (App.page !== 'study' || stamp !== generation) return;
    state.subject = subject;
    const topics = new Map(data.topics.map(n => [n.id, n]));
    const questions = data.questions || [];
    const byTopic = new Map();
    questions.forEach(q => q.topics.forEach(k => {
      if (!byTopic.has(k)) byTopic.set(k, []);
      byTopic.get(k).push(q);
    }));
    const focus = topics.get(state.focus);
    view.innerHTML = `<div class="st-page">
      <div class="st-toolbar">
        <select class="st-input" aria-label="学科" id="stSubject">${opts(subjects.map(s => ({id:s, name:s})), subject)}</select>
        <div class="st-tools">${btn('exam', data.goal ? '调整考试计划' : '设置考试计划')}
          <a class="btn ghost sm" href="#/graph" data-nav="graph" data-kp="${esc(focus?.id || data.topics[0]?.id || '')}">全科图谱</a>
        </div>
      </div>
      <nav class="st-tabs" aria-label="学习分析">
        ${[['matrix','知识点掌握情况'],['files','课程资料']].map(([k,v]) =>
          `<button type="button" data-study="tab" data-value="${k}" aria-pressed="${k===state.tab}">${v}</button>`).join('')}
      </nav>
      <div id="stMain"></div>
    </div>`;
    const host = $('#stMain', view);
    $('#stSubject', view).onchange = e => go(e.target.value, state.tab);
    function jump(k) {
      if (state.tab !== 'matrix') return go(subject, 'matrix', k);
      const next = topics.get(k);
      if (!next) return;
      const nodes = $$('.st-point',host);
      state.focus = k;
      if (nodes.some(b => b.dataset.value === k)) {
        nodes.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.value === k)));
        detail(next);
      } else {
        state.scope = 'all';
        goMatrix();
      }
      if (window.matchMedia('(max-width:1120px)').matches) {
        $('#stDetail',host).scrollIntoView({block:'start'});
      }
    }
    // 事件只绑定到本次渲染的容器，切换页面时旧处理器一起释放。
    $('.st-page', view).onclick = async e => {
      const b = e.target.closest('[data-study]');
      if (!b || b.disabled) return;
      const v = b.dataset.value;
      try {
        switch (b.dataset.study) {
          case 'tab': if (v !== state.tab) go(subject, v); break;
          case 'focus': jump(v); break;
          case 'scope': state.scope = v; goMatrix(); break;
          case 'exam': await exam(subject, data); break;
          case 'question': await openQuestion(v); break;
          case 'coursePractice': {
            const q = questions.find(item => item.qid === v);
            if (q) await start(subject, {...q, kp: q.topics.includes(state.focus) ? state.focus : q.kp});
            break;
          }
          case 'sources': go(subject, 'files', v); break;
          case 'materials': go(subject, 'files'); break;
        }
      } catch (err) { toast(err.message, 'err'); }
    };

    function goMatrix() {
      const rows = data.topics.filter(n => state.scope === 'all' ||
        (n.mastery != null && n.mastery < data.gate));
      const active = rows.find(n => n.id === state.focus) ||
        [...rows].sort((a,b) => (a.mastery??2)-(b.mastery??2))[0];
      host.innerHTML = `<div class="st-toolbar">
        <h3>${rows.length} 个知识点</h3>
        ${menu('scope', [['all','全部'],['weak','低于达标线']],state.scope)}
      </div>
      <div class="st-layout">
        <section class="st-sheet st-matrix">
          <div class="st-columns st-thead"><span>章节 / 知识点</span><span>掌握度</span><span>题目</span><span>最近复习</span></div>
          ${group(rows,n=>n.chapter).map(([name,items]) => `<div class="st-chapter">${esc(name)}</div>
            ${items.map(n=>`<button class="st-columns st-point" type="button" data-study="focus" data-value="${esc(n.id)}" aria-pressed="${n===active}">
              <span>${esc(n.name)}</span><span>${label(n)}${n.mastery==null?'':meter(n.mastery)}</span>
              <span>${byTopic.get(n.id)?.length || 0}</span><span>${n.last ? esc(n.last.slice(5,10)) : '—'}</span></button>`).join('')}`).join('') || empty('没有符合条件的知识点')}
        </section>
        <aside id="stDetail" aria-live="polite" class="st-sheet st-detail"></aside>
      </div>`;
      if (active) detail(active);
      else $('#stDetail', host).hidden = true;
    }

    function detail(n) {
      state.focus = n.id;
      $('[data-nav="graph"]',view).dataset.kp = n.id;
      const area = $('#stDetail', host);
      const related = byTopic.get(n.id) || [];
      const pre = topics.get(n.path[0]);
      const next = related.find(q => q.ready && q.grade == null) || related.find(q => q.ready);
      const path = n.path.map(id => topics.get(id)).filter(Boolean);
      area.innerHTML = `<div class="st-toolbar"><h3>${esc(n.name)}</h3><span class="st-status">${label(n)}</span></div>
        <p>${esc(n.description)}</p>
        ${path.length > 1 ? `<section><h4>建议复习顺序</h4>
          <div class="st-path">${path.map((p,i)=>btn('focus', (i+1)+'  '+p.name, p.id)).join('<span>→</span>')}</div>
          <p>${esc(pre.name)}掌握度 ${label(pre)}，低于达标线 ${pct(data.gate)}。</p></section>` : ''}
        <div class="st-tools">
          ${next ? btn('coursePractice','练习原题',next.qid,'primary') : ''}
          ${btn('sources','查看相关课件',n.id)}
        </div>
        <section><h4>相关题目 · ${related.length} 道</h4>
          ${related.map(e=>`<button class="st-jump" type="button" data-study="question" data-value="${esc(e.qid)}">
            <span>${esc(e.qid)} · ${esc(e.chapter)}${e.number?' · 第 '+e.number+' 题':''}</span>${esc(e.title)}</button>`).join('') || '<p>暂无关联题目</p>'}
        </section>
        ${n.prereqs.length ? `<section><h4>直接先修知识</h4><div class="st-tools">${n.prereqs.map(id=>btn('focus', topics.get(id).name,id)).join('')}</div></section>` : ''}
        <section><h4>最近复习</h4>${n.history.map(h=>`<div class="st-history"><span>${esc(h.ts.slice(0,10))}</span>
          <span>${esc(h.question_id)}</span><span>${['','遗忘','困难','良好','轻松'][h.grade] || '已复习'}</span></div>`).join('') || '<p>暂无复习记录</p>'}</section>`;
    }
    if (state.tab === 'files') await materials(host, subject, focus);
    else goMatrix();
  }


  function sourceHTML(pages, openFirst = false) {
    return pages.map((p,i) => `<details class="st-source" data-source="${i}"${openFirst && i === 0 ? ' open' : ''}>
      <summary><b>${esc(p.name)} · 第 ${p.seq} ${esc(p.unit)}</b><span>${esc(p.snippet)}</span></summary>
      <div class="st-page-text"></div>
    </details>`).join('');
  }

  function bindSources(host, subject, pages) {
    $$('details[data-source]',host).forEach(d=>{
      const load = async()=>{
        const box = $('.st-page-text',d);
        if (!d.open || box.textContent) return;
        const page = pages[Number(d.dataset.source)];
        box.textContent = '正在读取原文…';
        try {
          const data = await get(subject,'/pages',{doc:page.doc_id,seq:page.seq});
          box.textContent = data.pages[0]?.content || '资料已删除';
        } catch (err) { box.textContent = err.message; }
      };
      d.ontoggle = load;
      if (d.open) load();
    });
  }

  async function materials(host, subject, focus) {
    const { documents } = await get(subject,'/materials');
    const hasModel = Boolean(App.state?.llm?.enabled);
    const topicButton=(t,d,i)=>`<button class="st-topic" type="button" data-doc="${i}" data-topic="${esc(t.name)}" title="${esc([t.description || '', t.verified===false ? '待确认：' + (t.pending_reason || '缺少原文依据') : (t.confidence != null ? '置信度 ' + Math.round(t.confidence * 100) + '%' : ''), t.evidence ? '原文依据：' + t.evidence : ''].filter(Boolean).join(' · '))}">
      <span>${esc(t.name)}${t.verified===false?' · 待确认':''}</span><small>${t.verified===false ? esc(t.pending_reason || '缺少原文依据') : (t.pages?.length ? '第 '+t.pages.join('、')+' '+esc(d.unit) : '文字位置待核对')} · ${esc(t.engine || '知识点')}${t.verified!==false && t.confidence != null ? ' · '+Math.round(t.confidence*100)+'%' : ''}</small>
    </button>`;
    const topicLists=(d,i)=>{
      const verified=(d.topics||[]).filter(t=>t.verified!==false);
      const pending=(d.topics||[]).filter(t=>t.verified===false);
      return `${verified.length ? `<div class="st-topic-list">${verified.map(t=>topicButton(t,d,i)).join('')}</div>` : ''}
        ${pending.length ? `<div class="st-topic-list st-pending"><div class="tiny muted">待确认（${pending.length}）：无原文依据或页码无法核对</div>${pending.map(t=>topicButton(t,d,i)).join('')}</div>` : ''}`;
    };
    host.innerHTML = `<div class="st-toolbar">
      <h3>${esc(subject)} · ${documents.length} 份资料</h3>
      <div class="st-tools">
        <span class="tiny muted" title="点击单份资料的“提取知识点”按钮">${hasModel?'模型提取知识点已启用':'未配置模型，使用本地知识点匹配'}</span>
        <input type="file" id="stFile" hidden accept=".pdf,.pptx,.docx,.txt,.md">
        <button class="btn primary" type="button" id="stUpload">导入资料</button>
      </div>
    </div>
    <div class="st-layout st-files">
      <section class="st-sheet st-detail">
        <form id="stSearch" class="st-tools">
          <input class="st-input" type="search" maxlength="200" aria-label="搜索课件" placeholder="输入课件中的关键词" value="${esc(focus?.name||'')}">
          <button class="btn ghost">搜索</button>
        </form>
        <div id="stHits" aria-live="polite"></div>
      </section>
      <section class="st-sheet st-detail"><h3>本地资料</h3>
        <p>支持 PPTX、PDF、DOCX、TXT 和 MD，单个文件不超过 16 MB。点击“提取知识点”会按需把课件原文交给已配置的模型；未配置模型时只匹配本科目已有知识点。</p>
        ${documents.map((d,i)=>`<div class="st-doc">
          <div class="st-doc-head">
            <button class="st-jump" type="button" data-doc="${i}">${esc(d.name)}<span>已提取 ${d.indexed} / ${d.total} ${esc(d.unit)}</span></button>
            <div class="st-tools">
              <button class="btn ghost sm" type="button" data-analyze="${i}">${d.topics?.some(t=>t.verified!==false) || d.analysis?.partial ? (d.analysis?.partial?'继续提取':'重新提取') : '提取知识点'}</button>
              <button class="btn ghost sm" type="button" data-remove="${i}">移除</button>
            </div>
          </div>
          ${d.analysis ? `<div class="tiny muted">已分析 ${d.analysis.covered_count} / ${d.analysis.total_pages} ${esc(d.unit)}${d.analysis.partial?'（未完成，可继续）':'（全部）'}</div>` : ''}
          ${topicLists(d,i)}
        </div>`).join('')}
      </section></div>`;
    const input = $('#stSearch input',host);
    const hits = $('#stHits',host);
    let serial=0;
    async function query(args, searchTerm = '') {
      const ticket=++serial;
      hits.innerHTML = loading('检索中…');
      try {
        const {pages,count} = await get(subject,'/pages',args);
        if (ticket!==serial) return;
        hits.innerHTML = pages.length ? `<p>${count>pages.length?'共 '+count+' 处，显示前 '+pages.length+' 处':'共 '+pages.length+' 处'}</p>` + sourceHTML(pages, !!args.seq)
          + (searchTerm ? `<p class="tiny muted">当前显示已核对原文，<button type="button" class="btn ghost sm" id="stSearchAll">在全科中搜索“${esc(searchTerm)}”</button></p>` : '')
          : empty(documents.length ? '未找到相关原文，请尝试其他关键词' : '请导入这门课的课件或笔记');
        bindSources(hits, subject, pages);
        const all=$('#stSearchAll',hits);
        if(all) all.onclick=()=>{ input.value=searchTerm; query({q:searchTerm}); };
      } catch (err) { if (ticket===serial) hits.textContent=err.message; }
    }
    $('#stSearch',host).onsubmit=e=>{
      e.preventDefault();
      const q=input.value.trim();
      query(q && q===focus?.name?{kp:focus.id}:{q});
    };
    $$('[data-doc]',host).forEach(b=>b.onclick=()=>{
      input.value='';
      query({doc:documents[b.dataset.doc].id});
    });
    $$('[data-topic]',host).forEach(b=>b.onclick=()=>{
      const name=b.dataset.topic;
      input.value=name;
      const source=documents[b.dataset.doc];
      const topic=source?.topics?.find(t=>t.name===name);
      if(topic?.pages?.length){
        query({doc:source.id,seq:topic.pages[0]}, name);
      }else{
        query({q:name}, name);
      }
    });
    $$('[data-analyze]',host).forEach(b=>b.onclick=async()=>{
      const d=documents[b.dataset.analyze];
      b.disabled=true; b.textContent='提取中…';
      try {
        const result=await post(subject,'materials/analyze',{doc:d.id});
        App.graph = null;
        App.state = null;
        await loadState();
        toast(result.partial
          ? `已提取 ${result.points.length} 个知识点（${result.engine}），已覆盖 ${result.covered_pages?.length || 0}/${result.total_pages} ${d.unit}，可继续提取`
          : `已提取 ${result.points.length} 个知识点（${result.engine}）`);
        if(host.isConnected) await materials(host,subject,focus);
        else toast('资料已刷新','ok');
      } catch(err){
        toast(err.message,'err');
        b.disabled=false; b.textContent='提取知识点';
      }
    });
    $$('[data-remove]',host).forEach(b=>b.onclick=async()=>{
      const d=documents[b.dataset.remove];
      if (!confirm('从本学科移除《'+d.name+'》的本地索引和文字？')) return;
      b.disabled=true;
      try {
        await post(subject,'remove',{doc:d.id});
        App.graph = null;
        App.state = null;
        await loadState();
        toast('已移除资料');
        if(host.isConnected) await materials(host,subject,focus);
      } catch(err){toast(err.message,'err');b.disabled=false;}
    });
    const file=$('#stFile',host), upload=$('#stUpload',host);
    upload.onclick=()=>file.click();
    file.onchange=async()=>{
      if (!file.files.length) return;
      const doc=file.files[0];
      upload.disabled=true;
      upload.textContent='正在解析…';
      try {
        const result=await post(subject,'materials',{name:doc.name, data:await fileData(doc)});
        toast(result.duplicate?'该文件已导入':'已提取 '+result.indexed+' 页或段文字');
        if(host.isConnected) await materials(host,subject,focus);
      } catch(err){toast(err.message,'err');}
      finally{upload.disabled=false;upload.textContent='导入资料';file.value='';}
    };
    if (focus) await query({kp:focus.id});
    else if (documents.length) await query({doc:documents[0].id});
    else hits.innerHTML=empty('导入课件后，可以在知识点和题目详情中查看相关原文。');
  }

  async function start(subject, err) {
    const task=await get(subject,'/task',{qid:err.qid,kp:err.kp});
    openTask(task);
  }

  async function exam(subject, info) {
    const data=info||await get(subject);
    const goal=data.goal;
    const sizes=new Map(group(data.questions || [], q=>q.chapter).map(([name,rows])=>[name,rows.length]));
    const chapters=[...new Set([...(data.papers||[]), ...sizes.keys(), ...data.topics.map(n=>n.chapter)])];
    openModal(`${modalHead('考试计划',subject+' · 本科目每天的时间预算')}
      <form class="modal-body form st-edit">
        <div class="st-split">
          <div class="field"><label for="stDate">考试日期</label>
            <input class="st-input" id="stDate" type="date" min="${todayStr()}" required value="${esc(goal && goal.days>=0 ? goal.deadline : '')}"></div>
          <div class="field"><label for="stMinutes">每天可用时间（分钟）</label>
            <input id="stMinutes" type="number" min="10" max="480" required value="${goal?.minutes||30}"></div>
        </div>
        <fieldset class="st-chapters"><legend>考试范围（章节或试卷）</legend>
          ${chapters.map(c=>`<label><input type="checkbox" value="${esc(c)}" ${!goal?.chapters.length||goal.chapters.includes(c)?'checked':''}>${esc(c)}（${sizes.get(c)||0} 题）</label>`).join('')}
        </fieldset>
        <p>考前按所选章节安排课程题目，已完成的题目保留并计入当天用时。考试结束后恢复日常计划。</p>
        <div class="st-tools"><button type="submit" class="btn primary">保存并查看计划</button>
          ${goal ? btn('cancel','恢复日常计划') : ''}</div>
      </form>`);
    const form=$('.st-edit');
    async function save(fields){
      try {
        await post(subject,'exam',fields);
        App.reviewSubject=subject;
        App.state=null;
        closeModal();
        if(location.hash==='#/review')await route();
        else location.hash='#/review';
      }catch(err){toast(err.message,'err');}
    }
    form.onsubmit=e=>{
      e.preventDefault();
      const selected=$$('.st-chapters input:checked',form).map(b=>b.value);
      if(!selected.length){toast('至少选择一章','err');return;}
      save({minutes:Number($('#stMinutes').value),deadline:$('#stDate').value,
        chapters:selected.length===chapters.length?[]:selected});
    };
    const cancel=$('[data-study="cancel"]',form);
    if(cancel)cancel.onclick=()=>save({remove:true});
  }

  function examHeader(plan) {
    const g=plan.exam;
    const left=Math.max(0,plan.minutes-plan.done_minutes);
    const c=plan.coverage;
    const coverage=c?`<details class="st-coverage" open>
      <summary>本次考试覆盖清单 · 尚未练习 ${c.unpracticed_count} 道 / ${c.unpracticed_points} 分${c.needs_count?` · 需巩固 ${c.needs_count} 道 / ${c.needs_points} 分`:''}</summary>
      ${c.papers.filter(p=>p.unpracticed.length||p.needs.length).map(p=>`<details class="st-coverage-paper" open>
        <summary>${esc(p.paper)} · 未练 ${p.unpracticed.length} 道 / ${p.unpracticed_points} 分 · 需巩固 ${p.needs.length} 道 / ${p.needs_points} 分</summary>
        ${[...p.unpracticed,...p.needs].map(q=>`<button type="button" class="coverage-q" data-coverage-qid="${esc(q.qid)}">
          <span><b>${q.number}. ${esc(q.title || q.stem.slice(0,50))}</b><small>${q.status==='unpracticed'?'尚未练习':'需巩固'}${q.missing?' · 缺答案':''}</small></span>
          <span>${q.points} 分</span></button>`).join('')}
      </details>`).join('')||'<p class="tiny muted">当前考试范围内没有待练或需巩固的课程题。</p>'}
    </details>`:'';
    return `<div class="st-exam">
      <div><h3>${g ? (g.days?'距考试 '+g.days+' 天':'今天考试') : '考前复习'}</h3>
      <p>${g ? esc(g.deadline)+' · 每天 '+g.minutes+' 分钟 · '+esc(g.chapters.join('、')||'全部章节') :
        '按考试范围和每天可用时间安排课程题目。'}</p>
      ${g?`<p>今天还需 ${left} 分钟${g.unscheduled ? '，其余题目约需 '+g.unscheduled+' 分钟' : ''}。${g.shortage?'预计还差 '+g.shortage+' 分钟，可调整时间或范围。':''}
        ${g.missing?'另有 '+g.missing+' 道题缺少答案。':''}</p>`:''}</div>
      <div class="st-tools">${btn('exam',g?'调整计划':'设置考试计划')}${btn('groups','课程练习')}</div>
      ${coverage}
    </div>`;
  }

  async function openCoverageQuestion(subject, qid) {
    const q=await api('/api/questions/'+encodeURIComponent(qid));
    const d=q.paper_item || {};
    openModal(`${modalHead('课件出处 · '+q.id, `${q.subject} · ${d.paper || '课程题目'}`)}
      <div class="modal-body">
        <p class="tiny muted">出处：${esc(d.source || '题库未记录课件文件名')}${d.page ? ` · 第 ${d.page} 页` : ''}</p>
        <div class="task-stem">${Courses.prompt(q)}</div>
        <div class="divider"></div>
        <button class="btn primary" type="button" id="coveragePractice">回到原题作答</button>
      </div>`);
    $('#coveragePractice').onclick=async()=>{
      try {
        const params=new URLSearchParams({subject, qid:q.id, kp:q.kp_primary});
        const task=await api('/api/study/task?'+params);
        closeModal();
        openTask(task);
      } catch(e){toast(e.message,'err');}
    };
  }

  function bindReview(view, subject){
    $('.st-exam [data-study="exam"]',view).onclick=()=>exam(subject).catch(e=>toast(e.message,'err'));
    $('.st-exam [data-study="groups"]',view).onclick=()=>Courses.navigate(subject);
    $$('[data-coverage-qid]',view).forEach(b=>b.onclick=()=>openCoverageQuestion(subject,b.dataset.coverageQid)
      .catch(e=>toast(e.message,'err')));
  }

  function bindHome(view,s) {
    $$('[data-today]',view).forEach(b=>b.onclick=async()=>{
      const t=s.due_preview[Number(b.dataset.today)];
      App.reviewSubject=t.subject;
      openTask(t);
    });
  }
  return { render, go, exam, examHeader, bindReview, bindHome };
})();
