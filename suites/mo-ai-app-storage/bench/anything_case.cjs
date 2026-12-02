const paths=require("path");
const assert=require("node:assert/strict");
const project=process.env.ANYTHING_PROJECT;
const {Memory}=require(paths.join(project,"models/memory.js"));
const client=require(paths.join(project,"utils/prisma"));
(async()=>{
 const action=process.argv[2];
 if(action==="warm"){
   const workspace=await client.workspaces.create({data:{name:"QA",slug:"matrixone-eval"}});
   for(let i=0;i<4;i++){
     const {memory,message}=await Memory.create({userId:null,workspaceId:workspace.id,scope:"workspace",content:"记忆 "+i+" 🪶"});
     assert.ok(memory,message);
   }
   const scoped=await Memory.forUserWorkspace(null,workspace.id);
   assert.equal(scoped.length,4);
   const first=scoped.find(m=>m.content.includes("0"));
   const change=await Memory.update(first.id,{content:"调整后的记忆"});
   assert.equal(change.memory.content,"调整后的记忆");
   const updated=await Memory.promoteToGlobal(first.id);
   assert.ok(updated.memory,updated.message);
 } else {
   const w=await client.workspaces.findUniqueOrThrow({where:{slug:"matrixone-eval"}});
   const vals=(await Memory.forUserWorkspace(null,w.id)).map(m=>m.content).sort();
   const global=await Memory.globalForUser(null);
   assert.deepEqual(vals,["记忆 1 🪶","记忆 2 🪶","记忆 3 🪶"]);assert.deepEqual(global.map(m=>m.content),["调整后的记忆"]);
   assert.ok(await Memory.delete(global[0].id));assert.deepEqual(await Memory.globalForUser(null),[]);
   require("fs").writeFileSync(process.env.CASE_OUT,JSON.stringify({workspace:vals,promoted:global[0].content}));
 }
})().then(()=>client.$disconnect()).catch(async err=>{console.error(err);await client.$disconnect();process.exitCode=1;});
