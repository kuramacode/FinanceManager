// Pure JavaScript unit tests. No browser or external packages required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

function harness(overrides = {}) {
  const prefs = {primary_currency:'USD',currency_display:'code',number_format:'en-US',date_format:'DD.MM.YYYY',timezone:'Europe/Kyiv',theme:'system',...overrides};
  const nodes = {'ledger-preferences':{textContent:JSON.stringify(prefs)},'ledger-display-rates':{textContent:JSON.stringify({USD:40,UAH:1,EUR:44})}};
  const calls=[];
  const events=[];
  const media={matches:true,addEventListener:(_, listener)=>{media.change=listener;}};
  class CustomEvent { constructor(type, options) { this.type=type; this.detail=options.detail; } }
  const document={documentElement:{dataset:{}},getElementById:id=>nodes[id],querySelector:()=>({content:'csrf-test'}),addEventListener:()=>{}};
  const window={fetch:async(...args)=>{calls.push(args);return {ok:true};},t:key=>key,dispatchEvent:event=>events.push(event)};
  const context=vm.createContext({window,document,matchMedia:()=>media,CustomEvent,location:{href:'https://ledger.test/profile',origin:'https://ledger.test'},Intl,Date,URL,Headers,Request,JSON,Number,String,Boolean,Math});
  vm.runInContext(fs.readFileSync('app/static/scripts/preferences.js','utf8'),context);
  return {window,document,calls,events,media};
}

test('system changes update charts and explicit themes remain selected',()=>{
  const {window,document,events,media}=harness();
  media.matches=false; media.change();
  assert.equal(document.documentElement.dataset.theme,'light');
  assert.equal(events.at(-1).type,'ledger:preferences-change');
  window.applyLedgerPreferences({theme:'dark'});
  const priorEvent=events.at(-1);
  media.change();
  assert.equal(document.documentElement.dataset.theme,'dark');
  window.applyLedgerPreferences({theme:'light'});
  assert.equal(priorEvent.detail.theme,'dark'); // Event consumers receive a snapshot.
});

test('converts a mixed-currency total and refuses missing rates',()=>{
  const {window}=harness();
  assert.equal(window.ledgerFormat.total([{balance:40,currency_code:'UAH'},{balance:2,currency_code:'USD'}],'balance'),3);
  assert.equal(window.ledgerFormat.total([{balance:10,currency_code:'JPY'}],'balance'),null);
  assert.equal(window.ledgerFormat.convert(1,'EUR','USD'),1.1);
});
test('applies system theme and persisted interface choices before rendering',()=>{
  const {document,window}=harness({hide_amounts:true,compact_mode:true});
  assert.equal(document.documentElement.dataset.theme,'dark');
  assert.equal(document.documentElement.dataset.compactMode,'true');
  assert.equal(window.ledgerFormat.money(123,'USD'),'••••');
  window.applyLedgerPreferences({theme:'light',hide_amounts:false});
  assert.equal(document.documentElement.dataset.theme,'light');
  assert.match(window.ledgerFormat.money(123,'USD'),/123\.00/);
});
test('formats JPY without decimals and uses the chosen date format',()=>{
  const {window}=harness({date_format:'YYYY-MM-DD'});
  assert.match(window.ledgerFormat.money(123.4,'JPY'),/123/);
  assert.doesNotMatch(window.ledgerFormat.money(123.4,'JPY'),/123\.4/);
  assert.equal(window.ledgerFormat.date('2026-11-15T10:05'), '2026-11-15');
});
test('sends CSRF only with same-origin mutations',async()=>{
  const {window,calls}=harness();
  await window.fetch('/api/profile',{method:'PATCH',body:'{}'});
  assert.equal(calls[0][1].headers.get('X-CSRF-Token'),'csrf-test');
  await window.fetch('https://external.test/resource',{method:'POST'});
  assert.equal(calls[1][1].headers,undefined);
  await window.fetch('/api/profile');
  assert.equal(calls[2][1].headers,undefined);
});
