const assert=require('node:assert/strict');
const {pack,move,History,aggregate}=require('../app/static/scripts/workspace-model.js');
const widget=(id,w=6,h=4,extra={})=>({id,w,h,x:0,y:0,pinned:false,hidden:false,...extra});
function noOverlap(items){const cells=new Set();for(const w of items.filter(w=>!w.hidden)){assert(w.x+w.w<=12);for(let x=w.x;x<w.x+w.w;x++)for(let y=w.y;y<w.y+w.h;y++){const k=x+','+y;assert(!cells.has(k));cells.add(k);}}}
for(let n=1;n<=48;n++){
 const items=Array.from({length:n},(_,i)=>widget(String(i),3+i%10,3+i%8));let packed=pack(items);noOverlap(packed);
 if(n>1){packed[0].pinned=true;const pinned={...packed[0]};packed=move(packed,String(n-1),'1');noOverlap(packed);assert.deepEqual(packed.find(w=>w.id==='0'),pinned);}
}
const initial=pack([widget('a'),widget('b'),widget('c')]),history=new History(initial);
const changed=move(initial,'c','a');history.set(changed);assert.equal(changed[0].id,'c');assert.deepEqual(history.undo(),initial);assert.deepEqual(history.redo(),changed);
history.undo();history.set(pack([widget('new')]));assert.equal(history.future.length,0);
const daily=['2026-01-01','2026-01-31','2026-02-01'].map((date,i)=>({date,income:10,expense:3,transfer:2,net:7,count:1,categories:{1:3},accounts:{1:100+i},balance:100+i}));
const months=aggregate(daily,'month');assert.equal(months.length,2);assert.equal(months[0].income,20);assert.equal(months[0].balance,101);assert.equal(months[0].categories[1],6);assert.equal(aggregate(daily,'quarter').length,1);
console.log('Workspace model: packing 1–48 widgets, pinned positions, history and calendar aggregation passed.');
