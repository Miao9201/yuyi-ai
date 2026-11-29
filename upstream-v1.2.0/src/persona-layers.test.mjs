import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {personaLayers,dedupeReply} from './persona-layers.mjs';

test('only validated layers replace a legacy persona and only expression fields survive',()=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'layers-'));
  try{
    const file=path.join(root,'demo.md'),directory=path.join(root,'demo'),name='a'.repeat(32)+'.md';fs.mkdirSync(directory);fs.writeFileSync(file,'legacy');
    assert.equal(personaLayers(file),null);const content='new persona';fs.writeFileSync(path.join(directory,name),content);
    fs.writeFileSync(path.join(directory,'layers.json'),JSON.stringify({version:1,layers:[{file:name,sha256:createHash('sha256').update(content).digest('hex')}],overrides:{dedupe:true,voice:'zh-CN-XiaoyiNeural',enabled:true,token:'forbidden',groups:['12345']}}));
    assert.deepEqual(personaLayers(file),{content,overrides:{dedupe:true,voice:'zh-CN-XiaoyiNeural'}});
    fs.writeFileSync(path.join(directory,name),'corrupt');assert.equal(personaLayers(file),null);assert.equal(fs.readFileSync(file,'utf8'),'legacy');
    assert.equal(dedupeReply('在呢。在呢。想你啦。'),'在呢。想你啦。');
  }finally{fs.rmSync(root,{recursive:true,force:true});}
});
