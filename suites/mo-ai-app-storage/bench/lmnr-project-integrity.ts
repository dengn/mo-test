import assert from "node:assert/strict";
import {writeFileSync} from "node:fs";
import {getCustomModelCosts,upsertCustomModelCost} from "./lib/actions/custom-model-costs";

const [phase, file] = process.argv.slice(2);
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const rates={zero:0,minPositive:Number.MIN_VALUE,micro:1.23456789e-8,fraction:0.1,safeInteger:Number.MAX_SAFE_INTEGER,maximum:Number.MAX_VALUE};
const save=(n:number,costs:Record<string,number>)=>upsertCustomModelCost({projectId:id(n),provider:"Fixture",model:"Meter",costs});
async function run() {
  if(phase==="write"){
    await save(1,rates);
    await save(2,{input:0.25});
    const invalidNumbers=[];
    for (const x of [-1,Infinity,NaN]) {
      try { await upsertCustomModelCost({projectId:id(1),model:"invalid",costs:{input:x}}); }
      catch(error) { assert.equal((error as Error).name,"ZodError");invalidNumbers.push(String(x));continue; }
      throw new Error("Application admitted invalid rate "+String(x));
    }
    let missingParent="accepted",driverError="";
    try { await save(9,{input:0.75}); }
    catch(error) {
      const caught=error as any;
      const cause=caught.cause || caught;
      driverError=String(cause.code || cause.errno || cause.message).slice(0,250);
      missingParent="rejected";
    }
    return {missingParent,driverError,invalidNumbers};
  }
  assert.equal(phase,"read");
  const rows:Record<string,any>={};
  for(const n of [1,2,3,9]){
    rows[n]=(await getCustomModelCosts({projectId:id(n)})).map(r=>({provider:r.provider,model:r.model,costs:r.costs}));
  }
  return {rows};
}
run().then(v=>{writeFileSync(file,JSON.stringify(v));process.exit(0)}).catch(e=>{console.error(e);process.exit(1)});
