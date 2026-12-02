import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {ObjectId,MongoClient} from 'mongodb';
import {UserSettingsStore} from './userSettingsStore';
async function main(){
  const mongo=process.env.LOCAL_MONGODB_URL ? await MongoClient.connect(process.env.LOCAL_MONGODB_URL):undefined;
  const store=new UserSettingsStore(()=>mongo!.db().collection('settings'),process.env.CHATUI_MATRIXONE_SETTINGS_URL);
  const id='230000000000000000000001';
  const logged={userId:new ObjectId(id)},anonymous={sessionId:id,userId:{$exists:false}};
  const stamp=new Date('2026-01-01T00:00:00Z');
  if(process.argv[2]==='warm'){
    await store.updateOne(logged,{$set:{activeModel:'original',customPrompts:{a:'old',b:'drop'}},$setOnInsert:{createdAt:stamp}},{upsert:true});
    await store.updateOne(logged,{$set:{customPrompts:{a:'新版本'},welcomeModalSeenAt:stamp,billingOrganization:'demo'},$setOnInsert:{createdAt:new Date('2026-02-01')}},{upsert:true});
    await store.updateOne(anonymous,{$set:{activeModel:'anonymous'}},{upsert:true});
    await store.updateOne({sessionId:'missing'},{$set:{activeModel:'fallback'}});
  } else {
    const u=await store.findOne(logged),a=await store.findOne(anonymous);
    const p=await store.findOne(logged,{projection:{billingOrganization:1}});
    assert.ok(u?._id instanceof ObjectId && u?.userId?.equals(logged.userId));
    assert.deepEqual(Object.keys(p!).sort(),['_id','billingOrganization']);
    assert.equal(await store.findOne({sessionId:'missing'}),null);
    const result={user:u?.activeModel,anonymous:a?.activeModel,created:u?.createdAt.toISOString(),welcome:u?.welcomeModalSeenAt?.toISOString(),prompts:u?.customPrompts,billing:p?.billingOrganization};
    assert.deepEqual(result,{user:'original',anonymous:'anonymous',created:stamp.toISOString(),welcome:stamp.toISOString(),prompts:{a:'新版本'},billing:'demo'});
    writeFileSync(process.env.CHATUI_RECEIPT!,JSON.stringify(result));
  }
  await mongo?.close();
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
