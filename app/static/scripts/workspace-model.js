/* Pure layout/history helpers shared with Node regression tests. */
(function (root) {
  'use strict';
  const clone = value => JSON.parse(JSON.stringify(value));
  function pack(widgets) {
    const result = clone(widgets), occupied = new Set();
    const cells = w => Array.from({length:w.h}, (_,dy) => Array.from({length:w.w}, (_,dx) => `${w.x+dx},${w.y+dy}`)).flat();
    const fits = w => w.x >= 0 && w.x+w.w <= 12 && !cells(w).some(c => occupied.has(c));
    const reserve = w => cells(w).forEach(c => occupied.add(c));
    for (const w of result.filter(w => w.pinned && !w.hidden)) {
      if (!fits(w)) throw new Error('Pinned widgets overlap. Unpin a widget before moving it.');
      reserve(w);
    }
    for (const w of result.filter(w => !w.pinned && !w.hidden)) {
      let placed=false;
      for(let y=0;y<=1000 && !placed;y++) for(let x=0;x<=12-w.w;x++) {
        w.x=x; w.y=y;
        if (fits(w)) { reserve(w); placed=true; break; }
      }
      if (!placed) throw new Error('Workspace is full.');
    }
    return result;
  }
  function move(widgets, id, targetId) {
    const result=clone(widgets), from=result.findIndex(w=>w.id===id), to=result.findIndex(w=>w.id===targetId);
    if(from<0 || to<0 || from===to || result[from].pinned || result[to].pinned) return result;
    const [item]=result.splice(from,1); result.splice(to,0,item); return pack(result);
  }
  class History {
    constructor(value) { this.past=[]; this.future=[]; this.value=clone(value); }
    set(value) { this.past.push(clone(this.value)); if(this.past.length>60)this.past.shift(); this.value=clone(value); this.future=[]; return clone(this.value); }
    undo() { if(this.past.length){this.future.push(this.value);this.value=this.past.pop();}return clone(this.value); }
    redo() { if(this.future.length){this.past.push(this.value);this.value=this.future.pop();}return clone(this.value); }
  }
  function bucketDate(iso, interval) {
    const d=new Date(iso+'T00:00:00Z');
    if(interval==='day')return iso;
    if(interval==='week'){d.setUTCDate(d.getUTCDate()-((d.getUTCDay()+6)%7));return d.toISOString().slice(0,10);}
    if(interval==='year')return iso.slice(0,4)+'-01-01';
    if(interval==='quarter')return iso.slice(0,4)+'-'+String(Math.floor(d.getUTCMonth()/3)*3+1).padStart(2,'0')+'-01';
    return iso.slice(0,7)+'-01';
  }
  function aggregate(daily, interval) {
    const buckets=new Map();
    for(const row of daily){const key=bucketDate(row.date,interval);let b=buckets.get(key);
      if(!b){b={date:key,start:row.date,end:row.date,income:0,expense:0,transfer:0,net:0,count:0,categories:{}};buckets.set(key,b);}
      for(const k of ['income','expense','transfer','net','count'])b[k]+=row[k]||0;
      for(const [k,v] of Object.entries(row.categories))b.categories[k]=(b.categories[k]||0)+v;
      b.balance=row.balance;b.accounts=row.accounts;b.end=row.date;
    }
    return [...buckets.values()];
  }
  root.LedgerWorkspaceModel={clone,pack,move,History,aggregate};
  if(typeof module!=='undefined')module.exports=root.LedgerWorkspaceModel;
})(typeof window==='undefined'?globalThis:window);
