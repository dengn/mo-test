import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import {listWorkflowNodeSessions as list,upsertWorkflowNodeSession as put,deleteWorkflowNodeSessions as remove} from '@archon/core/db/workflow-node-sessions';

async function main() {
  const rec=(scope_key:string,node_id:string,provider_session_id:string)=>({workflow_name:'摘要',node_id,scope_key,provider:'local',model:'fixture',provider_session_id,last_run_id:null});
  if(process.argv[2]==='warm'){
    await put(rec('thread-a','extract','r1'));
    await put(rec('thread-a','extract','r2'));
    await put(rec('thread-a','retired','r3'));
    await put(rec('thread-b','extract','separate'));
    assert.deepEqual(await remove({workflow_name:'摘要',scope_key:'thread-a',node_id:'retired'}),{deleted:1});
  } else {
    const out: Record<string, unknown>={};
    for (const scope_key of ['thread-a','thread-b']) {
      const entries=await list({workflow_name:'摘要',scope_key});
      assert.equal(entries.length,1);
      const [v]=entries;
      assert.ok(Number.isFinite(Date.parse(v.updated_at)));
      out[scope_key]=[v.model,v.node_id,v.provider_session_id,v.last_run_id];
    }
    assert.deepEqual(out,{'thread-a':['fixture','extract','r2',null],'thread-b':['fixture','extract','separate',null]});
    writeFileSync(process.env.ARCHON_TEST_RECEIPT!, JSON.stringify(out));
  }
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1);});
