import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {PrismaClient} from '@prisma/client';
import {PrismaPromptTagRepository} from './repo/prisma/prisma.prompt-tag.repository.ts';
async function run(){
  const db=new PrismaClient();
  const repo=PrismaPromptTagRepository.create({prisma:db as never});
  try {
    const a={organizationId:'org-a'},b={organizationId:'org-b'};
    if(process.argv[2]==='warm'){
      await repo.seedForOrg(a);
      await repo.seedForOrg(a);
      const tag=await repo.create({...a,name:'实验',createdById:'author'});
      await repo.create({...b,name:'实验'});
      const changed=await repo.rename({...a,oldName:'实验',newName:'已核验'});
      assert.equal(tag.id,changed.id);
      const obsolete=await repo.create({...a,name:'remove'});
      await repo.delete({...b,id:obsolete.id});
      assert.ok(await repo.findByName({...a,name:'remove'}));
      await repo.delete({...a,id:obsolete.id});
    } else {
      const list=(await repo.findAll(a)).map(x=>x.name).sort();
      assert.deepEqual(list,['production','staging','已核验']);
      assert.equal((await repo.findByName({...a,name:'已核验'}))?.createdById,'author');
      assert.ok(await repo.existsForOrg({...b,tag:'实验'}));
      assert.equal(await repo.existsForOrg({...b,tag:'已核验'}),false);
      writeFileSync(process.env.PROMPT_CASE_RECEIPT!,JSON.stringify({a:list,b:(await repo.findAll(b)).map(x=>x.name)}));
    }
  } finally {await db.$disconnect();}
}
run().catch(e=>{console.error(e);process.exit(1)});
