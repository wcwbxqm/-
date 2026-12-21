'use strict';

const Courses = (() => {
  const ui = { subject: '', paper: '', status: '', search: '' };
  const labels = {new:'未练', retry:'需巩固', passed:'已达标', missing:'待补答案'};
  const sum = xs => xs.reduce((a,b)=>a+b,0);
  const get = (path, params) => api('/api/study/'+path+'?'+new URLSearchParams(params));
  const post = (path, body) => api('/api/study/'+path,{method:'POST',body});
  const option = (v,selected) => `<option value="${esc(v)}" ${v===selected?'selected':''}>${esc(v)}</option>`;
  const duration = n => [Math.floor(n/60), n%60].map(v=>String(v).padStart(2,'0')).join(':');
  function navigate(subject) {
    Object.assign(ui,{subject, paper:'', status:'', search:''});
    if (location.hash==='#/courses') route();
    else location.hash='#/courses';
  }

  function prompt(q, open=false) {
    const d=q.paper_item || q.detail;
    if (!d) return `<div class="co-text">${esc(prettyMath(q.stem))}</div>`;
    return `<div class="co-origin">${esc(d.paper)} · 第 ${d.number} 题 · ${sum(d.points)} 分${d.source?'　'+esc(d.source)+' 第 '+d.page+' 页':''}</div>
      ${d.context?`<details class="co-context" ${open?'open':''}><summary>共同条件与算法</summary><div class="co-text">${esc(d.context)}</div></details>`:''}
      <div class="co-text">${esc(d.prompt)}</div>`;
  }

  function diagram(d) {
    if(!d) return '';
    return `<svg class="co-diagram" viewBox="0 0 430 146" role="img" aria-label="事件沿时间从左向右展开，发送事件和接收事件位于切线之前，后续事件位于切线之后">
      <g fill="none" stroke="currentColor" stroke-width="1.4">
        <path d="M48 40H401l-7 -4m7 4l-7 4 M48 108H401l-7 -4m7 4l-7 4"/>
        <path d="M113 40L219 108l-10 -1m10 1l-5 -9" stroke="var(--primary)" stroke-width="2.4"/>
        <path d="M278 23V139" stroke="var(--amber)" stroke-dasharray="5 4" stroke-width="2"/>
      </g>
      <g fill="var(--primary)"><circle cx="113" cy="40" r="5"/><circle cx="219" cy="108" r="5"/><circle cx="351" cy="108" r="5"/></g>
      <g fill="currentColor" font-size="14" text-anchor="middle">
       <text x="24" y="45">${esc(d.sender)}</text><text x="24" y="113">${esc(d.receiver)}</text>
       <text x="113" y="28">${esc(d.send)} 发送</text><text x="219" y="131">${esc(d.receive)} 接收</text>
       <text x="351" y="131">${esc(d.after)}</text><text x="278" y="16" fill="var(--amber)">切割</text>
      </g></svg>`;
  }

  function solution(q) {
    const d=q.paper_item || q.detail;
    return `<div class="co-text">${esc(d?q.answer:prettyMath(q.answer || '待补答案'))}</div>`+
        diagram(d?.diagram)+(q.analysis?`<div class="co-tips"><b>解题要点</b><div class="co-text">${esc(q.analysis)}</div></div>`:'');
  }

  function home(courses) {
    return `<section class="panel"><div class="panel-head"><h3>课程备考</h3>
      <a class="panel-link" href="#/courses">全部课程</a></div>
      ${courses.length ? courses.map(c=>`<button type="button" class="co-home" data-course="${esc(c.subject)}">
        <b>${esc(c.subject)}</b><span>已练 ${c.practiced} / ${c.total} 题</span>
        <span>已达标 ${c.passed} 题</span>${meter(c.practiced/c.total,'var(--primary)')}</button>`).join(''):
        '<a class="btn ghost sm" href="#/courses">导入课程题库</a>'}</section>`;
  }

  let revision=0;
  async function render(view) {
    const token=++revision;
    if(!App.state)await loadState();
    const list=App.state.courses||[];
    const subjects=list.map(c=>c.subject);
    if(!subjects.includes(ui.subject)) {
      const focus=subjects.includes('分布式计算')?'分布式计算':App.state.exams?.find(g=>subjects.includes(g.subject))?.subject;
      Object.assign(ui,{subject:focus||subjects[0]||'', paper:'', status:'',search:''});
    }
    const subject=ui.subject;
    const data=subject?await get('course',{subject}):null;
    if(token!==revision || App.page!=='courses')return;
    view.innerHTML=`<div class="co-wrap">
      <div class="st-toolbar">
        ${subject?`<select class="st-input" id="coSubject" aria-label="课程">${subjects.map(s=>option(s,subject)).join('')}</select>`:'<h3>个人题库</h3>'}
        <div class="st-tools">
          <a class="btn ghost sm" href="#/capture">录入题目</a>
          <input id="coFile" type="file" accept=".json" hidden>
          <button id="coUpload" class="btn primary sm">导入课程题库</button>
        </div>
      </div><div id="coMain"></div></div>`;
    if(subject)App.reviewSubject=subject;
    const root=$('#coMain',view);
    const upload=$('#coUpload',view), file=$('#coFile',view);
    upload.onclick=()=>file.click();
    file.onchange=async()=>{
      const f=file.files[0];
      if(!f)return;
      try{
        if(f.size>8*1024*1024)throw Error('请选择 8 MB 以内的课程 JSON 文件');
        const body=JSON.parse((await f.text()).replace(/^\uFEFF/,''));
        if(body?.format!=='course-v1'||!Array.isArray(body.questions))throw Error('请使用 course-v1 格式的课程题库文件');
        if(!confirm('将《'+body.subject+'》的 '+body.questions.length+' 道题导入当前个人题库？已有题目不会覆盖。'))return;
        upload.disabled=true;
        const result=await post('import-course',body);
        App.state=App.graph=null;App.questions=[];
        toast('新增 '+result.added+' 题，跳过 '+result.existing+' 道已录入题');
        navigate(result.subject);
      }catch(e){toast(e.message,'err');}
      finally{upload.disabled=false;file.value='';}
    };
    if(!subject){
      root.innerHTML=`<section class="panel"><h3>添加第一门课程</h3>
        <p>选择个人课程题库文件（.course.json），或在题目录入页面添加普通题、例题和错题。</p>
        <p>录入后可以分卷自测、练习未做题目，或按考试日期安排复习。</p></section>`;
      return;
    }
    $('#coSubject',view).onchange=e=>navigate(e.target.value);
    const papers=[...new Set(data.items.map(q=>q.detail?.paper).filter(Boolean))];
    if (!papers.includes(ui.paper))ui.paper='';
    root.innerHTML=`<div class="co-sheets">
      ${papers.map((paper,i)=>{
        const items=data.items.filter(q=>q.detail?.paper===paper);
        const max=sum(items.map(q=>sum(q.detail.points)));
        const draft=data.drafts.find(d=>d.paper===paper);
        const result=data.results.find(d=>d.paper===paper);
        return `<section class="panel"><div class="st-toolbar"><h3>${esc(paper)}</h3><span class="co-meta">${items.length} 题 · ${max} 分</span></div>
          <p>${draft?'已保存草稿 · '+duration(draft.seconds):result?'上次自评 '+result.score+' / '+result.total+' 分 · '+duration(result.seconds):'未进行整卷自测'}</p>
          <div class="st-tools"><button class="btn primary sm" data-test-paper="${i}">${draft?'继续作答':'整卷自测'}</button>
          <button class="btn ghost sm" data-filter-paper="${i}">分题练习</button>
          ${result?`<button class="btn ghost sm" data-review-paper="${result.id}">上次答卷</button>`:''}</div></section>`;
      }).join('')}</div>
      <section class="panel co-bank">
      <div class="st-toolbar"><h3>分题练习</h3>
        <div class="st-tools"><a class="btn ghost sm" href="#/review">复习计划</a>
        <button class="btn ghost sm" id="coExam">考试计划</button>
        <button class="btn primary sm" id="coPractice">开始练习</button></div>
      </div>
      <div class="co-filter">
        ${papers.length?`<select class="st-input" aria-label="试卷" id="coPaper"><option value="">全部试卷</option>${papers.map(p=>option(p,ui.paper)).join('')}</select>`:''}
        <input type="search" class="st-input" id="coSearch" value="${esc(ui.search)}" placeholder="搜索题目、考点或题型" aria-label="搜索个人题目">
      </div>
      <div class="st-tools" id="coStatus"></div><div id="coList"></div></section>
      ${data.results.length?`<details class="panel co-recent"><summary>近期自测记录</summary>${data.results.map(r=>`
      <button class="co-home" data-review-paper="${r.id}"><b>${esc(r.paper)}</b><span>${esc(r.created.slice(0,16))}</span>
      <span>${r.score} / ${r.total} 分　${duration(r.seconds)}</span></button>`).join('')}</details>`:''}`;
    const practice=async q=>{
      try{
        if(!q)return;
        if(q.status==='missing')return openQuestion(q.id);
        const task=await get('task',{subject,kp:q.kp_primary,qid:q.id});
        openTask(task);
      }catch(e){toast(e.message,'err');}
    };
    function draw(){
      const base=data.items.filter(q=>(!ui.paper||q.detail?.paper===ui.paper)&&
        [q.topic,q.detail?.title,q.detail?.kind,q.stem,q.id].join(' ').toLowerCase().includes(ui.search.trim().toLowerCase()));
      const rows=base.filter(q=>!ui.status||q.status===ui.status);
      $('#coStatus').innerHTML=Object.entries({'':'全部',...labels}).map(([key,label])=>{
        const n=base.filter(q=>!key||q.status===key).length;
        return `<button type="button" class="co-tab" aria-pressed="${ui.status===key}" data-cat="${key}">${label} ${n}</button>`;
      }).join('');
      $('#coList').innerHTML=rows.map((q,i)=>`
        <article class="co-row">
          <button class="co-name" data-info="${i}"><span class="co-meta">${q.detail?esc(q.detail.paper)+' · 第 '+q.detail.number+' 题 · '+sum(q.detail.points)+' 分':esc(q.chapter)+' · '+esc(q.id)}</span>
          <b>${esc(q.detail?.title || prettyMath(q.stem).slice(0,110))}</b>
          <span class="co-meta">${esc(q.topic)}${q.detail?' · '+esc(q.detail.kind):''}</span></button>
          <span class="pill ${q.status==='retry'?'amber':q.status==='passed'?'green':''}">${labels[q.status]}</span>
          <button class="btn ghost sm" data-practice="${i}">${q.status==='missing'?'补答案':'练习'}</button></article>`).join('')||empty('当前筛选条件下没有题目');
      const next=rows.find(q=>q.status==='new')||rows.find(q=>q.status==='retry')||rows.find(q=>q.status!=='missing');
      $('#coPractice').disabled=!next;
      $('#coPractice').onclick=()=>practice(next);
      $$('[data-cat]',root).forEach(b=>b.onclick=()=>{ui.status=b.dataset.cat;draw();});
      $$('[data-info]',root).forEach(b=>b.onclick=()=>openQuestion(rows[b.dataset.info].id));
      $$('[data-practice]',root).forEach(b=>b.onclick=()=>practice(rows[b.dataset.practice]));
    }
    $('#coExam').onclick=()=>Study.exam(subject).catch(e=>toast(e.message,'err'));
    $('#coSearch').oninput=e=>{ui.search=e.target.value;draw();};
    const select=$('#coPaper',root);
    if(select)select.onchange=e=>{ui.paper=e.target.value;ui.status='';draw();};
    $$('[data-filter-paper]',root).forEach(b=>b.onclick=()=>{
      select.value=ui.paper=papers[b.dataset.filterPaper];
      ui.status=ui.search=$('#coSearch').value='';
      draw();$('.co-bank',root).scrollIntoView({block:'start'});
    });
    $$('[data-test-paper]',root).forEach(b=>b.onclick=()=>sheet(data,papers[b.dataset.testPaper]));
    $$('[data-review-paper]',root).forEach(b=>b.onclick=async()=>{
      try{
        const record=await get('result',{subject,id:b.dataset.reviewPaper});
        sheet(data,record.paper,record);
      }catch(e){toast(e.message,'err');}
    });
    draw();
  }


  function sheet(data,paper,record=null){
    const items=data.items.filter(q=>q.detail?.paper===paper&&(!record||record.responses[q.id]));
    const total=sum(items.map(q=>sum(q.detail.points)));
    const draft=data.drafts.find(d=>d.paper===paper);
    const started=Date.now();
    let elapsed=record?.seconds||draft?.seconds||0;
    const previous=elapsed;
    const answers=record?Object.fromEntries(items.map(q=>[q.id,record.responses[q.id].work])):{...draft?.answers};
    const heading=record?'自评 '+record.score+' / '+record.total+' 分':items.length+' 题 · '+total+' 分';
    openModal(`${modalHead(paper,heading)}<div class="modal-body co-sheet"></div>`,{focus:true});
    const host=$('.co-sheet');
    let timer;
    const tick=()=>{
      if(!host.isConnected){clearInterval(timer);return;}
      elapsed=previous+Math.floor((Date.now()-started)/1000);
      $('#coClock',host).textContent=duration(elapsed);
    };
    function paint(review){
      host.innerHTML=`<div class="co-clock"><b>${review?'作答用时':'已用时间'}　<span id="coClock">${duration(elapsed)}</span></b>
        ${review?(record?'历史答卷':'请按小问自评'):'<button class="btn ghost sm" id="coSave">保存草稿并退出</button>'}</div>
        <form id="coForm">${items.map(q=>{
          const d=q.detail, old=record?.responses[q.id];
          return `<section class="co-exercise"><h3>第 ${d.number} 题　${sum(d.points)} 分</h3>
            ${prompt(q)}
            ${review?`<h4>我的作答</h4><div class="co-text co-work">${esc(answers[q.id]||'未填写文字')}</div>
              <h4>参考答案</h4>${solution(q)}
              <div class="co-scores">${d.points.map((p,i)=>`<label>${d.points.length>1?'第 '+(i+1)+' 问':'本题'}
                ${record?`<b>${old.marks[i]}</b>`:`<input required min="0" max="${p}" step="1" type="number" data-score="${esc(q.id)}" class="st-input">`} / ${p} 分</label>`).join('')}</div>`:
              `<textarea maxlength="6000" rows="5" aria-label="第 ${d.number} 题作答" placeholder="可在这里写答案，也可在纸上作答" data-response="${esc(q.id)}">${esc(answers[q.id]||'')}</textarea>`}
          </section>`;
        }).join('')}
        ${review&&!record?'<p class="co-meta">每题得分率低于 80% 会列为需巩固。当天已经评分的题目只保存本次成绩，不重复更新复习记录。</p>':''}
        <div class="st-tools">${record?'':`<button class="btn primary" type="submit">${review?'保存自评结果':'结束作答并对照答案'}</button>`}
          ${record?'<button type="button" class="btn ghost" data-nav="close">返回课程</button>':''}</div></form>`;
      const modal=host.closest('.modal');
      modal.scrollTop=0;
      host.scrollTop=0;
      $('#modalRoot').scrollTop=0;
      if(record)return;
      function body(){
        return {subject:data.subject,paper,seconds:elapsed,answers};
      }
      async function saveDraft(){
        tick();
        $$('[data-response]',host).forEach(t=>{answers[t.dataset.response]=t.value;});
        await post('draft',body());
      }
      const form=$('#coForm',host);
      const save=$('#coSave',host);
      const submit=$('button[type="submit"]',form);
      async function handle(exit){
        submit.disabled=true;
        if(save)save.disabled=true;
        try{
          if(!review){
            await saveDraft();
            clearInterval(timer);
            if(!host.isConnected)return;
            if(exit){closeModal();toast('已保存草稿');await route();return;}
            paint(true);
            return;
          }
          const marks={};
          for(const q of items)marks[q.id]=[];
          $$('[data-score]',form).forEach(t=>marks[t.dataset.score].push(Number(t.value)));
          const res=await post('submit',{...body(),marks});
          App.state=App.graph=null;
          toast('本次自评 '+res.score+' / '+res.total+' 分，更新 '+res.updated+' 道题的复习记录');
          if(host.isConnected){closeModal();await route();}
        }catch(e){toast(e.message,'err');}
        finally{submit.disabled=false;if(save)save.disabled=false;}
      }
      if(save)save.onclick=()=>handle(true);
      form.onsubmit=e=>{e.preventDefault();handle(false);};
    }
    paint(Boolean(record));
    if(!record)timer=setInterval(tick,1000);
  }
  return {render,navigate,home,prompt,solution};
})();
