import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import prisma from './src/lib/prisma';
import {listEngineRealtimeRules, parseEngineRuleId, resetRealtimeRuleCache} from './src/lib/platform/realtime/rule-source';

async function main() {
  if (process.argv[2]==='warm') {
    await prisma.organisation.create({data:{id:'org',name:'本地组织',slug:'local',createdByUserId:'user'}});
    await prisma.project.create({data:{id:'p',name:'AI 评估',slug:'evaluation',organisationId:'org'}});
    for (const id of ['r1','r2']) await prisma.realtimeRule.create({data:{
      id,organisationId:'org',projectId:'p',environment:'dev',owner:'alert',
      name:'阈值 '+id,kind:'threshold',mode:'window',severity:'high',
      definition:JSON.stringify({threshold:id==='r1'?4:8})}});
    const rules=await listEngineRealtimeRules();
    assert.deepEqual(rules.map(r=>r.id).sort(),['alert.r1','alert.r2']);
    await prisma.realtimeRule.update({where:{id:'r2'},data:{enabled:false}});
    await prisma.realtimeRule.update({where:{id:'r1'},data:{definition:JSON.stringify({threshold:16})}});
    resetRealtimeRuleCache();
    assert.equal((await listEngineRealtimeRules()).length,1);
  } else {
    const rules=await listEngineRealtimeRules();
    assert.equal(rules.length,1);
    const rule=rules[0];
    assert.equal(rule.threshold,16);
    assert.deepEqual(rule.scope,{organisationId:'org',projectId:'p',environment:'dev'});
    assert.deepEqual(parseEngineRuleId(rule.id),{owner:'alert',id:'r1'});
    writeFileSync(process.env.OPENLIT_RECEIPT!,JSON.stringify([rule.id,rule.threshold,rule.scope]));
  }
}
main().finally(()=>prisma.$disconnect()).catch(e=>{console.error(e);process.exitCode=1});
