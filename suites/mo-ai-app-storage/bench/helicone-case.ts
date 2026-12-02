import assert from "node:assert/strict";
import {writeFileSync,readFileSync} from "node:fs";
import {AlertStore} from "./src/lib/stores/AlertStore";
const [mode,receipt]=process.argv.slice(2);
const a="00000000-0000-4000-8000-000000000001",b="00000000-0000-4000-8000-000000000002";
async function run(){
  const first=new AlertStore(a),second=new AlertStore(b);
  const alert=(name:string)=>({name,metric:"cost",threshold:1.75,time_window:"60000",emails:["qa@example.invalid"],slack_channels:[],minimum_request_count:3,aggregation:"sum",grouping:"provider",grouping_is_property:false,filter:{request:{provider:{equals:"local"}}}} as any);
  if(mode==="warm"){
    assert.ok((await first.createAlert({...alert("invalid"),threshold:0})).error);
    const live=await first.createAlert(alert("预算 🪶")),old=await first.createAlert(alert("obsolete")),other=await second.createAlert(alert("独立"));
    assert.ok(live.data&&old.data&&other.data,JSON.stringify([live,old,other]));
    assert.equal((await second.deleteAlert(live.data)).error,null);
    assert.equal((await first.deleteAlert(old.data)).error,null);
  }else{
    const read=async(s:AlertStore)=>{
      const res=await s.getAlerts({historyPage:0,historyPageSize:1} as any);
      assert.equal(res.error,null);assert.equal(res.data!.historyTotalCount,0);
      return res.data!.alerts.map((x:any)=>[x.name,x.metric,Number(x.threshold),x.emails,x.filter]);
    };
    const result=[await read(first),await read(second)];
    const expected=(name:string)=>[name,"cost",1.75,["qa@example.invalid"],{request:{provider:{equals:"local"}}}];
    assert.deepEqual(result,[[expected("预算 🪶")],[expected("独立")]]);
    writeFileSync(receipt,JSON.stringify(result));
  }
}
run().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
