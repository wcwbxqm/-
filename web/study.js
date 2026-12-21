'use strict';

// 个人复习页沿用现有登录态、弹窗、路由及自评流程。
const Study = (() => {
  const state = { subject: '', tab: 'matrix', mode: 'skill', focus: '', scope: 'all' };
  const get = (subject, path = '', params = {}) =>
    api('/api/study' + path + '?' + new URLSearchParams({ subject, ...params }));
  const post = (subject, path, fields) =>
    api('/api/study/' + path, { method: 'POST', body: { subject, ...fields } });
  const label = n => n.mastery == null ? (n.errors ? '待复习' : '暂无记录') : pct(n.mastery);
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
    const errors = data.errors;
    const questions = data.questions || [];
    const byTopic = new Map();
    questions.forEach(q => q.topics.forEach(k => {
      if (!byTopic.has(k)) byTopic.set(k, []);
      byTopic.get(k).push(q);
    }));
    const keys = new Set(errors.map(e => e.qid));
    const recordIndex = new Map(errors.map((e,i)=>[e,i]));
    const focus = topics.get(state.focus);
    view.innerHTML = `<div class="st-page">
      <div class="st-toolbar">
        <select class="st-input" aria-label="学科" id="stSubject">${opts(subjects.map(s => ({id:s, name:s})), subject)}</select>
        <div class="st-tools">${btn('exam', data.goal ? '调整考试计划' : '设置考试计划')}
          <a class="btn ghost sm" href="#/graph" data-nav="graph" data-kp="${esc(focus?.id || data.topics[0]?.id || '')}">全科图谱</a>
        </div>
      </div>
      <nav class="st-tabs" aria-label="学习分析">
        ${[['matrix','知识点掌握情况'],['groups','错题归纳'],['files','课程资料']].map(([k,v]) =>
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
          case 'mode': state.mode = v; showGroups(); break;
          case 'exam': await exam(subject, data); break;
          case 'question': await openQuestion(v); break;
          case 'coursePractice': {
            const q = questions.find(item => item.qid === v);
            if (q) await start(subject, {...q, kp: q.topics.includes(state.focus) ? state.focus : q.kp});
            break;
          }
          case 'toggle': {
            const cards = $$('details.st-error', b.closest('.st-group'));
            const open = !cards.every(d => d.open);
            cards.forEach(d => { d.open = open; });
            b.textContent = open ? '收起解析' : '对比解析';
            break;
          }
          case 'practice': await start(subject, errors[Number(v)]); break;
          case 'notes': {
            const record = errors[Number(v)];
            await edit(record.qid, null, record.part);
            break;
          }
          case 'sources': go(subject, 'files', v); break;
          case 'materials': go(subject, 'files'); break;
        }
      } catch (err) { toast(err.message, 'err'); }
    };

    function goMatrix() {
      const rows = data.topics.filter(n => state.scope === 'all' ||
        (state.scope === 'errors' ? n.errors : n.mastery != null && n.mastery < data.gate));
      const active = rows.find(n => n.id === state.focus) ||
        [...rows].sort((a,b) => b.errors-a.errors || b.misses-a.misses || (a.mastery??2)-(b.mastery??2))[0];
      host.innerHTML = `<div class="st-toolbar">
        <h3>${rows.length} 个知识点</h3>
        ${menu('scope', [['all','全部'],['errors','有错题'],['weak','低于达标线']],state.scope)}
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
      const first = errors.find(e => e.kp === pre?.id && e.answer?.trim()) ||
        errors.find(e => e.kp === n.id && e.answer?.trim());
      const next = related.find(q => q.ready && q.grade == null) || related.find(q => q.ready);
      const path = n.path.map(id => topics.get(id)).filter(Boolean);
      area.innerHTML = `<div class="st-toolbar"><h3>${esc(n.name)}</h3><span class="st-status">${label(n)}</span></div>
        <p>${esc(n.description)}</p>
        ${path.length > 1 ? `<section><h4>建议复习顺序</h4>
          <div class="st-path">${path.map((p,i)=>btn('focus', (i+1)+'  '+p.name, p.id)).join('<span>→</span>')}</div>
          <p>${esc(pre.name)}掌握度 ${label(pre)}，低于达标线 ${pct(data.gate)}。${pre.errors ? '有 '+pre.errors+' 道相关错题。' : '最近复习时出现遗忘。'}</p></section>` : ''}
        <div class="st-tools">
          ${first ? btn('practice', first.kp!==n.id?'先练前置错题':'重做错题',recordIndex.get(first),'primary') : next ? btn('coursePractice','练习原题',next.qid,'primary') : ''}
          ${btn('sources','查看相关课件',n.id)}
        </div>
        <section><h4>相关题目 · ${related.length} 道</h4>
          ${related.map(e=>`<button class="st-jump" type="button" data-study="question" data-value="${esc(e.qid)}">
            <span>${esc(e.qid)} · ${esc(e.chapter)}${e.number?' · 第 '+e.number+' 题':''}</span>${esc(e.title)}</button>`).join('') || '<p>暂无个人题目</p>'}
        </section>
        ${n.prereqs.length ? `<section><h4>直接先修知识</h4><div class="st-tools">${n.prereqs.map(id=>btn('focus', topics.get(id).name,id)).join('')}</div></section>` : ''}
        <section><h4>最近复习</h4>${n.history.map(h=>`<div class="st-history"><span>${esc(h.ts.slice(0,10))}</span>
          <span>${esc(h.question_id)}</span><span>${['','遗忘','困难','良好','轻松'][h.grade] || '已复习'}</span></div>`).join('') || '<p>暂无复习记录</p>'}</section>`;
    }
    function showGroups() {
      const groups = group(errors,e=>state.mode === 'skill' ? e.kp : e.chapter)
        .sort((a,b) => new Set(b[1].map(x=>x.qid)).size - new Set(a[1].map(x=>x.qid)).size);
      host.innerHTML = `<div class="st-toolbar"><h3>${keys.size} 道个人错题 · ${errors.length} 处记录</h3>
        ${menu('mode',[['skill','按共同考点'],['chapter','按章节']],state.mode)}</div>
        ${groups.map(([key,items])=>{
          const skill = state.mode==='skill';
          const chapters = new Set(items.map(e=>e.chapter));
          return `<section class="st-sheet st-group"><div class="st-toolbar">
            <h3>${esc(skill?topics.get(key).name:key)} <span class="st-sub">${new Set(items.map(e=>e.qid)).size} 题${chapters.size>1?' · 跨 '+chapters.size+' 章':''}</span></h3>
            <div class="st-tools">${skill?btn('focus','复习路径',key):''}${btn('toggle','对比解析')}</div></div>
            ${items.map(e=>`<details class="st-error"><summary><span>${esc(e.qid)} · ${esc(e.part)}</span>
              <span class="st-line">${esc(e.stem)}</span><span>${esc(skill?e.chapter:e.name)}</span></summary>
              <div class="st-answer">
                <p>${esc(e.stem)}</p>
                ${!e.confirmed && e.error_cause ? `<div><b>错因说明</b>${esc(e.error_cause)}</div>` : ''}
                ${e.work ? `<div><b>原作答</b>${esc(e.work)}</div>` : ''}
                ${e.correction ? `<div><b>我的订正</b>${esc(e.correction)}</div>` : ''}
                <div><b>参考答案</b>${esc(e.answer || '待补答案')}</div>
                ${e.analysis ? `<div><b>参考解析</b>${esc(e.analysis)}</div>` : ''}
                <div class="st-tools">${e.answer?.trim()?btn('practice','重做原题',recordIndex.get(e),'primary sm'):''}
                  ${btn('notes','记录与订正',recordIndex.get(e))}${btn('question','题目详情',e.qid)}${btn('sources','查课件',e.kp)}</div>
              </div></details>`).join('')}</section>`;
        }).join('') || `<section class="st-sheet st-detail"><h3>还没有个人错题</h3><p>可在题库打开一道题，点击“记录错问”，或直接录入自己的错题。</p>
           <div class="st-tools"><a class="btn primary" href="#/capture">录入题目</a><a class="btn ghost" href="#/questions">打开题库</a></div></section>`}`;
    }
    if (state.tab === 'groups') showGroups();
    else if (state.tab === 'files') await materials(host, subject, focus);
    else goMatrix();
  }


  function sourceHTML(pages) {
    return pages.map((p,i) => `<details class="st-source" data-source="${i}">
      <summary><b>${esc(p.name)} · 第 ${p.seq} ${esc(p.unit)}</b><span>${esc(p.snippet)}</span></summary>
      <div class="st-page-text"></div>
    </details>`).join('');
  }

  function bindSources(host, subject, pages) {
    $$('details[data-source]',host).forEach(d=>d.ontoggle=async()=>{
      const box = $('.st-page-text',d);
      if (!d.open || box.textContent) return;
      const page = pages[Number(d.dataset.source)];
      box.textContent = '正在读取原文…';
      try {
        const data = await get(subject,'/pages',{doc:page.doc_id,seq:page.seq});
        box.textContent = data.pages[0]?.content || '资料已删除';
      } catch (err) { box.textContent = err.message; }
    });
  }

  async function materials(host, subject, focus) {
    const { documents } = await get(subject,'/materials');
    host.innerHTML = `<div class="st-toolbar">
      <h3>${esc(subject)} · ${documents.length} 份资料</h3>
      <input type="file" id="stFile" hidden accept=".pdf,.pptx,.docx,.txt,.md">
      <button class="btn primary" type="button" id="stUpload">导入资料</button>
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
        <p>支持 PPTX、PDF、DOCX、TXT 和 MD。仅保存文字和页码，单个文件不超过 16 MB。</p>
        ${documents.map((d,i)=>`<div class="st-doc">
          <button class="st-jump" type="button" data-doc="${i}">${esc(d.name)}<span>已提取 ${d.indexed} / ${d.total} ${esc(d.unit)}</span></button>
          <button class="btn ghost sm" type="button" data-remove="${i}">移除</button>
        </div>`).join('')}
      </section></div>`;
    const input = $('#stSearch input',host);
    const hits = $('#stHits',host);
    let serial=0;
    async function query(args) {
      const ticket=++serial;
      hits.innerHTML = loading('检索中…');
      try {
        const {pages,count} = await get(subject,'/pages',args);
        if (ticket!==serial) return;
        hits.innerHTML = pages.length ? `<p>${count>pages.length?'共 '+count+' 处，显示前 '+pages.length+' 处':'共 '+pages.length+' 处'}</p>` + sourceHTML(pages)
          : empty(documents.length ? '未找到相关原文，请尝试其他关键词' : '请导入这门课的课件或笔记');
        bindSources(hits, subject, pages);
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
    $$('[data-remove]',host).forEach(b=>b.onclick=async()=>{
      const d=documents[b.dataset.remove];
      if (!confirm('从本学科移除《'+d.name+'》的本地索引和文字？')) return;
      try {
        await post(subject,'remove',{doc:d.id});
        if(host.isConnected) await materials(host,subject,focus);
      } catch(err){toast(err.message,'err');}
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

  async function edit(qid, initial, selectedPart) {
    const q=initial || await api('/api/questions/'+encodeURIComponent(qid));
    const subject=q.subject;
    const data=await get(subject);
    const notes=q.notes || [];
    openModal(`${modalHead('记录错问',subject+' · '+q.id)}
      <div class="modal-body form st-edit">
        <div class="st-stem">${esc(q.stem)}</div>
        ${notes.length?`<div class="st-tools">${notes.map((n,i)=>btn('note','编辑 '+n.part,i)).join('')}${btn('note','新增小问','-1')}</div>`:''}
        <div class="st-split">
          <div class="field"><label for="stPart">小问（留空表示整题）</label><input type="text" id="stPart" maxlength="60" placeholder="例如 第 2 问"></div>
          <div class="field"><label for="stKP">实际出错的考点</label><select id="stKP">${opts(data.topics,q.kp_primary)}</select></div>
        </div>
        <div class="field"><label for="stWork">我的作答或解题步骤</label>
          <textarea id="stWork" maxlength="4000" rows="4" placeholder="写下当时的计算过程，或识别作答图片"></textarea>
        </div>
        <div class="st-tools">
          <input type="file" id="stPic" hidden accept="image/png,image/jpeg,image/webp">
          ${btn('ocr','识别作答图片')}
          ${data.model?btn('analyze','分析解题步骤'):''}
        </div>
        <div id="stAdvice" aria-live="polite"></div>
        <details class="st-ref"><summary>参考答案</summary><p>${esc(q.answer||'待补答案')}</p></details>
        <div class="field"><label for="stCorrection">我的订正</label>
          <textarea id="stCorrection" maxlength="1500" placeholder="哪一步需要改，应该怎样计算"></textarea>
        </div>
        <div class="st-tools">${btn('save','保存记录','','primary')}${btn('discard','删除这条记录','','danger sm')}
          ${btn('back','返回题目')}</div>
      </div>`);
    const host=$('.st-edit'), part=$('#stPart'),work=$('#stWork'),correction=$('#stCorrection');
    const kp=$('#stKP'),advice=$('#stAdvice'),pic=$('#stPic');
    function load(n) {
      part.value=n?.part||'';part.readOnly=Boolean(n);
      work.value=n?.work||'';correction.value=n?.correction||'';
      kp.value=n?.kp||q.kp_primary;
      $('[data-study="discard"]',host).hidden=!n;
      advice.replaceChildren();
    }
    load(notes.find(n=>n.part===selectedPart) || notes[0]);
    work.oninput=part.oninput=()=>advice.replaceChildren();
    const payload=()=>({qid,part:part.value.trim(),work:work.value.trim(),correction:correction.value.trim(),kp:kp.value});
    pic.onchange=async()=>{
      const file=pic.files[0];
      if(!file)return;
      try{
        const result=await post(subject,'ocr',{data:await fileData(file)});
        work.value=(work.value+'\n'+result.text).trim().slice(0,4000);
        advice.textContent='请核对识别内容后再保存。';
      }catch(e){toast(e.message,'err');}
      finally{pic.value='';}
    };
    host.onclick=async e=>{
      const b=e.target.closest('[data-study]');
      if(!b)return;
      const action=b.dataset.study;
      b.disabled=true;
      try{
        if(action==='note')load(notes[Number(b.dataset.value)]);
        if(action==='back')await openQuestion(qid);
        if(action==='ocr')pic.click();
        if(action==='analyze'){
          const sent=payload();
          if(!sent.work)throw Error('请先填写自己的解题步骤');
          if(!confirm('将题目、小问、参考答案、作答文字和本科目考点列表发送至已配置的模型进行分析？'))return;
          advice.textContent='正在核对步骤…';
          const res=await post(subject,'analyze',sent);
          if(sent.work!==work.value.trim() || sent.part!==part.value.trim())return;
          if(res.uncertain){advice.textContent='依据不足，暂时无法定位出错步骤。';return;}
          const topic=data.topics.find(n=>n.id===res.kp);
          advice.innerHTML=`<div class="st-advice"><b>待核对 · ${esc(topic.name)}</b>
            <blockquote>${esc(res.quote)}</blockquote><p>${esc(res.reason)}</p>
            ${btn('use','采用并编辑')}</div>`;
          $('[data-study="use"]',host).onclick=()=>{
            kp.value=res.kp;
            correction.value=(correction.value+'\n'+res.reason).trim().slice(0,1500);
            correction.focus();
          };
        }
        if(action==='save'||action==='discard'){
          if(action==='discard'&&!confirm('删除此小问的订正记录？原题仍保留。'))return;
          if(!part.readOnly && notes.some(n=>n.part===(part.value.trim()||'整题')))throw Error('该小问已存在，请选择对应记录编辑');
          await post(subject,'note',{...payload(),remove:action==='discard'});
          App.state=null;
          App.graph=null;
          toast(action==='save'?'记录已保存':'已删除记录');
          if(!host.isConnected)return;
          closeModal();
          if(App.page==='study'||App.page==='dashboard'||App.page==='review') await route();
          if(App.page!=='study') await openQuestion(qid);
        }
      }catch(err){advice.textContent=err.message;toast(err.message,'err');}
      finally{b.disabled=false;}
    };
  }

  async function start(subject, err) {
    const task=await get(subject,'/task',{qid:err.qid,kp:err.kp});
    openTask(task);
  }

  function attachQuestion(q) {
    const host=$('#stQuestion');
    if (!host)return;
    host.innerHTML=`<div class="st-tools">
      ${btn('edit',q.notes?.length?'编辑错问':'记录错问','','primary sm')}
      ${btn('group','同考点错题')}
      ${btn('files','查找课件')}
    </div>
    ${(q.notes||[]).map(n=>`<details class="st-ref"><summary>${esc(n.part)} · ${esc(n.name)}</summary>
      <p>我的作答　${esc(n.work||'未记录')}</p><p>订正　${esc(n.correction||'待补充')}</p>
      <div class="st-tools">${btn('group','查看考点',n.kp)}${btn('files','查课件',n.kp)}${btn('edit','编辑',n.part)}</div></details>`).join('')}
    <div id="stQuestionHits"></div>`;
    const kid=q.notes?.[0]?.kp||q.kp_primary;
    host.onclick=async e=>{
      const button=e.target.closest('[data-study]');
      const name=button?.dataset.study;
      const value=button?.dataset.value;
      if(name==='group')go(q.subject,'matrix',value||kid);
      if(name==='files')go(q.subject,'files',value||kid);
      if(name==='edit')try{await edit(q.id,q,value);}catch(err){toast(err.message,'err');}
    };
    const box=$('#stQuestionHits',host);
    get(q.subject,'/pages',{kp:kid}).then(({pages})=>{
      if(!host.isConnected||!pages.length)return;
      box.innerHTML='<h4>相关课件</h4>'+sourceHTML(pages.slice(0,2));
      bindSources(box,q.subject,pages);
    }).catch(()=>{box.textContent='课件暂时无法读取';});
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
        <p>考前按所选章节安排个人题目，已完成的题目保留并计入当天用时。考试结束后恢复日常计划。</p>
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
    return `<div class="st-exam">
      <div><h3>${g ? (g.days?'距考试 '+g.days+' 天':'今天考试') : '考前复习'}</h3>
      <p>${g ? esc(g.deadline)+' · 每天 '+g.minutes+' 分钟 · '+esc(g.chapters.join('、')||'全部章节') :
        '按考试范围和每天可用时间安排个人题目。'}</p>
      ${g?`<p>今天还需 ${left} 分钟${g.unscheduled ? '，其余题目约需 '+g.unscheduled+' 分钟' : ''}。${g.shortage?'预计还差 '+g.shortage+' 分钟，可调整时间或范围。':''}
        ${g.missing?'另有 '+g.missing+' 道题缺少答案。':''}</p>`:''}</div>
      <div class="st-tools">${btn('exam',g?'调整计划':'设置考试计划')}${btn('groups','课程练习')}</div>
    </div>`;
  }

  function bindReview(view, subject){
    $('.st-exam [data-study="exam"]',view).onclick=()=>exam(subject).catch(e=>toast(e.message,'err'));
    $('.st-exam [data-study="groups"]',view).onclick=()=>Courses.navigate(subject);
  }

  function summary(s) {
    const counts=s.study_counts||[];
    return `<section class="panel"><div class="panel-head"><h3>个人错题</h3><a class="panel-link" href="#/study">学习分析</a></div>
      <div class="st-tools">${counts.map(c=>btn('home',c.subject+' · '+c.total+' 题',c.subject)).join('')||
      '<a class="btn ghost" href="#/questions">从题库记录错问</a>'}
      ${btn('openDocs','课程资料')}</div></section>`;
  }

  function bindHome(view,s) {
    $$('[data-study="home"]',view).forEach(b=>b.onclick=()=>go(b.dataset.value,'groups'));
    const docs=$('[data-study="openDocs"]',view);
    if(docs)docs.onclick=()=>go(state.subject,'files');
    $$('[data-today]',view).forEach(b=>b.onclick=async()=>{
      const t=s.due_preview[Number(b.dataset.today)];
      App.reviewSubject=t.subject;
      openTask(t);
    });
  }
  return { render, go, edit, attachQuestion, exam, examHeader, bindReview, summary, bindHome };
})();
