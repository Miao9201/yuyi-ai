import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const html=fs.readFileSync(new URL('./index.html',import.meta.url),'utf8');
const script=fs.readFileSync(new URL('./memory-ui.js',import.meta.url),'utf8');
const clone=value=>JSON.parse(JSON.stringify(value));
const settle=async()=>{for(let i=0;i<5;i++)await new Promise(resolve=>setImmediate(resolve));};

async function browser(){
  class Element{
    constructor(){this.children=[];this.events={};this.style={};this.value='';this.textContent='';this.checked=false;this.hidden=false;this.disabled=false;}
    append(...items){this.children.push(...items);}
    replaceChildren(...items){this.children=[...items];}
    setAttribute(key,value){this[key]=value;}
    addEventListener(name,fn){this.events[name]=fn;}
    focus(){}
    async click(){if(!this.disabled){await this.events.click?.();await settle();}}
  }
  const nodes=new Map([...html.matchAll(/\bid="(memory[^"]*)"/g)].map(m=>[m[1],new Element()]));
  nodes.get('memoryOrigin').value='all';nodes.get('memoryStatus').value='active';
  const root={querySelector:selector=>nodes.get(selector.slice(1))};
  const rows=[{id:2,revision:0,origin:'live',text:'群友：去海边\nAI：好呀',at:'2026-10-24T12:00:00+08:00',deleted:false,pinned:false,undo_id:null,sender_id:'100001',sender_name:'甲'},
    {id:1,revision:0,origin:'manual',text:'喜欢画画',at:'2026-10-24T11:00:00+08:00',deleted:false,pinned:false,undo_id:null}];
  const calls=[],toasts=[],scope={account:'qq:300001:group:200001',persona:'dafeiyu',personaName:'大肥鱼',label:'测试群 · 大肥鱼',ready:true};
  let failLists=false;
  const list=async path=>{
    if(path==='/api/memory/scopes')return {scopes:[scope]};
    assert.ok(path.startsWith('/api/memory?'));
    if(failLists)throw Error('synthetic read failure');
    const status=new URLSearchParams(path.split('?')[1]).get('status');
    const items=rows.filter(r=>status==='all'||r.deleted===(status==='deleted'));
    return {items:clone(items),total:items.length,offset:0,limit:20};
  };
  const post=async(path,body)=>{
    calls.push({path,body:clone(body)});
    const row=rows.find(r=>r.id===body.id);assert.ok(row);assert.equal(body.revision,row.revision);
    if(path.endsWith('/undo'))row.deleted=!row.deleted;
    else Object.assign(row,body.changes);
    row.revision++;row.undo_id=row.revision;
    return {entry:clone(row)};
  };
  const window={confirm:()=>true,addEventListener(){}};
  const document={getElementById:()=>root,createElement:()=>new Element(),querySelectorAll:()=>[]};
  vm.runInNewContext(script,{document,window,api:list,post,toast:(...args)=>toasts.push(args),URLSearchParams,console});
  await window.loadMemory();
  return {nodes,rows,calls,toasts,failLists(){failLists=true;},async filter(status){nodes.get('memoryStatus').value=status;await nodes.get('memoryStatus').events.change();await settle();}};
}
const displayed=node=>node.textContent+node.children.map(displayed).join('');

test('only a QQ group memory with verified sender metadata can expose the one-click member block',async()=>{
  const b=await browser();assert.equal(b.nodes.get('memoryBlockSender').hidden,false);
  await b.nodes.get('memoryBlockSender').click();assert.equal(b.calls[0].body.blockSender,true);assert.deepEqual(b.calls[0].body.changes,{deleted:true});
  b.nodes.get('memoryList').children[0].events.click();
  assert.equal(b.nodes.get('memoryBlockSender').hidden,true,'a manual note has no verified group sender');
});

test('deleting a memory removes it from the active list and editor, while undo and restore remain available',async()=>{
  const b=await browser();assert.match(b.nodes.get('memoryText').value,/去海边/);
  await b.nodes.get('memoryDelete').click();
  assert.equal(b.rows[0].deleted,true);assert.match(b.nodes.get('memoryCount').textContent,/共 1 条/);
  assert.doesNotMatch(displayed(b.nodes.get('memoryList')),/去海边/);
  assert.equal(b.nodes.get('memoryText').value,'');assert.equal(b.nodes.get('memoryTextFields').hidden,true);
  assert.match(b.nodes.get('memoryEntryMeta').textContent,/已删除/);assert.equal(b.nodes.get('memoryUndo').disabled,false);
  await b.nodes.get('memoryUndo').click();assert.equal(b.rows[0].deleted,false);
  assert.equal(b.nodes.get('memoryTextFields').hidden,false);assert.match(b.nodes.get('memoryText').value,/去海边/);
  await b.nodes.get('memoryDelete').click();await b.filter('deleted');
  assert.equal(b.nodes.get('memoryTextFields').hidden,false);assert.match(b.nodes.get('memoryText').value,/去海边/);
  await b.nodes.get('memoryRestore').click();assert.equal(b.rows[0].deleted,false);
  await b.filter('active');assert.match(displayed(b.nodes.get('memoryList')),/去海边/);
});

test('a list refresh failure cannot put a successfully deleted memory back on screen',async()=>{
  const b=await browser();b.failLists();await b.nodes.get('memoryDelete').click();
  assert.equal(b.calls.length,1);assert.equal(b.rows[0].deleted,true);
  assert.doesNotMatch(displayed(b.nodes.get('memoryList')),/去海边/);
  assert.equal(b.nodes.get('memoryText').value,'');assert.equal(b.nodes.get('memoryTextFields').hidden,true);
  assert.ok(b.toasts.some(args=>args[1]===true));
});
