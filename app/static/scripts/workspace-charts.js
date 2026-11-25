/* ECharts adapters: every renderer consumes the same server-aggregated dataset. */
(function () {
  'use strict';
  const M=window.LedgerWorkspaceModel;
  const css=name=>getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number=value=>new Intl.NumberFormat(window.ledgerI18n?.locale||'en-US',{maximumFractionDigits:1,notation:'compact'}).format(value);
  const sum=values=>values.reduce((a,b)=>a+b,0);
  function spark(values,color) {
    const min=Math.min(0,...values),max=Math.max(1,...values),range=max-min;
    return `<svg class="ws-spark" viewBox="0 0 200 28" preserveAspectRatio="none" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="1.5" points="${values.map((v,i)=>`${i*200/Math.max(1,values.length-1)},${26-(v-min)/range*24}`).join(' ')}"/></svg>`;
  }
  function chart(body,w,d,{t,money,onDrill,onLegend,onZoom}) {
    const c=w.config,kind=w.type,rows=M.aggregate(d.daily,c.interval);
    const palette=c.palette==='accessible'?['#0072b2','#d55e00','#009e73','#cc79a7','#e69f00','#56b4e9']:
      c.palette==='mono'?[css('--text'),css('--muted'),css('--info'),css('--chart-blue')]:
      ['--income','--expense','--chart-blue','--chart-violet','--warning','--chart-teal','--chart-rose','--chart-orange'].map(css);
    const themeText=css('--text'), muted=css('--muted'), border=css('--border');
    const empty=(title='No matching transactions',description='Try another period or change the filters.')=>{
      body.innerHTML=`<div class="ws-empty"><strong>${esc(t(title))}</strong>${esc(t(description))}</div>`;return null;
    };
    if(window.ledgerPreferences?.hide_amounts)return empty('Amounts are hidden','Change visibility in your profile to view financial charts.');
    if(kind==='summary') {
      const s=d.summary;
      const kpis=[['Income',s.income,'income',s.previous.income],['Expenses',s.expense,'expense',s.previous.expense],
        ['Net savings',s.net,'net',s.previous.income-s.previous.expense],['Average transaction',s.average,null,null]];
      body.innerHTML='<div class="ws-kpis">'+kpis.map(([name,value,key,prev])=>{
        const change=prev===0?(value===0?'0%':'—'):prev==null?'':`${((value-prev)/Math.abs(prev)*100).toFixed(1)}%`;
        return `<div class="ws-kpi"><div class="ws-kpi-label">${esc(t(name))}</div><div class="ws-kpi-value ${key==='income'?'ws-positive':key==='expense'?'ws-negative':''}">${esc(money(value,d.currency))}</div><div class="ws-kpi-note">${key&&d.filters.comparison!=='none'?esc(change+' · '+t('Previous period')):esc(s.count+' '+t('Transactions'))}</div>${spark(rows.map(r=>key?r[key]:r.count?(r.income+r.expense+r.transfer)/r.count:0),key==='expense'?palette[1]:palette[0])}</div>`;
      }).join('')+'</div>'; return null;
    }
    if(kind==='transactions') {
      if(!d.points.length)return empty();
      body.innerHTML=`<table class="ws-table"><thead><tr><th>${esc(t('Date'))}</th><th>${esc(t('Description'))}</th><th>${esc(t('Amount'))}</th></tr></thead><tbody>`+
        d.points.slice(0,20).map(p=>`<tr><td>${esc(p.date.slice(0,10))}</td><td><button data-tx="${p.id}">${esc(p.description||p.category)}</button><div class="ws-muted">${esc(p.account)} · ${esc(p.category)}</div></td><td class="${p.type==='income'?'ws-positive':'ws-negative'}">${esc(money(p.original_amount,p.currency))}</td></tr>`).join('')+'</tbody></table>';
      body.querySelectorAll('[data-tx]').forEach(b=>b.addEventListener('click',()=>{const p=d.points.find(p=>p.id===+b.dataset.tx);onDrill({period:'custom',start:p.date.slice(0,10),end:p.date.slice(0,10),categories:[p.category_id],types:[p.type],...(p.account_id?{accounts:[p.account_id]}:{})});}));
      return null;
    }
    if(kind==='insights') {
      if(!d.summary.count)return empty();
      const s=d.summary,top=d.categories[0];
      const statements=[`${t('Net savings')}: ${money(s.net,d.currency)}${s.savings_rate==null?'':` (${s.savings_rate}%)`}.`,
        `${t('Average transaction')}: ${money(s.average,d.currency)} · ${s.count} ${t('Transactions')}.`];
      if(top&&top.value>0)statements.push(`${t('Spending by category')}: ${top.name} · ${money(top.value,d.currency)} (${s.expense?(top.value/s.expense*100).toFixed(1):0}%).`);
      if(d.filters.comparison!=='none')statements.push(`${t('Expenses')}: ${money(s.expense-s.previous.expense,d.currency)} ${t('vs previous period')}.`);
      body.innerHTML=`<div class="ws-insights"><div class="ws-muted">${esc(t('Rules-based observations'))}</div>${statements.map(s=>`<p>${esc(s)}</p>`).join('')}<button class="ws-button" data-ai>${esc(t('Open AI assistant'))}</button></div>`;
      body.querySelector('[data-ai]').onclick=()=>document.getElementById('aiEntrypointLauncher')?.click();
      return null;
    }
    if(!window.echarts) return empty('Charts unavailable','Reload the page to load the chart library.');
    if(!d.summary.count&&!['balance','wealth','accounts','assets','waterfall','budgets'].includes(kind))return empty();
    if(['balance','wealth','accounts','assets','waterfall'].includes(kind)&&!d.accounts.length)return empty('No accounts','Create an account to track your capital.');
    if(kind==='forecast'&&!d.forecast.length)return empty('Not enough history','A forecast needs at least 14 calendar days of recorded history.');
    if(kind==='budgets'&&!d.budgets.length)return empty('No active budgets','Create a budget or change the category filters.');
    if(kind==='budgets'&&d.budgets.some(b=>b.error))return empty('Budget rates unavailable',d.budgets.filter(b=>b.error).map(b=>`${b.name}: ${b.error}`).join(' '));
    const host=document.createElement('div');host.className='ws-chart';body.replaceChildren(host);
    host.setAttribute('role','img');host.setAttribute('aria-label',t(w.title||window.ledgerWidgetRegistry?.[kind]?.title||kind));
    const instance=echarts.init(host,null,{renderer:'svg'});
    let option={animation:c.animation&&!window.ledgerPreferences?.reduced_motion&&!matchMedia('(prefers-reduced-motion: reduce)').matches,animationDuration:250,
      color:palette,backgroundColor:'transparent',textStyle:{fontFamily:'system-ui, sans-serif',color:themeText,fontSize:10},
      aria:{enabled:true,decal:{show:c.palette==='accessible'}},
      tooltip:{trigger:'axis',renderMode:'richText',confine:true,backgroundColor:css('--paper'),borderColor:border,textStyle:{color:themeText,fontSize:11}},
      grid:{left:16,right:22,top:35,bottom:48,containLabel:true},
      legend:{show:c.legend,top:0,type:'scroll',textStyle:{color:muted,fontSize:10},selected:Object.fromEntries((c.hidden_series||[]).map(n=>[n,false]))},
      xAxis:{type:'category',data:rows.map(r=>r.date),axisLabel:{color:muted,hideOverlap:true},axisLine:{lineStyle:{color:border}},axisTick:{show:false}},
      yAxis:{type:'value',axisLabel:{color:muted,formatter:v=>number(v)+(c.percent?'%':'')},splitLine:{lineStyle:{color:border,type:'dashed'}}},series:[]};
    const lineSeries=(name,values,type='line',extra={})=>({name:t(name),type,data:values,showSymbol:false,
      lineStyle:{width:2},emphasis:{focus:'series'},label:{show:c.labels,position:'top',formatter:p=>number(p.value)},
      ...(type==='line'&&c.chart==='area'?{areaStyle:{opacity:.12}}:{}),
      ...(c.average?{markLine:{silent:true,symbol:'none',label:{formatter:p=>number(p.value)},data:[{type:'average',name:t('Average transaction')}]}}:{}),...extra});
    const timeline=['balance','wealth','accounts','cashflow','cumulative','savings','category_trend'].includes(kind);
    if(timeline) {
      option.dataZoom=[{type:'inside',filterMode:'none'},{type:'slider',height:14,bottom:7,borderColor:border,textStyle:{color:muted},brushSelect:true}];
      if(['balance','wealth'].includes(kind))option.series=[lineSeries('Balance',rows.map(r=>r.balance),'line',kind==='wealth'?{areaStyle:{opacity:.15}}:{})];
      else if(kind==='accounts')option.series=d.accounts.map(a=>lineSeries(a.name,rows.map(r=>({value:r.accounts[a.id]||0,accountId:a.id})),c.chart==='bar'?'bar':'line',c.chart==='stacked-area'?{stack:'accounts',areaStyle:{opacity:.2}}:{}));
      else if(kind==='category_trend')option.series=d.categories.filter(cat=>cat.value>0).map(cat=>lineSeries(cat.name,rows.map(r=>({value:r.categories[cat.id]||0,categoryId:cat.id})),c.chart==='line'?'line':'bar',c.chart==='stacked-bar'?{stack:'expenses'}:{}));
      else if(kind==='savings'){let total=0;option.series=[lineSeries('Net savings',rows.map(r=>total+=r.net))];}
      else option.series=['income','expense'].map((key,index)=>{let total=0;const cumulative=c.cumulative||kind==='cumulative';
        return lineSeries(index?'Expenses':'Income',rows.map(r=>cumulative?(total+=r[key]):r[key]),c.chart==='bar'?'bar':'line');});
      if(c.percent&&['cashflow','category_trend'].includes(kind)) {
        const totals=rows.map((_,i)=>sum(option.series.map(s=>typeof s.data[i]==='object'?s.data[i].value:s.data[i])));
        option.series.forEach(s=>{s.data=s.data.map((v,i)=>{const n=typeof v==='object'?v.value:v;const value=totals[i]?n/totals[i]*100:0;return typeof v==='object'?{...v,value}:value;});});
        option.yAxis.max=100;
      }
    } else if(['categories','treemap','assets','recurring','currencies'].includes(kind)) {
      let values=kind==='assets'?d.accounts.map(a=>({name:a.name,value:a.balance,accountId:a.id})):kind==='recurring'?d.recurring.map(r=>({...r,name:t(r.name)})):
        kind==='currencies'?d.currencies:d.categories.filter(r=>r.value>0).map(r=>({...r,categoryId:r.id,children:r.children.map(ch=>({...ch,categoryId:r.id}))}));
      if(!values.length||values.every(v=>v.value===0))return instance.dispose(),empty();
      if(c.percent){const total=sum(values.map(v=>Math.abs(v.value)));const scale=v=>({...v,value:total?v.value/total*100:0,...(v.children?{children:v.children.map(scale)}:{})});values=values.map(scale);}
      option.tooltip.trigger='item';delete option.xAxis;delete option.yAxis;delete option.grid;
      if(c.chart==='treemap')option.series=[{type:'treemap',data:values,roam:false,nodeClick:false,breadcrumb:{show:false},leafDepth:2,
        upperLabel:{show:true,height:24,color:themeText},label:{show:true,formatter:p=>p.name+(c.labels?'\n'+number(p.value):'')},
        levels:[{itemStyle:{borderColor:css('--paper'),borderWidth:2,gapWidth:2}},{itemStyle:{borderColor:css('--paper'),borderWidth:1,gapWidth:1}}]}];
      else if(c.chart==='donut'&&values.every(v=>v.value>=0))option.series=[{type:'pie',radius:['44%','70%'],center:['50%','55%'],avoidLabelOverlap:true,
        data:values,label:{show:c.labels,color:themeText,formatter:p=>`${p.name}\n${c.percent?p.percent.toFixed(1)+'%':number(p.value)}`},itemStyle:{borderColor:css('--paper'),borderWidth:2}}];
      else {option.grid={left:16,right:35,top:15,bottom:20,containLabel:true};option.legend.show=false;
        option.xAxis={type:'value',axisLabel:{color:muted,formatter:number},splitLine:{lineStyle:{color:border}}};
        option.yAxis={type:'category',data:values.map(v=>v.name),inverse:true,axisLabel:{color:muted,width:90,overflow:'truncate'},axisTick:{show:false},axisLine:{show:false}};
        option.series=[{type:'bar',data:values,barMaxWidth:24,label:{show:c.labels,position:'right',color:themeText,formatter:p=>number(p.value)}}];}
    } else if(kind==='waterfall') {
      const s=d.summary,starts=[0,s.opening,s.opening+s.account_income,s.opening+s.account_income-s.account_expense,0];
      const ends=[s.opening,s.opening+s.account_income,s.opening+s.account_income-s.account_expense,s.closing,s.closing];
      option.xAxis.data=['Opening','Income','Expenses','Transfers','Closing'].map(t);option.legend.show=false;
      option.series=[{type:'custom',data:starts.map((v,i)=>[i,v,ends[i]]),encode:{x:0,y:[1,2]},
        renderItem:(params,api)=>{const x=api.value(0),a=api.coord([x,api.value(1)]),b=api.coord([x,api.value(2)]),width=api.size([1,0])[0]*.56;
          return {type:'rect',shape:echarts.graphic.clipRectByRect({x:a[0]-width/2,y:Math.min(a[1],b[1]),width,height:Math.max(1,Math.abs(a[1]-b[1]))},params.coordSys),style:{fill:x===0||x===4?palette[2]:api.value(2)>=api.value(1)?palette[0]:palette[1]}};},
        tooltip:{formatter:p=>`${option.xAxis.data[p.data[0]]}: ${money(p.data[0]===0||p.data[0]===4?p.data[2]:p.data[2]-p.data[1],d.currency)}`}}];
    } else if(kind==='sankey') {
      delete option.xAxis;delete option.yAxis;delete option.grid;option.legend.show=false;option.tooltip.trigger='item';
      const s=d.summary,nodes=[{name:t('Cash pool')}],links=[],pool=t('Cash pool');
      d.sources.filter(s=>s.value>0).forEach((s,i)=>{const name=`${t('Income')} · ${s.name}`;nodes.push({name,categoryId:s.id,kind:'income'});links.push({source:name,target:pool,value:s.value});});
      d.categories.filter(s=>s.value>0).forEach(s=>{const name=`${t('Expenses')} · ${s.name}`;nodes.push({name,categoryId:s.id,kind:'expense'});links.push({source:pool,target:name,value:s.value});});
      if(s.expense>s.income){nodes.push({name:t('Funding gap')});links.push({source:t('Funding gap'),target:pool,value:s.expense-s.income});}
      if(s.income>s.expense){nodes.push({name:t('Retained')});links.push({source:pool,target:t('Retained'),value:s.income-s.expense});}
      if(!links.length)return instance.dispose(),empty();
      option.series=[{type:'sankey',left:10,right:100,top:15,bottom:15,nodeWidth:12,nodeGap:14,draggable:false,
        data:nodes,links,lineStyle:{color:'source',opacity:.22},label:{color:themeText,fontSize:10,width:100,overflow:'truncate'},emphasis:{focus:'adjacency'}}];
    } else if(kind==='radar') {
      delete option.xAxis;delete option.yAxis;delete option.grid;
      const cats=d.categories.slice(0,10);
      if(!cats.length)return instance.dispose(),empty();
      const currentTotal=sum(cats.map(x=>x.value)),previousTotal=sum(cats.map(x=>x.previous));
      const values=cats.map(x=>c.percent?currentTotal?x.value/currentTotal*100:0:x.value),previous=cats.map(x=>c.percent?previousTotal?x.previous/previousTotal*100:0:x.previous);
      option.radar={indicator:cats.map((x,i)=>({name:x.name,max:Math.max(1,values[i],previous[i])*1.15})),radius:'62%',center:['50%','57%'],
        axisName:{color:muted,fontSize:10,width:80,overflow:'truncate'},splitArea:{show:false},splitLine:{lineStyle:{color:border}},axisLine:{lineStyle:{color:border}}};
      option.tooltip.trigger='item';option.series=[{type:'radar',data:[{name:t('Current'),value:values},...(c.compare&&d.filters.comparison!=='none'?[{name:t('Previous'),value:previous}]:[])],areaStyle:{opacity:.08}}];
    } else if(kind==='scatter') {
      option.xAxis={type:'time',axisLabel:{color:muted},axisLine:{lineStyle:{color:border}}};option.tooltip.trigger='item';
      option.dataZoom=[{type:'inside'},{type:'slider',height:14,bottom:7}];
      option.series=['income','expense','transfer'].map((type,i)=>({type:'scatter',name:t(['Income','Expenses','Transfers'][i]),symbolSize:7,
        data:d.points.filter(p=>p.type===type).map(p=>({value:[p.date,p.amount],point:p})),
        tooltip:{formatter:p=>`${p.data.point.description||p.data.point.category}\n${p.data.point.date}\n${money(p.data.point.amount,d.currency)}`}}));
    } else if(kind==='histogram') {
      option.legend.show=false;option.xAxis.data=d.histogram.map(b=>`${number(b.low)}–${number(b.high)}`);
      option.yAxis.minInterval=1;option.series=[{type:'bar',data:d.histogram.map(b=>b.count),barCategoryGap:'4%',label:{show:c.labels,position:'top',color:themeText}}];
    } else if(kind==='calendar') {
      delete option.xAxis;delete option.yAxis;delete option.grid;option.legend.show=false;
      const years=[...new Set(d.daily.map(v=>v.date.slice(0,4)))];
      host.style.minWidth='560px';host.style.height=Math.max(200,years.length*170+35)+'px';instance.resize();
      option.tooltip={...option.tooltip,trigger:'item',formatter:p=>`${p.value[0]}\n${money(p.value[1],d.currency)}`};
      option.visualMap={min:0,max:Math.max(1,...d.daily.map(r=>r.expense)),show:false,inRange:{color:[css('--tag-bg'),palette[0]]}};
      option.calendar=years.map((year,i)=>({top:30+i*170,left:45,right:20,range:year,cellSize:['auto',15],
        itemStyle:{color:css('--bg'),borderWidth:2,borderColor:css('--paper')},splitLine:{lineStyle:{color:border}},dayLabel:{firstDay:1,color:muted,nameMap:['Su','Mo','Tu','We','Th','Fr','Sa']},monthLabel:{color:muted},yearLabel:{color:muted}}));
      option.series=years.map((year,i)=>({type:'heatmap',coordinateSystem:'calendar',calendarIndex:i,data:d.daily.filter(r=>r.date.startsWith(year)).map(r=>[r.date,r.expense])}));
    } else if(kind==='heatmap') {
      const months=[...new Set(d.daily.map(v=>v.date.slice(0,7)))],cells=new Map();
      d.daily.forEach(r=>{const weekday=(new Date(r.date+'T00:00:00Z').getUTCDay()+6)%7,key=months.indexOf(r.date.slice(0,7))+','+weekday;cells.set(key,(cells.get(key)||0)+r.expense);});
      const values=[...cells].map(([k,v])=>{const [y,x]=k.split(',').map(Number);return [x,y,v];});
      option.legend.show=false;option.xAxis={type:'category',data:['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(t),axisLabel:{color:muted}};
      option.yAxis={type:'category',data:months,axisLabel:{color:muted}};
      option.visualMap={show:false,min:0,max:Math.max(1,...values.map(v=>v[2])),inRange:{color:[css('--tag-bg'),palette[0]]}};
      option.tooltip.trigger='item';option.series=[{type:'heatmap',data:values,label:{show:c.labels,color:themeText,formatter:p=>number(p.value[2])}}];
    } else if(kind==='forecast') {
      option.xAxis.data=d.forecast.map(r=>r.date);
      option.series=[{type:'custom',name:t('Indicative range'),silent:true,data:d.forecast.slice(1).map((r,i)=>[i,i+1,d.forecast[i].low,d.forecast[i].high,r.low,r.high]),
        renderItem:(params,api)=>({type:'polygon',shape:{points:[api.coord([api.value(0),api.value(2)]),api.coord([api.value(0),api.value(3)]),api.coord([api.value(1),api.value(5)]),api.coord([api.value(1),api.value(4)])]},style:{fill:palette[0],opacity:.12}}),encode:{x:[0,1],y:[2,3,4,5]}},
        lineSeries('Projected',d.forecast.map(r=>r.value)),lineSeries('Lower range',d.forecast.map(r=>r.low),'line',{lineStyle:{type:'dashed',width:1}}),lineSeries('Upper range',d.forecast.map(r=>r.high),'line',{lineStyle:{type:'dashed',width:1}})];
    } else if(kind==='budgets') {
      option.xAxis={type:'value',axisLabel:{color:muted,formatter:number},splitLine:{lineStyle:{color:border}}};
      option.yAxis={type:'category',inverse:true,data:d.budgets.map(b=>b.name),axisLabel:{color:muted,width:90,overflow:'truncate'}};
      option.series=[{name:t('Limit'),type:'bar',data:d.budgets.map(b=>b.limit),barWidth:22,itemStyle:{color:css('--tag-bg')}},
        {name:t('Spent'),type:'bar',barGap:'-100%',barWidth:12,data:d.budgets.map(b=>({value:b.spent,itemStyle:{color:b.spent>b.limit?palette[1]:palette[0]}}))},
        {name:t('Limit marker'),type:'scatter',symbol:'rect',symbolSize:[3,26],itemStyle:{color:themeText},data:d.budgets.map((b,i)=>[b.limit,i])},
        {name:t('Projected'),type:'scatter',symbol:'diamond',symbolSize:9,data:d.budgets.map((b,i)=>[b.projected,i])}];
    }
    instance.setOption(option);
    instance.on('legendselectchanged',event=>onLegend(Object.entries(event.selected).filter(([,v])=>!v).map(([k])=>k)));
    instance.on('datazoom',()=>{
      const zoom=instance.getOption().dataZoom?.[0];
      if(zoom&&timeline){const left=Math.floor((rows.length-1)*zoom.start/100),right=Math.ceil((rows.length-1)*zoom.end/100);onZoom({period:'custom',start:rows[left].start,end:rows[right].end});}
    });
    instance.on('click',p=>{
      if(kind==='budgets'){const b=d.budgets[p.dataIndex];onDrill({period:'custom',start:b.start,end:b.end,categories:b.categories,types:['expense']});return;}
      if(p.data?.point){const tx=p.data.point;onDrill({period:'custom',start:tx.date.slice(0,10),end:tx.date.slice(0,10),categories:[tx.category_id],types:[tx.type],...(tx.account_id?{accounts:[tx.account_id]}:{})});return;}
      if(kind==='calendar'){onDrill({period:'custom',start:p.value[0],end:p.value[0],types:['expense']});return;}
      if(kind==='assets'&&p.data?.accountId){onDrill({accounts:[p.data.accountId]});return;}
      if(kind==='sankey'&&p.data?.categoryId){onDrill({categories:[p.data.categoryId],types:[p.data.kind]});return;}
      if(timeline){const r=rows[p.dataIndex];if(r)onDrill({period:'custom',start:r.start,end:r.end,
        ...(p.data?.categoryId?{categories:[p.data.categoryId],types:['expense']}:{}),
        ...(p.data?.accountId?{accounts:[p.data.accountId]}:{}),
        ...(['cashflow','cumulative'].includes(kind)?{types:[p.seriesName===t('Income')?'income':'expense']}:{}),
      });return;}
      if(p.data?.categoryId)onDrill({categories:[p.data.categoryId],types:['expense']});
    });
    return instance;
  }
  window.LedgerWorkspaceCharts={render:chart,escape:esc};
})();
