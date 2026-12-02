import {createInterface} from "node:readline";
import {performance} from "node:perf_hooks";
import {getCustomModelCosts,upsertCustomModelCost} from "./lib/actions/custom-model-costs";

const projectId="00000000-0000-4000-8000-000000000001";
const emit=(data:unknown)=>console.log("MO_PRICES "+JSON.stringify(data));
async function main(){
  await getCustomModelCosts({projectId});
  emit({ready:true});
  for await(const line of createInterface({input:process.stdin})){
    const request=JSON.parse(line);
    if(request.read){
      const rows=await getCustomModelCosts({projectId});
      emit(rows.map(r=>({model:r.model,provider:r.provider,costs:r.costs})));
      continue;
    }
    const outcomes=await Promise.all(request.writers.map(async (writer:number)=>{
      const start=performance.now();
      const name="shared-"+request.width;
      try{
        await upsertCustomModelCost({projectId,provider:writer%2?"LOCAL":"local",
          model:writer%2?name.toUpperCase():name,costs:{writer}});
        return {writer,status:"created",ms:performance.now()-start};
      }catch(error){
        const e=error as any;
        return {writer,status:e.name==="DuplicateModelCostError"?"application_duplicate":"driver_error",
          name:e.name,code:String(e.cause?.code || e.code || e.errno || ""),
          message:String(e.cause?.message || e.message).slice(0,220),ms:performance.now()-start};
      }
    }));
    emit(outcomes);
  }
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
