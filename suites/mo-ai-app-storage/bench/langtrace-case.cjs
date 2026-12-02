const {PrismaClient}=require('@prisma/client');
const {promptsetStats}=require('./promptset-stats.ts');
const {writeFileSync}=require('node:fs');
const assert=require('node:assert/strict');
const db=new PrismaClient();
async function run(){
  if(process.argv[2]==='warm'){
    for(const id of ['p1','p2'])await db.project.create({data:{id,name:id}});
    for(const [id,projectId,time] of [['s1','p1',1],['s2','p1',2],['s3','p2',3]])
      await db.promptset.create({data:{id,projectId,name:'模板'+id,createdAt:new Date(1700000000000+1000*time)}});
    for(const [i,group] of ['s1','s1','s3'].entries()){
      await db.prompt.create({data:{id:'t'+i,promptsetId:group,value:'提示 '+i,variables:['q'],tags:['实验']}});
    }
  } else {
    const outcome=[];
    for(const project of ['p1','p2','absent']){
      const rows=await promptsetStats(db,project);
      outcome.push(rows.map(r=>[r.promptset.id,r.totalPrompts]));
    }
    assert.deepEqual(outcome,[[['s2',0],['s1',2]],[['s3',1]],[]]);
    assert.deepEqual((await db.prompt.findUniqueOrThrow({where:{id:'t0'}})).tags,['实验']);
    writeFileSync(process.env.PROMPT_CASE_RECEIPT,JSON.stringify(outcome));
  }
}
run().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>db.$disconnect());
