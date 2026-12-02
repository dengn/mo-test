import assert from 'node:assert/strict';
import { readFileSync,writeFileSync } from 'node:fs';
import { getCustomModelCosts,upsertCustomModelCost,copyCustomModelCosts,deleteCustomModelCost } from './lib/actions/custom-model-costs';
const [phase,receipt]=process.argv.slice(2);
const a='00000000-0000-4000-8000-000000000001', b='00000000-0000-4000-8000-000000000002';
async function run() {
  if(phase==='warm'){
    const {result}=await upsertCustomModelCost({projectId:a,provider:'Demo',model:'Model',costs:{input:1,output:2}});
    await assert.rejects(upsertCustomModelCost({projectId:a,provider:'demo',model:'MODEL',costs:{input:4}}),e=>(e as Error).name==='DuplicateModelCostError');
    await upsertCustomModelCost({projectId:a,id:result.id,provider:'DeMo',model:'新模型',costs:{input:0.5,output:3},previousModel:'model',previousProvider:'demo'});
    const temp=await upsertCustomModelCost({projectId:b,model:'旧模型',costs:{input:5}});
    await assert.rejects(deleteCustomModelCost({projectId:a,id:temp.result.id}),e=>(e as Error).name==='NotFoundError');
    const copied=await copyCustomModelCosts({sourceProjectId:a,targetProjectId:b});
    assert.equal(copied.length,1);assert.notEqual(copied[0].id,result.id);
    await upsertCustomModelCost({projectId:b,model:'unused',costs:{input:1}}).then(({result:r})=>deleteCustomModelCost({projectId:b,id:r.id}));
  } else {
    const get=async(projectId:string)=>(await getCustomModelCosts({projectId})).map(r=>[r.provider,r.model,r.costs.input,r.costs.output]);
    const result=[await get(a),await get(b)];
    assert.deepEqual(result,[[['demo','新模型',0.5,3]],[['demo','新模型',0.5,3]]]);
    writeFileSync(receipt,JSON.stringify(result));
  }
}
run().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
