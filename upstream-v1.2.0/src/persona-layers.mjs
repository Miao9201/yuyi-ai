import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
const FLAGS=new Set(['dedupe','toneEnabled','openLoops','proactiveExpression']);
export function personaLayers(file){
  const dir=path.basename(file)==='persona.md'?path.join(path.dirname(file),'layers'):file.slice(0,-3);
  try{
    const meta=JSON.parse(fs.readFileSync(path.join(dir,'layers.json'),'utf8'));
    if(meta.version!==1||!Array.isArray(meta.layers)||meta.layers.length<1||meta.layers.length>16)return null;
    const layers=meta.layers.map(layer=>{
      if(!/^[0-9a-f]{32}\.md$/.test(layer.file))throw Error('invalid layer');
      const text=fs.readFileSync(path.join(dir,layer.file),'utf8');
      if(createHash('sha256').update(text).digest('hex')!==layer.sha256)throw Error('invalid hash');
      return text;
    });
    const overrides={};
    for(const [key,value] of Object.entries(meta.overrides||{})){
      if(FLAGS.has(key)&&typeof value==='boolean')overrides[key]=value;
      if(key==='voice'&&/^[a-z]{2}-[A-Z]{2}-[A-Za-z0-9]+Neural$/.test(value))overrides[key]=value;
      if(['rate','pitch'].includes(key)&&new RegExp('^[+-]\\d{1,2}'+(key==='rate'?'%':'Hz')+'$').test(value)&&Math.abs(parseInt(value))<=50)overrides[key]=value;
    }
    return {content:layers.join('\n\n'),overrides};
  }catch{return null;}
}
export function dedupeReply(text){
  const seen=new Set();
  return String(text).split(/(?<=[。！？!?\n])/).filter(part=>{const key=part.trim();if(!key)return true;if(seen.has(key))return false;seen.add(key);return true;}).join('');
}
