// Browser integration checks against the isolated profile_ui_server fixture.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require(process.env.PLAYWRIGHT_PATH || 'playwright');
const base = process.env.LEDGER_TEST_URL || 'http://127.0.0.1:5014';
const output = process.env.LEDGER_TEST_OUTPUT || 'tests/.tmp/profile-ui';
fs.mkdirSync(output,{recursive:true});
(async () => {
 const browser = await chromium.launch({channel:process.env.LEDGER_BROWSER_CHANNEL || 'msedge',headless:true});
 try {
 const page = await browser.newPage({viewport:{width:1440,height:1000}});
 page.setDefaultTimeout(10000);
 const errors=[]; page.on('pageerror',error=>errors.push(error.message));
 await page.goto(base+'/login');
 await page.locator('[name=username]').fill('alice'); await page.locator('[name=password]').fill('original-pass-123');
 await Promise.all([page.waitForURL('**/dashboard'),page.locator('form:has([name=username]) [type=submit]').click()]);
 await page.evaluate(async()=>{await fetch('/api/profile/preferences',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({theme:'light',language:'en',monthly_reports:false})})});
 await page.goto(base+'/profile?section=appearance');
 const section = name => page.locator('.profile-nav [data-section-link='+name+']').click();
 const save = async name => {
  const form = page.locator('[data-profile-form='+name+']');
  await form.locator('[type=submit]').click();
  await form.locator('.profile-form-status[data-state=saved]').waitFor();
 };
 await page.locator('[name=theme][value=system]').check();
 await page.emulateMedia({colorScheme:'dark'});
 await page.waitForFunction(()=>document.documentElement.dataset.theme==='dark');
 assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
 await page.emulateMedia({colorScheme:'light'});
 await page.waitForFunction(()=>document.documentElement.dataset.theme==='light');
 assert.equal(await page.locator('html').getAttribute('data-theme'),'light');
 await page.locator('[name=theme][value=dark]').check();
 assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
 await page.locator('[data-profile-form=appearance] [type=reset]').click();
 assert.equal(await page.locator('html').getAttribute('data-theme'),'light');
 await page.locator('[name=theme][value=dark]').check();
 await section('personal'); await page.locator('#unsavedDialog[open]').waitFor();
 await page.locator('#unsavedDialog [data-dialog-close]').click();
 assert.equal(await page.locator('#section-appearance').isVisible(),true);
 await section('personal'); await page.locator('#discardChanges').click();
 assert.equal(await page.locator('html').getAttribute('data-theme'),'light');
 await section('appearance');
 await page.locator('[name=theme][value=dark]').check();
 const navigationCount = await page.evaluate(()=>performance.timeOrigin);
 await save('appearance');
 assert.equal(await page.evaluate(()=>performance.timeOrigin),navigationCount);
 await page.reload(); assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
 await section('personal');
 await page.route('**/api/profile',route=>route.request().method()==='PATCH'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'Temporary test failure'})}):route.continue());
 await page.locator('#p-first_name').fill('Retry name');
 await page.locator('[data-profile-form=personal] [type=submit]').click();
 await page.locator('[data-profile-form=personal] .profile-form-status[data-state=error]').waitFor();
 assert.equal(await page.locator('#p-first_name').inputValue(),'Retry name');
 assert.equal(await page.locator('[data-profile-form=personal] [type=submit]').isEnabled(),true);
 await page.unroute('**/api/profile');
 await page.locator('#p-first_name').fill('  Alex  '); await save('personal');
 assert.equal(await page.locator('#p-first_name').inputValue(),'Alex');
 await page.locator('#p-username').fill('bob');
 await page.locator('[data-profile-form=personal] [type=submit]').click();
 await page.locator('#p-username[aria-invalid=true]').waitFor();
 assert.equal(await page.locator('#p-username').evaluate(node=>node===document.activeElement),true);
 await page.locator('[data-profile-form=personal] [type=reset]').click();
 assert.equal(await page.locator('#p-username').inputValue(),'alice');
 await page.locator('#avatarFile').setInputFiles({name:'too-large.png',mimeType:'image/png',buffer:Buffer.alloc(5*1024*1024+1)});
 assert.equal(await page.locator('#avatarForm [type=submit]').isDisabled(),true);
 await page.locator('#avatarFile').setInputFiles({name:'avatar.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAgUlEQVR4nNXOQREAIAzAsFJPeMAJ/h0gYg+uUZC176FM4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iRO4iTO34GpBzqeAWTCEasjAAAAAElFTkSuQmCC','base64')});
 await page.locator('#avatarForm [type=submit]').click(); await page.locator('#avatarForm[aria-busy]').waitFor({state:'detached'});
 assert.equal(await page.locator('#removeAvatar').isEnabled(),true);
 await page.locator('#removeAvatar').click(); await page.locator('#avatarForm[aria-busy]').waitFor({state:'detached'});
 assert.equal(await page.locator('#removeAvatar').isDisabled(),true);
 await section('financial'); await page.locator('#p-number_format').selectOption('uk-UA'); await save('financial');
 await section('notifications'); await page.locator('[name=monthly_reports]').check(); await save('notifications');
 await section('security'); await page.locator('#profileSessions[aria-busy=false]').waitFor();
 assert.ok(await page.locator('.profile-session').count());
 await page.locator('#p-current_password').fill('wrong'); await page.locator('#p-new_password').fill('new-password-12345'); await page.locator('#p-confirm_password').fill('new-password-12345');
 await page.locator('[data-profile-form=password] [type=submit]').click(); await page.locator('#p-current_password[aria-invalid=true]').waitFor();
 await page.locator('[data-profile-form=password] [type=reset]').click();
 await section('privacy'); await page.locator('#openDelete').click(); await page.locator('#deleteDialog[open]').waitFor();
 await page.keyboard.press('Escape'); assert.equal(await page.locator('#deleteDialog').isVisible(),false);
 const [download] = await Promise.all([page.waitForEvent('download'),page.locator('#section-privacy a[download]').first().click()]); assert.equal(download.suggestedFilename(),'ledger-export.json');
 console.log('Profile interactions passed');
 await page.route('**/api/profile/overview',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'Temporary test failure'})}));
 await section('overview'); await page.locator('#profileSummary .profile-load-error button').waitFor();
 await page.unroute('**/api/profile/overview'); await page.locator('#profileSummary .profile-load-error button').click();
 await page.locator('#profileSummary .profile-stat').first().waitFor();
 const dimensions=[];
 for (const language of ['en','uk']) {
  await page.evaluate(async language=>{await fetch('/api/profile/preferences',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({language,theme:'light'})})},language);
  await page.goto(base+'/profile'); await page.locator('#profileSummary[aria-busy=false]').waitFor();
  for (const theme of ['light','dark']) {
   await page.evaluate(async theme=>{await fetch('/api/profile/preferences',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({theme,reduced_motion:true})})},theme);
   await page.goto(base+'/profile');
   for (const width of [1920,1440,1280,1024,768,375]) {
    await page.setViewportSize({width,height:1000});
    for (const tab of ['overview','personal','financial','appearance','security','notifications','privacy']) {
     await section(tab);
     const bad = await page.evaluate(()=> {
      const width=document.documentElement.clientWidth;
      return [...document.querySelectorAll('.profile-section:not([hidden]) input, .profile-section:not([hidden]) select, .profile-section:not([hidden]) textarea, .profile-nav a, .profile-card')]
       .filter(node=>node.getClientRects().length && getComputedStyle(node).visibility!=='hidden')
       .filter(node=>{const rect=node.getBoundingClientRect();return rect.right>width+1||rect.left<0})
       .map(node=>node.id||node.className);
     });
     assert.deepEqual(bad,[],`${language}/${theme}/${width}/${tab}: overflow`);
     dimensions.push(`${language}/${theme}/${width}/${tab}`);
    }
    console.log(`${language}/${theme}/${width}: passed`);
    if ([1440,375].includes(width)) {
     await section('appearance'); await page.screenshot({path:`${output}/${language}-${theme}-${width}.png`,fullPage:true});
    }
   }
  }
 }
 const regressions=[];
 await page.setViewportSize({width:1440,height:1000});
 for (const route of ['dashboard','accounts','transactions','analytics','budgets','history','category','currency','calendar/mockup']) {
  const response=await page.goto(base+'/'+route);
  if(response.status()!==200) { regressions.push({route,status:response.status()});continue; }
  await page.evaluate(()=>window.applyLedgerPreferences({theme:'dark',reduced_motion:true}));
  await page.screenshot({path:`tmp-profile-qa/regression-${route.replaceAll("/","-")}.png`,fullPage:true});
 }
 console.log(JSON.stringify({profileLayouts:dimensions.length,errors,regressions}));
 assert.deepEqual(errors,[]); assert.deepEqual(regressions,[]);
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
