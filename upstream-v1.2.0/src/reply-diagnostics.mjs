import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const directory=fileURLToPath(new URL('../../data/reply-diagnostics/',import.meta.url));
export const labels=Object.freeze({
  generating:'生成开始', generated:'生成完成', generation_failed:'生成失败', model_timeout:'生成超时',
  media_prepared:'媒体检查完成', media_failed:'媒体准备失败', sending:'发送开始',
  sent:'已确认发送', send_uncertain:'发送未确认', before_send:'发送前中止',
  not_triggered:'未触发回复', ignored:'规则过滤', queue_full:'队列已满',
  duplicate:'重复消息', archive_failed:'待归档任务保留在队列', received:'已入队',
  reconnecting:'连接中断，正在重连', history_failed:'记忆保存失败', filtered:'消息未进入回复队列',
});

export function diagnose(platform,stage,{trace,ms}={}){
  if(!['wechat','qq'].includes(platform)||!Object.hasOwn(labels,stage))return;
  const row={at:new Date().toISOString(),stage};
  if(typeof trace==='string'&&/^[a-f0-9]{12}$/.test(trace))row.trace=trace;
  if(Number.isSafeInteger(ms)&&ms>=0)row.ms=ms;
  try{
    fs.mkdirSync(directory,{recursive:true});
    const file=path.join(directory,platform+'.jsonl');
    if((fs.statSync(file,{throwIfNoEntry:false})?.size||0)>=512*1024)fs.renameSync(file,file+'.1');
    fs.appendFileSync(file,JSON.stringify(row)+'\n','utf8');
  }catch{} // Diagnostics must never block delivery.
}
