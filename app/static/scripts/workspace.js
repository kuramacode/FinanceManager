(function () {
  'use strict';
  const root=document.getElementById('workspace');if(!root)return;
  const M=window.LedgerWorkspaceModel,C=window.LedgerWorkspaceCharts,esc=C.escape;
  const messages=JSON.parse(document.getElementById('ws-translations').textContent),t=text=>messages[text]||text;
  const $=id=>document.getElementById(id),grid=$('ws-grid'),dialog=$('ws-dialog'),modal=$('ws-dialog-body');
  const money=(value,currency)=>window.ledgerFormat?.money(value,currency)||new Intl.NumberFormat(window.ledgerI18n?.locale||'en-US',{style:'currency',currency,maximumFractionDigits:2}).format(value);
  const apiBase='/api/dashboard';
  let bootstrap,layout,history,editing=false,saving=false,dirty=false,controller,generation=0,filterTimer,loadTimer,modalChart=null;
  let charts=new Map(),datasets=new Map(),widgetData=new Map(),visible=new Set(),pending=new Set(),zoomRanges=new Map(),modalCleanup=null,modalObserved=null;
  const definitions={};
  function status(text,error=false){$('ws-status').textContent=t(text);$('ws-status').classList.toggle('is-error',error);}
  function button(label,action,extra=''){return `<button type="button" class="ws-button" data-action="${action}" ${extra}>${esc(t(label))}</button>`;}
  async function api(path,options={}) {
    const response=await fetch(apiBase+path,{...options,headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name="csrf-token"]').content,...options.headers}});
    if(!response.ok){let data={};try{data=await response.json();}catch(_){}throw new Error(data.error||`${response.status} · ${t('Request failed')}`);}
    return response.status===204?null:response.json();
  }
  const json=(method,body,extra={})=>({method,body:JSON.stringify(body),...extra});
  function cleanDocument(value){const {id,...doc}=M.clone(value);return doc;}
  function current(){return layout;}
  function setDraft(next){try{next.widgets=M.pack(next.widgets);}catch(error){status(error.message,true);return false;}layout=history.set(next);dirty=true;renderBoard();updateEditor();return true;}
  function changeWidget(id,fn){const next=M.clone(layout);const w=next.widgets.find(w=>w.id===id);if(w){fn(w,next);setDraft(next);}}
  function updateEditor(){
    $('ws-editor').hidden=!editing;$('ws-edit').hidden=editing;$('ws-layout').disabled=editing||saving;$('ws-manage').disabled=editing||saving;
    $('ws-save').disabled=saving;$('ws-undo').disabled=!history?.past.length;$('ws-redo').disabled=!history?.future.length;
  }
  function updateProfileSelect(){
    $('ws-layout').innerHTML=bootstrap.layouts.map(l=>`<option value="${l.id}" ${l.id===layout.id?'selected':''}>${esc(l.name)}</option>`).join('');
    $('ws-default-badge').textContent=bootstrap.preferences.default_layout_id===layout.id?t('Default'):'';
  }
  function renderFilters(container,filters,onChange,local=false){
    const select=(name,label,values)=>`<label>${esc(t(label))}<select data-filter="${name}">${values.map(([v,label])=>`<option value="${v}" ${filters[name]===v?'selected':''}>${esc(t(label))}</option>`).join('')}</select></label>`;
    const date=(name,label)=>`<label>${esc(t(label))}<input type="date" data-filter="${name}" value="${esc(filters[name]||'')}" min="1900-01-01" max="2200-12-31"></label>`;
    const multiple=(name,label,options)=>`<details><summary class="ws-button">${esc(t(label))} · <span data-count="${name}">${filters[name]?.length||t('All')}</span></summary><div class="ws-filter-options"><p class="ws-filter-hint">${esc(t('No selection means all.'))}</p>${options.map(o=>`<label><input type="checkbox" data-group="${name}" value="${esc(o.id)}" ${(filters[name]||[]).includes(o.id)?'checked':''}>${esc(t(o.name))}</label>`).join('')}</div></details>`;
    container.innerHTML=select('period','Period',[['7d','Last 7 days'],['30d','Last 30 days'],['90d','Last 90 days'],['180d','Last 180 days'],['year','This year'],['all','All (10 years max)'],['custom','Custom dates']])+
      (filters.period==='custom'?date('start','From')+date('end','To'):'')+
      multiple('accounts','Accounts',bootstrap.accounts)+multiple('categories','Categories',bootstrap.categories)+
      multiple('types','Transaction types',[{id:'income',name:'Income'},{id:'expense',name:'Expenses'},{id:'transfer',name:'Transfers'}])+
      select('currency','Currency',bootstrap.currencies.map(c=>[c,c]))+
      select('comparison','Comparison',[['previous','Previous period'],['year','Previous year'],['none','None'],['custom','Custom period']])+
      (filters.comparison==='custom'?date('compare_start','Compare from')+date('compare_end','Compare to'):'');
    container.onchange=event=>{
      const el=event.target,next=M.clone(filters);
      if(el.dataset.filter)next[el.dataset.filter]=el.value;
      if(el.dataset.group){const name=el.dataset.group;next[name]=[...container.querySelectorAll(`[data-group="${name}"]:checked`)].map(i=>name==='types'?i.value:+i.value);container.querySelector(`[data-count="${name}"]`).textContent=next[name].length||t('All');}
      // Seed newly enabled ranges from the current data rather than submitting blanks.
      const data=[...datasets.values()][0]?.data;
      const today=new Intl.DateTimeFormat('en-CA').format(new Date());
      if(next.period==='custom'){next.start=next.start||data?.start||today;next.end=next.end||data?.end||today;}
      if(next.comparison==='custom'){next.compare_start=next.compare_start||data?.previous_start||today;next.compare_end=next.compare_end||data?.previous_end||today;}
      Object.assign(filters,next);onChange(M.clone(next));
      if(['period','comparison'].includes(el.dataset.filter))renderFilters(container,filters,onChange,local);
    };
  }
  function globalFilters(){renderFilters($('ws-filters'),M.clone(layout.filters),value=>{
    clearTimeout(filterTimer);
    const next=M.clone(layout);next.filters=value;
    layout=editing?history.set(next):next;dirty=true;status('Updating filters…');updateEditor();
    filterTimer=setTimeout(async()=>{
      resetData();renderBoard();if(!editing)await saveLayout(false);
    },350);
  });}
  function resetData(){generation++;controller?.abort();controller=new AbortController();datasets.clear();pending.clear();widgetData.clear();zoomRanges.clear();}
  const observer=new IntersectionObserver(entries=>{for(const e of entries)if(e.isIntersecting){visible.add(e.target.dataset.widget);observer.unobserve(e.target);}scheduleLoad();},{rootMargin:'250px'});
  let resizeFrame=0;
  const resizeObserver=new ResizeObserver(()=>{if(!resizeFrame)resizeFrame=requestAnimationFrame(()=>{resizeFrame=0;for(const chart of charts.values())if(!chart.isDisposed())chart.resize();if(modalChart&&!modalChart.isDisposed())modalChart.resize();});});
  resizeObserver.observe(grid);
  function disposeCharts(){for(const chart of charts.values())chart.dispose();charts.clear();}
  function renderBoard(){
    const previouslyVisible=new Set(visible);
    observer.disconnect();disposeCharts();visible.clear();widgetData.clear();
    const widgets=layout.widgets.filter(w=>!w.hidden);
    grid.innerHTML=widgets.map(w=>{
      const definition=definitions[w.type],scope=['balance','wealth','accounts','assets','waterfall','forecast'].includes(w.type);
      const actions=editing?`<button class="ws-button ws-drag" data-action="drag" aria-label="${esc(t('Drag widget'))}" ${w.pinned?'disabled':''}>⠿</button>`+button('Settings','settings')+button('⋯','actions',`aria-label="${esc(t('Widget actions'))}"`):button('⋯','actions',`aria-label="${esc(t('Widget actions'))}"`);
      let footer=scope?t('Account scope · category and type filters do not change capital.'):w.type==='budgets'?t('Current budget periods · dashboard dates do not change budget limits.'):w.type==='recurring'?t('Estimated repetition from descriptions in at least two months.'):w.type==='forecast'?t('Indicative range, not a guaranteed outcome.'):'';
      if(w.type==='forecast')footer+=' '+t('Indicative range, not a guaranteed outcome.');
      return `<article class="ws-widget ${editing?'editable':''} ${w.config.compact?'compact':''}" data-widget="${w.id}" data-kind="${w.type}" style="grid-column:${w.x+1}/span ${w.w};grid-row:${w.y+1}/span ${w.h}">
        <header class="ws-widget-header"><h2 title="${esc(t(definition.description))}">${w.pinned?'⌖ ':''}${esc(w.title||t(definition.title))}</h2><div class="ws-widget-actions">${actions}</div></header>
        <p class="ws-widget-subtitle">${esc(t(w.config.global_filters?'Global filters':'Independent filters'))} <span data-range></span></p>
        <div class="ws-widget-body" aria-busy="true"><div class="ws-skeleton" aria-label="${esc(t('Loading…'))}"></div></div>
        <div class="ws-widget-footer">${esc(footer)}</div>${editing&&!w.pinned?`<button class="ws-resize" data-action="resize" aria-label="${esc(t('Resize widget'))}">◢</button>`:''}</article>`;
    }).join('');
    if(!widgets.length)grid.innerHTML=`<div class="ws-empty" style="grid-column:1/-1"><strong>${esc(t('No widgets yet'))}</strong>${esc(t('Add widgets to build your workspace.'))}</div>`;
    grid.querySelectorAll('[data-widget]').forEach(el=>{observer.observe(el);if(previouslyVisible.has(el.dataset.widget))visible.add(el.dataset.widget);});
    const hidden=layout.widgets.filter(w=>w.hidden);$('ws-hidden').hidden=!editing||!hidden.length;
    $('ws-hidden').innerHTML=`<span class="ws-muted">${esc(t('Hidden widgets'))}</span>`+hidden.map(w=>button(`${t('Show')} · ${w.title||t(definitions[w.type].title)}`,'show',`data-id="${w.id}"`)).join('');
    updateEditor();scheduleLoad();
  }
  function effectiveFilters(w){return w.config.global_filters?layout.filters:w.config.filters;}
  function filterKey(filters){return JSON.stringify(Object.fromEntries(Object.entries(filters).sort(([a],[b])=>a.localeCompare(b))));}
  function scheduleLoad(){clearTimeout(loadTimer);loadTimer=setTimeout(loadVisible,50);}
  async function loadVisible(){
    if(!controller)controller=new AbortController();
    const epoch=generation,needed=new Map();
    for(const id of visible){const w=layout.widgets.find(w=>w.id===id);if(!w)continue;const filters=effectiveFilters(w),key=filterKey(filters);
      if(datasets.has(key)){if(!widgetData.has(id))renderWidget(w,datasets.get(key));}
      else if(!pending.has(key))needed.set(key,filters);
    }
    const entries=[...needed];if(!entries.length)return;
    entries.forEach(([key])=>pending.add(key));
    for(let offset=0;offset<entries.length;offset+=24){const batch=entries.slice(offset,offset+24);
      try {
        const result=await api('/analytics',json('POST',{queries:batch.map(([key,filters],i)=>({key:String(i),filters}))},{signal:controller.signal}));
        if(epoch!==generation)return;
        batch.forEach(([key],i)=>{datasets.set(key,result.results[String(i)]);pending.delete(key);});
        for(const id of visible){const w=layout.widgets.find(w=>w.id===id);if(w&&datasets.has(filterKey(effectiveFilters(w)))&&!widgetData.has(id))renderWidget(w,datasets.get(filterKey(effectiveFilters(w))));}
        const data=Object.values(result.results).find(r=>r.data)?.data;
        if(data&&!dirty)status(`${data.start} — ${data.end} · ${data.currency} · ${t('Latest stored rates')}: ${data.rates_as_of||'—'}`);
      }catch(error){
        if(error.name==='AbortError')return;
        if(epoch!==generation)return;
        batch.forEach(([key])=>{pending.delete(key);datasets.set(key,{error:error.message});});
        for(const id of visible){const w=layout.widgets.find(w=>w.id===id);if(w&&datasets.has(filterKey(effectiveFilters(w))))renderWidget(w,datasets.get(filterKey(effectiveFilters(w))));}
        status(error.message,true);
      }
    }
  }
  function renderWidget(w,result,body=null,full=false){
    const el=grid.querySelector(`[data-widget="${w.id}"]`);body=body||el?.querySelector('.ws-widget-body');if(!body)return;
    if(!full){charts.get(w.id)?.dispose();charts.delete(w.id);widgetData.set(w.id,result);}
    body.setAttribute('aria-busy','false');
    if(result.error){body.innerHTML=`<div class="ws-error">${esc(result.error)}<br>${button('Retry','retry')}</div>`;return;}
    const d=result.data;
    if(!full&&el){el.querySelector('[data-range]').textContent=`· ${d.start} — ${d.end} · ${w.config.percent?'%':d.currency}`;
      if(w.type==='scatter'&&d.sampled)el.querySelector('.ws-widget-footer').textContent=`${t('Recent sample')}: ${d.points.length} / ${d.summary.count}`;}
    let instance;
    try { instance=C.render(body,w,d,{t,money,onDrill:extra=>drill(w,extra),onZoom:range=>zoomRanges.set(w.id,range),onLegend:series=>{
      if(editing){const next=M.clone(layout);next.widgets.find(item=>item.id===w.id).config.hidden_series=series;layout=history.set(next);dirty=true;updateEditor();}
    }}); } catch(error) {
      const host=body.querySelector('.ws-chart');if(host)window.echarts?.getInstanceByDom(host)?.dispose();
      body.innerHTML=`<div class="ws-error">${esc(error.message)}<br>${button('Retry','retry')}</div>`;return;
    }
    if(full){modalChart=instance;if(instance){resizeObserver.observe(body);modalObserved=body;}}
    else if(instance)charts.set(w.id,instance);
  }
  async function saveLayout(exitEdit=true){
    if(saving)return false;clearTimeout(filterTimer);saving=true;updateEditor();
    const snapshot=M.clone(layout);
    try{
      const saved=await api(`/workspaces/${snapshot.id}`,json('PUT',cleanDocument(snapshot)));
      const changed=JSON.stringify(layout)!==JSON.stringify(snapshot);
      bootstrap.layouts=bootstrap.layouts.map(l=>l.id===saved.id?saved:l);
      if(changed){layout.revision=saved.revision;dirty=true;saving=false;return await saveLayout(exitEdit);}
      layout=saved;dirty=false;
      if(exitEdit){editing=false;history=null;renderBoard();globalFilters();}updateProfileSelect();status('Workspace saved.');return true;
    }catch(error){status(error.message,true);return false;}
    finally{saving=false;updateEditor();}
  }
  async function edit(){if(saving)return;clearTimeout(filterTimer);if(dirty&&!await saveLayout(false))return;editing=true;history=new M.History(layout);dirty=false;renderBoard();}
  function cancelEdit(){clearTimeout(filterTimer);layout=M.clone(bootstrap.layouts.find(l=>l.id===layout.id));editing=false;dirty=false;history=null;resetData();globalFilters();renderBoard();status('Changes discarded.');}
  function openDialog(title,html){
    dialog.classList.remove('is-fullscreen');
    if(modalObserved){resizeObserver.unobserve(modalObserved);modalObserved=null;}
    modalChart?.dispose();modalChart=null;if(modalCleanup){modalCleanup();modalCleanup=null;}
    $('ws-dialog-title').textContent=t(title);modal.innerHTML=html;if(!dialog.open)dialog.showModal();
  }
  function closeDialog(){dialog.close();}
  dialog.addEventListener('close',()=>{if(modalObserved){resizeObserver.unobserve(modalObserved);modalObserved=null;}modalChart?.dispose();modalChart=null;if(modalCleanup){modalCleanup();modalCleanup=null;}});
  $('ws-dialog-close').onclick=closeDialog;
  function library(){
    openDialog('Widget library',`<div class="ws-library-tools"><input id="ws-search" type="search" placeholder="${esc(t('Search widgets'))}" aria-label="${esc(t('Search widgets'))}"><select id="ws-library-category" aria-label="${esc(t('Categories'))}"><option value="">${esc(t('All categories'))}</option>${[...new Set(Object.values(definitions).map(d=>d.category))].map(c=>`<option>${esc(c)}</option>`).join('')}</select></div><div id="ws-library-list" class="ws-library-grid"></div>`);
    const preview=kind=>{
      if(['categories','assets','recurring'].includes(kind))return '<circle cx="110" cy="35" r="22" fill="none" stroke="currentColor" stroke-width="12" opacity=".2"/><path d="M110 13 A22 22 0 0 1 130 44" fill="none" stroke="currentColor" stroke-width="12"/>';
      if(['cashflow','category_trend','histogram','waterfall','budgets'].includes(kind))return '<path d="M32 58V29H48V58 M66 58V16H82V58 M100 58V39H116V58 M134 58V22H150V58 M168 58V9H184V58" fill="currentColor" opacity=".6"/>';
      if(['calendar','heatmap','treemap'].includes(kind))return Array.from({length:24},(_,i)=>`<rect x="${20+(i%8)*23}" y="${9+Math.floor(i/8)*18}" width="18" height="13" fill="currentColor" opacity="${.15+(i%5)*.16}"/>`).join('');
      return '<path d="M16 56L43 42L71 47L98 22L126 32L153 18L184 25L211 10" fill="none" stroke="currentColor" stroke-width="2"/><path d="M16 62H216" stroke="currentColor" opacity=".2"/>';
    };
    const render=()=>{const term=$('ws-search').value.trim().toLowerCase(),category=$('ws-library-category').value;
      $('ws-library-list').innerHTML=Object.values(definitions).filter(d=>(!category||d.category===category)&&`${t(d.title)} ${t(d.description)}`.toLowerCase().includes(term)).map(d=>{
        const count=layout.widgets.filter(w=>w.type===d.type).length;
        return `<article class="ws-library-card"><span class="ws-muted">${esc(t(d.category))}</span><h3>${esc(t(d.title))}</h3><svg viewBox="0 0 232 70" aria-hidden="true">${preview(d.type)}</svg><span class="ws-muted">${esc(t('Example preview'))}</span><p>${esc(t(d.description))}</p><div class="ws-actions"><select aria-label="${esc(t('Width'))}" data-size="${d.type}">${[3,4,6,8,12].filter(n=>n>=d.min_w).map(n=>`<option value="${n}" ${n===d.default_w?'selected':''}>${n}/12</option>`).join('')}</select><button class="ws-button" data-add="${d.type}">${esc(t('Add'))}${count?` · ${t('Added')} ${count}`:''}</button></div></article>`;
      }).join('');
      modal.querySelectorAll('[data-add]').forEach(b=>b.onclick=()=>{if(layout.widgets.length>=48){status('A workspace supports up to 48 widgets.',true);return;}const kind=b.dataset.add,d=definitions[kind],next=M.clone(layout);
        const template=bootstrap.presets.flatMap(p=>p.widgets).find(w=>w.type===kind)||{config:{chart:d.charts[0],global_filters:true,filters:{},interval:'month',palette:'ledger',legend:true,labels:false,average:false,compare:kind==='radar',cumulative:kind==='cumulative',percent:false,compact:false,animation:false,hidden_series:[]}};
        next.widgets.push({...M.clone(template),id:crypto.randomUUID(),type:kind,title:'',x:0,y:0,w:+modal.querySelector(`[data-size="${kind}"]`).value,h:d.default_h,pinned:false,hidden:false});setDraft(next);render();});
    };
    $('ws-search').oninput=render;$('ws-library-category').onchange=render;render();
  }
  function settings(id){
    const original=layout.widgets.find(w=>w.id===id),w=M.clone(original),d=definitions[w.type],c=w.config;
    const time=['balance','wealth','accounts','cashflow','cumulative','savings','category_trend'].includes(w.type);
    const chart=!['summary','transactions','insights'].includes(w.type);
    const legend=!['calendar','heatmap','histogram','waterfall','treemap'].includes(w.type);
    const supportsLabels=!['calendar','sankey','waterfall','radar','scatter','budgets'].includes(w.type);
    const controls=[...(chart?['animation',...(legend?['legend']:[]),...(supportsLabels?['labels']:[])]:[]),...(time?['average']:[]),...(['cashflow','cumulative'].includes(w.type)?['cumulative']:[]),...(w.type==='radar'?['compare']:[]),...(['categories','assets','recurring','cashflow','category_trend','radar'].includes(w.type)?['percent']:[]),'compact'];
    const labels={legend:'Legend',labels:'Value labels',average:'Average line',compare:'Compare periods',cumulative:'Cumulative',percent:'Percent',compact:'Compact',animation:'Animations'};
    const select=(key,label,values)=>`<label>${esc(t(label))}<select name="${key}">${values.map(([v,name])=>`<option value="${v}" ${c[key]===v?'selected':''}>${esc(t(name))}</option>`).join('')}</select></label>`;
    openDialog('Widget settings',`<form id="ws-settings" class="ws-form"><label class="ws-wide">${esc(t('Title'))}<input name="title" maxlength="80" value="${esc(w.title)}" placeholder="${esc(t(d.title))}"></label>
      ${d.charts.length>1?select('chart','Chart type',d.charts.map(x=>[x,x])):''}
      ${time?select('interval','Aggregation',[['day','Day'],['week','Week'],['month','Month'],['quarter','Quarter'],['year','Year']]):''}
      ${chart?select('palette','Palette',[['ledger','Ledger'],['accessible','Accessible'],['mono','Monochrome']]):''}
      <label>${esc(t('Width'))}<input type="number" name="w" min="${d.min_w}" max="${d.max_w}" value="${w.w}" ${w.pinned?'disabled':''}></label>
      <label>${esc(t('Height'))}<input type="number" name="h" min="${d.min_h}" max="${d.max_h}" value="${w.h}" ${w.pinned?'disabled':''}></label>
      <fieldset class="ws-wide"><legend>${esc(t('Display'))}</legend>${controls.map(key=>`<label class="ws-check"><input type="checkbox" name="${key}" ${c[key]?'checked':''}>${esc(t(labels[key]))}</label>`).join('')}</fieldset>
      <label class="ws-check ws-wide"><input type="checkbox" name="global_filters" ${c.global_filters?'checked':''}>${esc(t('Use global filters'))}</label>
      <div id="ws-local-filters" class="ws-filters ws-wide" ${c.global_filters?'hidden':''}></div>
      <div class="ws-actions ws-wide">${button('Cancel','close')}<button type="submit" class="ws-button ws-primary">${esc(t('Apply'))}</button></div></form>`);
    let local=M.clone(c.global_filters?layout.filters:c.filters);
    renderFilters($('ws-local-filters'),local,value=>local=value,true);
    const form=$('ws-settings');form.elements.global_filters.onchange=()=>{$('ws-local-filters').hidden=form.elements.global_filters.checked;};
    form.querySelector('[data-action=close]').onclick=closeDialog;
    form.onsubmit=event=>{event.preventDefault();const next=M.clone(layout),target=next.widgets.find(i=>i.id===id);
      target.title=form.elements.title.value.trim();target.w=+form.elements.w.value;target.h=+form.elements.h.value;
      for(const key of ['chart','interval','palette'])if(form.elements[key])target.config[key]=form.elements[key].value;
      controls.forEach(key=>target.config[key]=form.elements[key].checked);
      target.config.global_filters=form.elements.global_filters.checked;target.config.filters=target.config.global_filters?{}:local;
      setDraft(next);closeDialog();};
  }
  function moveWidget(id,direction){const movable=layout.widgets.filter(w=>!w.hidden&&!w.pinned),index=movable.findIndex(w=>w.id===id),target=movable[index+direction];if(target){const next=M.clone(layout);next.widgets=M.move(next.widgets,id,target.id);setDraft(next);grid.querySelector(`[data-widget="${id}"] [data-action=drag]`)?.focus();}}
  function widgetAction(id,action){
    if(action==='settings'){settings(id);return;}
    if(action==='up'||action==='down'){moveWidget(id,action==='up'?-1:1);return;}
    const next=M.clone(layout),w=next.widgets.find(w=>w.id===id);
    if(action==='duplicate'){if(next.widgets.length>=48){status('A workspace supports up to 48 widgets.',true);return;}next.widgets.push({...M.clone(w),id:crypto.randomUUID(),pinned:false});}
    if(action==='hide')w.hidden=true;
    if(action==='pin')w.pinned=!w.pinned;
    if(action==='remove')next.widgets=next.widgets.filter(w=>w.id!==id);
    setDraft(next);closeDialog();
  }
  function actions(id){const w=layout.widgets.find(w=>w.id===id);
    openDialog(w.title||t(definitions[w.type].title),`<div class="ws-actions">${button('Fullscreen','fullscreen')}${button('View transactions','drill')}${button('Export CSV','csv')}${charts.has(id)?button('Export SVG','svg')+button('Export PNG','png'):''}</div>`+
      (editing?`<hr style="margin:18px 0;border:0;border-top:1px solid var(--border)"><div class="ws-actions">${button('Settings','settings')}${button('Move up','up',w.pinned?'disabled':'')}${button('Move down','down',w.pinned?'disabled':'')}${button('Duplicate','duplicate')}${button('Hide','hide')}${button(w.pinned?'Unpin':'Pin','pin')}${button('Remove','remove')}</div>`:''));
    modal.querySelectorAll('[data-action]').forEach(b=>b.onclick=async()=>{
      const action=b.dataset.action;
      if(action==='fullscreen'){openDialog(w.title||t(definitions[w.type].title),'<div class="ws-fullscreen"><div class="ws-widget-body"></div></div>');dialog.classList.add('is-fullscreen');renderWidget(w,widgetData.get(id)||{error:t('Loading…')},modal.querySelector('.ws-widget-body'),true);}
      else if(action==='drill')drill(w,zoomRanges.get(id)||{});
      else if(action==='csv')await exportCSV(w);
      else if(action==='svg'||action==='png')await exportImage(id,action);
      else widgetAction(id,action);
    });
  }
  function drillFilters(w,extra){let filters=M.clone(effectiveFilters(w));if(['balance','wealth','accounts','assets','waterfall','forecast'].includes(w.type)){filters.categories=[];filters.types=[];}
    if(['categories','treemap','category_trend','calendar','heatmap','radar','recurring'].includes(w.type))filters.types=['expense'];
    if(['cashflow','cumulative','savings','sankey'].includes(w.type))filters.types=(filters.types.length?filters.types:['income','expense']).filter(type=>type!=='transfer');
    return {...filters,...extra};}
  async function drill(w,extra={},page=1){
    const filters=drillFilters(w,extra),drillController=new AbortController();
    openDialog('Filtered transactions',`<p>${esc(t('Loading…'))}</p>`);modalCleanup=()=>drillController.abort();
    try{
      const data=await api('/transactions',json('POST',{filters,page},{signal:drillController.signal}));
      if(drillController.signal.aborted)return;
      modal.innerHTML=`<div class="ws-detail-controls"><span>${data.total} ${esc(t('Transactions'))} · ${data.page}/${data.pages}</span>${button('Export CSV','csv')}${button('Previous','previous',page===1?'disabled':'')}${button('Next','next',page===data.pages?'disabled':'')}</div><div style="overflow:auto"><table class="ws-table"><thead><tr>${['Date','Description','Type','Amount'].map(k=>`<th>${esc(t(k))}</th>`).join('')}</tr></thead><tbody>${data.rows.map(r=>`<tr><td>${esc(r.date.slice(0,16).replace('T',' '))}</td><td>${esc(r.description)}</td><td>${esc(r.type)}</td><td>${esc(money(+r.amount,r.currency))}</td></tr>`).join('')}</tbody></table></div>`;
      modal.querySelector('[data-action=previous]').onclick=()=>drill(w,extra,page-1);modal.querySelector('[data-action=next]').onclick=()=>drill(w,extra,page+1);modal.querySelector('[data-action=csv]').onclick=()=>exportCSV(w,extra);
    }catch(error){if(error.name!=='AbortError')modal.innerHTML=`<p class="ws-error">${esc(error.message)}</p>`;}
  }
  function download(url,name){const link=document.createElement('a');link.href=url;link.download=name;(dialog.open?modal:document.body).append(link);link.click();link.remove();}
  async function exportCSV(w,extra=zoomRanges.get(w.id)||{}){
    try{const response=await fetch(apiBase+'/transactions',{...json('POST',{filters:drillFilters(w,extra),export:'csv'}),headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name="csrf-token"]').content}});
      if(!response.ok)throw new Error((await response.json()).error||t('Export failed'));
      const url=URL.createObjectURL(await response.blob());download(url,'ledger-transactions.csv');setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(error){status(error.message,true);}
  }
  async function exportImage(id,type){const instance=charts.get(id);if(!instance)return;const svg=instance.getDataURL({type:'svg',backgroundColor:getComputedStyle(document.documentElement).getPropertyValue('--paper').trim()});
    if(type==='svg'){const url=URL.createObjectURL(new Blob([instance.renderToSVGString()],{type:'image/svg+xml'}));download(url,'ledger-chart.svg');setTimeout(()=>URL.revokeObjectURL(url),1000);return;}
    try {const image=new Image();image.src=svg;await image.decode();const canvas=document.createElement('canvas');canvas.width=instance.getWidth()*2;canvas.height=instance.getHeight()*2;canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);download(canvas.toDataURL('image/png'),'ledger-chart.png');}
    catch(error){status(error.message,true);}
  }
  function manage(){
    openDialog('Manage workspaces',`<form id="ws-profile-form" class="ws-form"><label class="ws-wide">${esc(t('Name'))}<input name="name" maxlength="80" value="${esc(layout.name)}" required></label><div class="ws-actions ws-wide">${button('Rename','rename')}${button('Duplicate','duplicate')}${button('Set as default','default')}${button('Delete','delete',bootstrap.layouts.length<=1?'disabled':'')}</div></form><hr style="margin:24px 0;border:0;border-top:1px solid var(--border)"><form id="ws-create-form" class="ws-form"><h3 class="ws-wide">${esc(t('Create workspace'))}</h3><label>${esc(t('Name'))}<input name="name" maxlength="80" required></label><label>${esc(t('Preset'))}<select name="preset">${bootstrap.presets.map(p=>`<option value="${p.id}">${esc(t(p.name))}</option>`).join('')}</select></label><div class="ws-actions ws-wide"><button class="ws-button ws-primary" type="submit">${esc(t('Create'))}</button></div></form>`);
    const name=()=>$('ws-profile-form').elements.name.value.trim();
    modal.querySelectorAll('[data-action]').forEach(b=>b.onclick=async()=>{
      if(!name())return;try{
        if(b.dataset.action==='rename'){layout.name=name();await saveLayout(false);}
        if(b.dataset.action==='duplicate'){const created=await api('/workspaces',json('POST',{name:name()+' (copy)',duplicate_id:layout.id}));await reload(created.id);}
        if(b.dataset.action==='default'){bootstrap.preferences=await api('/preferences',json('PATCH',{default_layout_id:layout.id}));updateProfileSelect();}
        if(b.dataset.action==='delete'){if(!confirm(t('Delete this workspace?')))return;await api(`/workspaces/${layout.id}`,{method:'DELETE'});await reload();}
        closeDialog();
      }catch(error){status(error.message,true);}
    });
    $('ws-profile-form').onsubmit=e=>e.preventDefault();
    $('ws-create-form').onsubmit=async e=>{e.preventDefault();const form=e.target;try{const created=await api('/workspaces',json('POST',{name:form.elements.name.value.trim(),preset:form.elements.preset.value}));await reload(created.id);closeDialog();}catch(error){status(error.message,true);}};
  }
  async function reload(id){
    bootstrap=await api('/workspaces');bootstrap.registry.forEach(d=>definitions[d.type]=d);window.ledgerWidgetRegistry=definitions;
    layout=M.clone(bootstrap.layouts.find(l=>l.id===(id||bootstrap.preferences.active_layout_id))||bootstrap.layouts[0]);
    editing=false;dirty=false;history=null;resetData();updateProfileSelect();globalFilters();renderBoard();$('ws-edit').disabled=false;$('ws-manage').disabled=false;
  }
  grid.addEventListener('click',event=>{const b=event.target.closest('[data-action]'),card=b?.closest('[data-widget]');if(!card)return;
    const id=card.dataset.widget;if(b.dataset.action==='actions')actions(id);if(b.dataset.action==='settings')settings(id);
    if(b.dataset.action==='retry'){datasets.delete(filterKey(effectiveFilters(layout.widgets.find(w=>w.id===id))));widgetData.delete(id);scheduleLoad();}
  });
  grid.addEventListener('keydown',e=>{if(e.target.dataset.action==='drag'&&['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();moveWidget(e.target.closest('[data-widget]').dataset.widget,e.key==='ArrowUp'?-1:1);}});
  grid.addEventListener('pointerdown',event=>{
    const handle=event.target.closest('[data-action=drag],[data-action=resize]');if(!handle||!editing||handle.disabled||event.button!==0)return;
    event.preventDefault();const card=handle.closest('[data-widget]'),id=card.dataset.widget,w=layout.widgets.find(w=>w.id===id);if(w.pinned)return;
    handle.setPointerCapture(event.pointerId);const start={x:event.clientX,y:event.clientY,w:w.w,h:w.h},style=getComputedStyle(grid),gap=parseFloat(style.columnGap)||12;
    const cell=(grid.clientWidth-gap*11)/12,row=parseFloat(style.gridAutoRows)||58;let target=null,newW=w.w,newH=w.h,moved=false;
    const move=ev=>{moved=true;if(handle.dataset.action==='resize'){
      newW=Math.max(definitions[w.type].min_w,Math.min(12-w.x,start.w+Math.round((ev.clientX-start.x)/(cell+gap))));
      newH=Math.max(definitions[w.type].min_h,Math.min(definitions[w.type].max_h,start.h+Math.round((ev.clientY-start.y)/(row+gap))));
      card.style.outline='2px solid var(--accent)';card.querySelector('h2').textContent=`${w.title||t(definitions[w.type].title)} · ${newW} × ${newH}`;
    } else {
      card.classList.add('is-dragging');const hit=document.elementFromPoint(ev.clientX,ev.clientY)?.closest('[data-widget]');
      grid.querySelectorAll('.drop-target').forEach(el=>el.classList.remove('drop-target'));
      target=hit&&hit!==card&&!layout.widgets.find(w=>w.id===hit.dataset.widget)?.pinned?hit.dataset.widget:null;
      if(target)hit.classList.add('drop-target');
      if(ev.clientY>innerHeight-70)scrollBy(0,16);else if(ev.clientY<100)scrollBy(0,-16);
    }};
    const finish=ev=>{handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',finish);handle.removeEventListener('pointercancel',cancel);
      if(handle.hasPointerCapture(event.pointerId))handle.releasePointerCapture(event.pointerId);
      if(moved&&handle.dataset.action==='resize')changeWidget(id,item=>{item.w=newW;item.h=newH;});
      else if(target){const next=M.clone(layout);next.widgets=M.move(next.widgets,id,target);setDraft(next);}else renderBoard();};
    const cancel=()=>{target=null;moved=false;finish();};
    handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',finish);handle.addEventListener('pointercancel',cancel);
  });
  $('ws-hidden').onclick=e=>{const b=e.target.closest('[data-id]');if(b)changeWidget(b.dataset.id,w=>w.hidden=false);};
  $('ws-edit').onclick=edit;$('ws-add').onclick=library;$('ws-manage').onclick=manage;$('ws-save').onclick=()=>saveLayout();
  $('ws-cancel').onclick=()=>{if(!dirty||confirm(t('Discard unsaved changes?')))cancelEdit();};
  $('ws-undo').onclick=()=>{layout=history.undo();dirty=true;globalFilters();renderBoard();};
  $('ws-redo').onclick=()=>{layout=history.redo();dirty=true;globalFilters();renderBoard();};
  $('ws-reset').onclick=()=>{if(confirm(t('Restore this preset?'))){const next=M.clone(layout);next.widgets=M.clone(bootstrap.presets.find(p=>p.id===layout.preset).widgets);setDraft(next);}};
  $('ws-refresh').onclick=()=>{resetData();renderBoard();status('Loading…');};
  $('ws-layout').onchange=async()=>{if(editing){status('Save or cancel your draft before switching workspaces.',true);return;}
    try{clearTimeout(filterTimer);const id=+$('ws-layout').value;if(dirty&&!await saveLayout(false))return;bootstrap.preferences=await api('/preferences',json('PATCH',{active_layout_id:id}));await reload(id);}catch(error){status(error.message,true);}
  };
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
  window.addEventListener('pagehide',()=>{controller?.abort();observer.disconnect();resizeObserver.disconnect();disposeCharts();modalChart?.dispose();themeObserver.disconnect();});
  document.addEventListener('keydown',e=>{if(editing&&!dialog.open&&(e.ctrlKey||e.metaKey)&&!['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)){
    if(e.key==='z'){e.preventDefault();e.shiftKey?$('ws-redo').click():$('ws-undo').click();}if(e.key==='y'){e.preventDefault();$('ws-redo').click();}
  }});
  const themeObserver=new MutationObserver(()=>{if(layout)renderBoard();});themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme','data-accent']});
  (async()=>{try{await reload();const preset=new URLSearchParams(location.search).get('preset');
    if(preset&&bootstrap.presets.some(p=>p.id===preset)){let existing=bootstrap.layouts.find(l=>l.preset===preset);if(!existing)existing=await api('/workspaces',json('POST',{name:bootstrap.presets.find(p=>p.id===preset).name,preset}));await api('/preferences',json('PATCH',{active_layout_id:existing.id}));await reload(existing.id);}
  }catch(error){status(error.message,true);grid.innerHTML=`<div class="ws-error" style="grid-column:1/-1">${esc(error.message)} ${button('Retry','reload')}</div>`;grid.querySelector('[data-action=reload]').onclick=()=>location.reload();}})();
})();
