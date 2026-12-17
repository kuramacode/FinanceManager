/* Run against tests/workspace_ui_server.py, with Playwright installed separately. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium,firefox}=require(process.env.PLAYWRIGHT_PATH||'./.tmp/browser-tools/node_modules/playwright');
const base=process.env.LEDGER_TEST_URL||'http://127.0.0.1:5016';
const output='tests/.tmp/workspace-ui';fs.mkdirSync(output,{recursive:true});
const engines=process.env.LEDGER_BROWSER?[process.env.LEDGER_BROWSER]:['chromium','firefox'];
(async()=>{for(const engine of engines){
 const browser=await ({chromium,firefox}[engine]).launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1050}});page.setDefaultTimeout(15000);
  await page.route('https://**/*',route=>route.abort());
  const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.accept());
  let requests=0;page.on('request',r=>{if(r.url().endsWith('/api/dashboard/analytics'))requests++;});
  await page.goto(base+'/login');await page.locator('[name=username]').fill('alice');await page.locator('[name=password]').fill('original-pass-123');
  await Promise.all([page.waitForURL('**/dashboard'),page.locator('form:has([name=username]) [type=submit]').click()]);
  await page.evaluate(async()=>{const headers={'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content};
    const boot=await (await fetch('/api/dashboard/workspaces')).json(),row=boot.layouts[0],id=row.id;row.widgets=boot.presets.find(p=>p.id==='overview').widgets;row.name='Overview';row.preset='overview';row.filters={period:'30d',currency:'USD'};delete row.id;
    await fetch('/api/dashboard/workspaces/'+id,{method:'PUT',headers,body:JSON.stringify(row)});
    await fetch('/api/dashboard/preferences',{method:'PATCH',headers,body:JSON.stringify({active_layout_id:id,default_layout_id:id})});
    for(const l of boot.layouts.slice(1))await fetch('/api/dashboard/workspaces/'+l.id,{method:'DELETE',headers});
  });
  requests=0;const start=Date.now();await page.reload();
  await page.locator('.ws-kpi-value').first().waitFor();
  const initialMs=Date.now()-start;
  await page.screenshot({path:`${output}/${engine}-overview.png`,fullPage:true});
  assert.equal(await page.locator('.ws-widget').count(),7);
  assert.equal(await page.locator('.ws-error').count(),0);
  assert(requests<=2,`Initial widgets should share an analytics request: ${requests}`);
  // Draft changes, duplicate, resize, hide/show, undo/redo and persistence.
  await page.locator('#ws-edit').click();
  await page.locator('[data-kind=summary] [data-action=actions]').click();await page.locator('#ws-dialog [data-action=pin]').click();
  const cash=page.locator('[data-kind=cashflow]');
  await cash.locator('[data-action=settings]').click();
  await page.locator('#ws-settings [name=title]').fill('Cash flow QA');
  await page.locator('#ws-settings [name=w]').fill('8');
  await page.locator('#ws-settings [name=interval]').selectOption('week');
  await page.locator('#ws-settings [type=submit]').click();
  await page.locator('#ws-undo').click();assert.equal(await cash.locator('h2').innerText(),'Income & expenses');
  await page.locator('#ws-redo').click();assert.equal(await cash.locator('h2').innerText(),'Cash flow QA');
  await cash.locator('[data-action=actions]').click();await page.locator('#ws-dialog [data-action=duplicate]').click();
  assert.equal(await page.locator('[data-kind=cashflow]').count(),2);
  const copied=page.locator('[data-kind=cashflow]').last();
  await copied.locator('[data-action=actions]').click();await page.locator('#ws-dialog [data-action=hide]').click();
  assert.equal(await page.locator('[data-kind=cashflow]').count(),1);
  await page.locator('#ws-hidden [data-action=show]').click();assert.equal(await page.locator('[data-kind=cashflow]').count(),2);
  // Real pointer drag and resize, with collision checks after every commit.
  const from=page.locator('[data-kind=categories] [data-action=drag]');await from.scrollIntoViewIfNeeded();
  const a=await from.boundingBox(),target=await page.locator('[data-kind=balance]').boundingBox();
  await page.mouse.move(a.x+a.width/2,a.y+a.height/2);await page.mouse.down();await page.mouse.move(target.x+target.width/2,target.y+35,{steps:12});await page.mouse.up();
  const resize=page.locator('[data-kind=categories] [data-action=resize]');await resize.scrollIntoViewIfNeeded();const rb=await resize.boundingBox();
  await page.mouse.move(rb.x+10,rb.y+10);await page.mouse.down();await page.mouse.move(rb.x+10,rb.y+80,{steps:8});await page.mouse.up();
  const checkOverlap=()=>page.evaluate(()=>{const rects=[...document.querySelectorAll('.ws-widget')].map(el=>el.getBoundingClientRect());return rects.some((a,i)=>rects.some((b,j)=>j>i&&a.left<b.right-1&&a.right>b.left+1&&a.top<b.bottom-1&&a.bottom>b.top+1));});
  assert.equal(await checkOverlap(),false);
  await page.locator('#ws-save').click();await page.locator('#ws-editor').waitFor({state:'hidden'});
  await page.reload();await page.locator('.ws-kpi-value').first().waitFor();assert.equal(await page.locator('[data-kind=cashflow]').count(),2);
  assert.equal(await page.locator('[data-kind=cashflow] h2').first().innerText(),'Cash flow QA');
  await page.locator('#ws-edit').click();await page.locator('#ws-add').click();await page.locator('#ws-search').fill('Savings trend');
  assert.equal(await page.locator('.ws-library-card').count(),1);await page.locator('[data-add=savings]').click();await page.locator('#ws-dialog-close').click();
  assert.equal(await page.locator('[data-kind=savings]').count(),1);await page.locator('#ws-cancel').click();assert.equal(await page.locator('[data-kind=savings]').count(),0);
  // Global and independent filters; a local income-only widget must stay independent.
  await page.locator('#ws-edit').click();await page.locator('[data-kind=cashflow]').last().locator('[data-action=settings]').click();
  await page.locator('#ws-settings [name=global_filters]').uncheck();
  await page.locator('#ws-local-filters details').filter({has:page.locator('[data-group=types]')}).locator('summary').click();
  await page.locator('#ws-local-filters [data-group=types][value=income]').check();
  await page.locator('#ws-settings [type=submit]').click();await page.locator('#ws-save').click();await page.locator('#ws-editor').waitFor({state:'hidden'});
  await page.locator('#ws-filters [data-filter=period]').selectOption('90d');
  await page.waitForFunction(()=>document.getElementById('ws-status').textContent.includes('Workspace saved'));
  await page.locator('[data-kind=cashflow]').last().scrollIntoViewIfNeeded();
  await page.locator('[data-kind=cashflow]').last().locator('.ws-chart svg').waitFor();
  assert((await page.locator('[data-kind=cashflow]').last().locator('.ws-widget-subtitle').innerText()).includes('Independent filters'));
  // CSV, chart export, fullscreen, and drill-down.
  await page.locator('[data-kind=categories]').scrollIntoViewIfNeeded();await page.locator('[data-kind=categories] .ws-chart svg').waitFor();
  await page.locator('[data-kind=categories] [data-action=actions]').click();
  let downloadPromise=page.waitForEvent('download');await page.locator('#ws-dialog [data-action=svg]').click();let download=await downloadPromise;assert(download.suggestedFilename().endsWith('.svg'));
  downloadPromise=page.waitForEvent('download');await page.locator('#ws-dialog [data-action=png]').click();download=await downloadPromise;assert(download.suggestedFilename().endsWith('.png'));
  await page.locator('#ws-dialog [data-action=fullscreen]').click();await page.locator('.ws-fullscreen svg').waitFor();
  assert(await page.locator('#ws-dialog').evaluate(el=>el.getBoundingClientRect().width>innerWidth*.95));await page.locator('#ws-dialog-close').click();
  await page.locator('[data-kind=categories] [data-action=actions]').click();await page.locator('#ws-dialog [data-action=drill]').click();await page.locator('.ws-detail-controls').waitFor();
  downloadPromise=page.waitForEvent('download');await page.locator('#ws-dialog [data-action=csv]').click();download=await downloadPromise;assert(download.suggestedFilename().endsWith('.csv'));await page.locator('#ws-dialog-close').click();
  // Construct all registry entries through the real API for renderer and load tests.
  const allId=await page.evaluate(async()=>{
   const csrf=document.querySelector('meta[name=csrf-token]').content,headers={'Content-Type':'application/json','X-CSRF-Token':csrf};
   const boot=await (await fetch('/api/dashboard/workspaces')).json();
   const created=await (await fetch('/api/dashboard/workspaces',{method:'POST',headers,body:JSON.stringify({name:'All visualizations '+Date.now(),preset:'custom'})})).json();
   const template=boot.presets.flatMap(p=>p.widgets);created.widgets=boot.registry.map(d=>{const original=template.find(w=>w.type===d.type)||{config:{chart:d.charts[0],global_filters:true,filters:{},interval:'month',palette:'ledger',legend:true,labels:false,average:false,compare:false,cumulative:false,percent:false,compact:false,animation:false,hidden_series:[]}};return {...JSON.parse(JSON.stringify(original)),id:crypto.randomUUID(),type:d.type,title:'',x:0,y:0,w:6,h:5,hidden:false,pinned:false};});
   created.widgets=LedgerWorkspaceModel.pack(created.widgets);created.filters={period:'90d',currency:'USD'};const id=created.id;delete created.id;
   const saved=await fetch('/api/dashboard/workspaces/'+id,{method:'PUT',headers,body:JSON.stringify(created)});if(!saved.ok)throw new Error(await saved.text());return id;
  });
  await page.reload();await page.waitForFunction(()=>document.querySelectorAll('.ws-widget').length===24);
  const renderStart=Date.now();
  for(let i=0;i<24;i++){const card=page.locator('.ws-widget').nth(i);await card.scrollIntoViewIfNeeded();await card.locator('.ws-widget-body').filter({hasNot:page.locator('.ws-skeleton')}).waitFor();}
  const allRenderMs=Date.now()-renderStart;
  assert.equal(await page.locator('.ws-error').count(),0);
  assert.equal(await checkOverlap(),false);
  const chartCount=await page.locator('.ws-chart svg').count();assert(chartCount>=20,`Expected >=20 chart renderers, got ${chartCount}`);
  // Exercise compatible render modes and display options against the same real dataset.
  const variations=await page.evaluate(async()=>{
    const csrf=document.querySelector('meta[name=csrf-token]').content,headers={'Content-Type':'application/json','X-CSRF-Token':csrf};
    const result=await (await fetch('/api/dashboard/analytics',{method:'POST',headers,body:JSON.stringify({queries:[{key:'all',filters:{period:'90d',currency:'USD'}}]})})).json();
    const boot=await (await fetch('/api/dashboard/workspaces')).json(),data=result.results.all.data;
    const container=document.createElement('div');container.style.cssText='width:650px;height:400px;position:fixed;left:0;top:0';document.body.append(container);let count=0;
    try{for(const definition of boot.registry){if(['summary','insights','transactions'].includes(definition.type))continue;
      for(const chart of definition.charts){const w={id:'qa',type:definition.type,config:{chart,interval:'week',palette:'accessible',legend:true,labels:true,average:true,compare:true,cumulative:false,percent:['categories','assets','recurring','cashflow','category_trend','radar'].includes(definition.type),animation:false,hidden_series:[]}};
       const instance=LedgerWorkspaceCharts.render(container,w,data,{t:x=>x,money:(v,c)=>v+' '+c,onDrill:()=>{},onLegend:()=>{},onZoom:()=>{}});if(instance){instance.dispose();count++;}
      }
    }}finally{container.remove();}return count;
  });
  assert(variations>=30);
  await page.evaluate(()=>document.documentElement.dataset.theme='dark');await page.locator('[data-kind=histogram]').scrollIntoViewIfNeeded();await page.locator('[data-kind=histogram] svg').waitFor();
  await page.waitForFunction(()=>!document.querySelector('.ws-skeleton'));
  await page.screenshot({path:`${output}/${engine}-dark.png`,fullPage:true});
  await page.setViewportSize({width:390,height:844});await page.evaluate(()=>scrollTo(0,0));
  await page.locator('.ws-kpi-value').first().waitFor();
  await page.screenshot({path:`${output}/${engine}-mobile.png`,fullPage:true});
  await page.screenshot({path:`${output}/${engine}-mobile-top.png`});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false,'Mobile document overflow');
  assert.equal(await checkOverlap(),false);
  assert.deepEqual(errors,[]);
  const report={engine,initialMs,allRenderMs,chartCount,variations,analyticsRequests:requests,consoleErrors:errors};fs.writeFileSync(`${output}/${engine}-metrics.json`,JSON.stringify(report,null,2));console.log(report);
 }finally{await browser.close();}
}})().catch(error=>{console.error(error);process.exit(1);});
