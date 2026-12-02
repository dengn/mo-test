require('reflect-metadata');
const {writeFileSync}=require('node:fs');
const assert=require('node:assert/strict');
const {PrismaService}=require('./prisma.service.ts');
const {PromptEnvironmentsService}=require('./prompt-environments/prompt-environments.service.ts');
const db=new PrismaService();
const service=new PromptEnvironmentsService(db);
async function run(){
  if(process.argv[2]==='warm'){
    await db.user.create({data:{id:'author',email:'local@example.invalid'}});
    await db.prompt.create({data:{id:'prompt',projectId:'local',name:'建议'}});
    for (const id of ['dev','prod']) await db.environment.create({data:{id,name:id,projectId:'local'}});
    for (const sha of ['v1','v2']) await db.promptVersion.create({data:{sha,service:'local',settings:{temp:0},content:{prompt:'内容'+sha},promptId:'prompt',createdById:'author'}});
    await service.createPromptEnvironment('prompt','dev','v1','author');
    await service.createPromptEnvironment('prompt','prod','v1','author');
    await service.createPromptEnvironment('prompt','dev','v2','author');
  } else {
    const rows=[];
    for(const id of ['dev','prod']){
      const r=await service.getPromptEnvironment('prompt',id);
      rows.push([r.id,r.promptVersionSha,r.publishedById]);
    }
    assert.deepEqual(rows,[['dev_prompt','v2','author'],['prod_prompt','v1','author']]);
    assert.equal(await service.getPromptEnvironment('missing','prod'),null);
    assert.equal(await db.promptEnvironment.count(),2);
    writeFileSync(process.env.PROMPT_CASE_RECEIPT,JSON.stringify(rows));
  }
}
run().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>db.$disconnect());
