require('reflect-metadata');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { DataSource } = require('typeorm');
const root=process.env.ENCLAVE_CASE_SOURCE;
const { SystemConfigEntity }=require(path.join(root,'config/config.entity.ts'));
const { SystemConfigService }=require(path.join(root,'config/config.service.ts'));
const { openConfigDataSource }=require(path.join(root,'config/config-datasource.ts'));
const { TenantContextStore }=require(path.join(root,'tenancy/tenant-context.ts'));
async function main(){
 const db=process.env.ENCLAVE_MATRIXONE_CONFIG_URL ?
   await openConfigDataSource(process.env.ENCLAVE_MATRIXONE_CONFIG_URL) :
   await new DataSource({type:'better-sqlite3',database:process.env.ENCLAVE_CASE_SQLITE,entities:[SystemConfigEntity],synchronize:true}).initialize();
 const service=new SystemConfigService(db.getRepository(SystemConfigEntity));
 const run=(ownerId,call)=>TenantContextStore.run({ownerId},call);
 try{
  if(process.argv[2]==='warm'){
   await run('tenant-a',()=>service.setConfig('research_notes','笔记'.repeat(160)));
   await run('tenant-b',()=>service.setConfig('research_notes','另一份笔记'));
   await run('tenant-a',()=>service.setAiModel('fixture-local-model'));
  }else{
   const a=await run('tenant-a',()=>service.getConfig('research_notes'));
   const b=await run('tenant-b',()=>service.getConfig('research_notes'));
   const model=await run('tenant-a',()=>service.getAiModel());
   assert.equal(a,'笔记'.repeat(160));assert.equal(b,'另一份笔记');assert.equal(model,'fixture-local-model');
   fs.writeFileSync(process.env.ENCLAVE_RECEIPT,JSON.stringify({first:a,second:b,model}));
  }
 }finally{await db.destroy();}
}
main().catch(e=>{console.error(e);process.exitCode=1});
