import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {QQEngine} from './qq-engine.mjs';
import {scheduleDaily} from './daily-share.mjs';

test('daily sharing is opt-in, allowed-only and persisted across restart without backfill',()=>{
  const directory=fs.mkdtempSync(path.join(os.tmpdir(),'daily-'));let running=true;
  const cfg={enabled:true,privateUsers:['12345'],groups:['67890'],persona:'dafeiyu',groupPersona:'dafeiyu',activeHourSlots:[12]};
  const make=()=>new QQEngine({directory,bot:'23456',config:()=>cfg,allowed:()=>running,generate:async()=>'',send:async()=>({})});
  try{
    let e=make();const now=new Date(2026,9,25,12,0).getTime();const video={enabled:true,daily_enabled:false,daily_time:'12:00',private_users:['12345','99999'],groups:['67890']};
    assert.equal(scheduleDaily(e,video,{now}),0);video.daily_enabled=true;
    running=false;assert.equal(scheduleDaily(e,video,{now}),0);running=true;
    assert.equal(scheduleDaily(e,video,{now}),2);assert.equal(scheduleDaily(e,video,{now}),0);
    e=make();assert.equal(scheduleDaily(e,video,{now}),0);
    assert.equal(scheduleDaily(e,video,{now:now+60000}),0);
    assert.equal([...e.queues.values()].flatMap(q=>q.data.jobs).length,2);
  }finally{fs.rmSync(directory,{recursive:true,force:true});}
});
