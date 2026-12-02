import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { writeFileSync } from "node:fs";
import {createInterface} from "node:readline";

type Operations = {put: (i:number)=>unknown, get: (i:number)=>unknown};
async function open(project:string):Promise<Operations> {
  const key=(i:number)=>"record-"+i;
  let payload:string|undefined;
  function content(i:number) {
    if (i<0 || !process.env.MO_APP_PAYLOAD_BYTES) return "本地样本 "+i+" 🪶";
    if (payload===undefined) {
      const size=Number(process.env.MO_APP_PAYLOAD_BYTES);
      const prefix="离线样本 🪶 ";
      const bytes=size-Buffer.byteLength(prefix);
      const fill=createHash("shake256",{outputLength:Math.ceil(bytes/4)*3})
        .update("MatrixOne application fixture "+size).digest("base64").slice(0,bytes);
      payload=prefix+fill;
      assert.equal(Buffer.byteLength(payload),size);
    }
    return payload;
  }
  const uuid=(i:number)=>"00000000-0000-4000-8000-"+(i+2).toString(16).padStart(12,"0");
  if(project==="vane"){
    const {chatStore}=await import(process.env.APP_SOURCE+"/src/lib/db/chat-store.ts");
    return {
      put:async i=>{await chatStore.create({id:key(i),title:content(i),createdAt:"2026-01-01T00:00:00Z",sources:[],files:[]});await chatStore.addMessage({chatId:key(i),backendId:"local",messageId:"summary",query:content(i),createdAt:"2026-01-01",responseBlocks:[],status:"answering"});await chatStore.complete(key(i),"summary",[{type:"text",data:content(i)}]);},
      get:async i=>{const chat=await chatStore.find(key(i));assert.equal(chat?.title,content(i));const m=await chatStore.findMessage(key(i),"summary");assert.equal(m?.status,"completed");assert.deepEqual(m?.responseBlocks,[{type:"text",data:content(i)}]);}
    };
  }
  if(project==="claudemem"){
    const {requireRateLimit}=await import(process.env.APP_SOURCE+"/src/server/middleware/rate-limit.ts");
    const middleware=requireRateLimit(null,{windowSec:86400,max:1});
    Date.now=()=>Date.UTC(2026,10,10,10);
    async function hit(i:number){
      let code=0;const headers:Record<string,string>={};
      const res:any={setHeader:(k:string,v:string)=>{headers[k]=v;return res;},set:()=>res,status:(v:number)=>{code=v;return res;},json:()=>res};
      await middleware({authContext:{apiKeyId:key(i)}},res,()=>{code=200;});
      assert.equal(headers["X-RateLimit-Limit"],"1");return code;
    }
    return {put:async i=>{assert.equal(await hit(i),200);},get:async i=>{assert.equal(await hit(i),429);}};
  }
  if(project==="gruai"){
    const {openEventStore,readRecentEvents}=await import("./server/db");
    const {processStoredEvent}=await import("./server/hooks/event-receiver");
    await openEventStore();
    let recovered:Promise<Map<string,any>>|undefined;
    return {
      put:async i=>{const evt=await processStoredEvent({type:"task_completed",sessionId:key(i),timestamp:new Date(i<0?4102444800000:1700000000000+i).toISOString(),metadata:{answer:content(i)}});assert.equal(evt.message,"Task completed");},
      get:async i=>{let row;if(i<0)row=(await readRecentEvents(1))[0];else {recovered??=readRecentEvents(Number(process.env.RECOVERY_ROW_LIMIT)).then(rs=>new Map(rs.map(r=>[r.sessionId,r])));row=(await recovered).get(key(i));}
        assert.equal(row?.sessionId,key(i));assert.equal(row?.message,"Task completed");assert.deepEqual(row?.metadata,{answer:content(i)});}
    };
  }
  if(project==="anythingllm"){
    const src=process.env.APP_SOURCE+"/server";
    const {Memory}=require(src+"/models/memory.js");
    const db=require(src+"/utils/prisma");
    return {
      put:async i=>{const ws=await db.workspaces.create({data:{name:key(i),slug:key(i)}});const res=await Memory.create({userId:null,workspaceId:ws.id,scope:"workspace",content:content(i)});assert.ok(res.memory,res.message);},
      get:async i=>{const ws=await db.workspaces.findUniqueOrThrow({where:{slug:key(i)}});assert.deepEqual((await Memory.forUserWorkspace(null,ws.id)).map((m:any)=>m.content),[content(i)]);}
    };
  }
  if(project==="langtrace"){
    const {PrismaClient}=require("@prisma/client"),{promptsetStats}=require("./promptset-stats.ts");const db=new PrismaClient();
    return {
      put:async i=>{const id=key(i);await db.project.create({data:{id,name:id}});await db.promptset.create({data:{id,projectId:id,name:content(i)}});await db.prompt.create({data:{id,promptsetId:id,value:content(i),variables:["q"],tags:["local"]}});},
      get:async i=>{
        const rows=await promptsetStats(db,key(i));
        assert.deepEqual(rows.map((r:any)=>[r.promptset.name,r.totalPrompts]),[[content(i),1]]);
        if(i>=0 && process.env.MO_APP_PAYLOAD_BYTES) {
          const prompt=await db.prompt.findFirst({where:{id:key(i)}});
          assert.equal(prompt?.value,content(i));
        }
      }
    };
  }
  if(project==="pezzo"){
    require("reflect-metadata");
    const {PrismaService}=require("./prisma.service.ts");
    const {PromptEnvironmentsService}=require("./prompt-environments/prompt-environments.service.ts");
    const db=new PrismaService(),repo=new PromptEnvironmentsService(db);
    return {
      put:async i=>{const id=key(i);if(i===-1)await db.user.create({data:{id:"author",email:"local@example.invalid"}});
        await db.prompt.create({data:{id,projectId:"local",name:id}});await db.environment.create({data:{id,name:id,projectId:"local"}});
        await db.promptVersion.create({data:{sha:id,service:"local",settings:{temp:0},content:{prompt:content(i)},promptId:id,createdById:"author"}});
        await repo.createPromptEnvironment(id,id,id,"author");},
      get:async i=>{const row=await repo.getPromptEnvironment(key(i),key(i));assert.equal(row?.promptVersionSha,key(i));assert.equal(row?.publishedById,"author");}
    };
  }
  if(project==="openlit"){
    const {default:db}=await import("./src/lib/prisma");const {listEngineRealtimeRules,resetRealtimeRuleCache}=await import("./src/lib/platform/realtime/rule-source");
    let recovered:Promise<Map<string,any>>|undefined;
    const rules=async()=>{resetRealtimeRuleCache();return new Map((await listEngineRealtimeRules()).map((r:any)=>[r.id,r]));};
    return {
      put:async i=>{if(i===-1){await db.organisation.create({data:{id:"org",name:"local",slug:"local",createdByUserId:"user"}});await db.project.create({data:{id:"p",name:"evaluation",slug:"evaluation",organisationId:"org"}});}
        await db.realtimeRule.create({data:{id:key(i),organisationId:"org",projectId:"p",environment:"dev",owner:"alert",name:content(i),kind:"threshold",mode:"window",severity:"high",definition:JSON.stringify({threshold:i+2})}});},
      get:async i=>{const map=i<0?await rules():await(recovered??=rules());const row:any=map.get("alert."+key(i));assert.equal(row?.threshold,i+2);assert.deepEqual(row?.scope,{organisationId:"org",projectId:"p",environment:"dev"});}
    };
  }
  if(project==="enclave"){
    require("reflect-metadata");
    const src=process.env.APP_SOURCE+"/api/src/modules";
    const {SystemConfigEntity}=require(src+"/config/config.entity.ts");
    const {SystemConfigService}=require(src+"/config/config.service.ts");
    const {openConfigDataSource}=require(src+"/config/config-datasource.ts");
    const {TenantContextStore}=require(src+"/tenancy/tenant-context.ts");
    const db=await openConfigDataSource(process.env.ENCLAVE_MATRIXONE_CONFIG_URL);
    const api=new SystemConfigService(db.getRepository(SystemConfigEntity));
    return {put:i=>TenantContextStore.run({ownerId:key(i)},()=>api.setConfig("notes",content(i))),
      get:i=>TenantContextStore.run({ownerId:key(i)},async()=>{assert.equal(await api.getConfig("notes"),content(i));})};
  }
  if(project==="lmnr"){
    const {upsertCustomModelCost,getCustomModelCosts}=await import("./lib/actions/custom-model-costs");
    const parents:string[]=JSON.parse(process.env.LMNR_BENCH_PROJECT_IDS!);
    assert.equal(new Set(parents).size,65);
    const projectId=(i:number)=>parents[i<0?0:1+i%(parents.length-1)];
    const model=(i:number)=>"fixture-"+i;
    const cached=new Map<string,Promise<Map<string,any>>>();
    const load=(p:string)=>getCustomModelCosts({projectId:p}).then(rows=>new Map(rows.map(r=>[r.model,r])));
    return {
      put:i=>upsertCustomModelCost({projectId:projectId(i),provider:"offline",model:model(i),costs:{input:i+2,output:3}}),
      get:async i=>{
        const p=projectId(i);
        let prices=cached.get(p);
        if(!prices){
          prices=load(p);
          if(process.env.RECOVERY_ROW_LIMIT)cached.set(p,prices);
        }
        const row=(await prices).get(model(i));
        assert.equal(row?.provider,"offline");assert.deepEqual(row?.costs,{input:i+2,output:3});
      }
    };
  }
  if(project==="helicone"){
    const {AlertStore}=await import("./src/lib/stores/AlertStore");
    const alert=(i:number)=>({name:content(i),metric:"cost",threshold:1.75,time_window:"60000",emails:["qa@example.invalid"],slack_channels:[],minimum_request_count:3,aggregation:"sum",grouping:"provider",grouping_is_property:false,filter:{request:{provider:{equals:"local"}}}} as any);
    return {
      put:async i=>{const result=await new AlertStore(uuid(i)).createAlert(alert(i));assert.ok(result.data,JSON.stringify(result));},
      get:async i=>{const res=await new AlertStore(uuid(i)).getAlerts({historyPage:0,historyPageSize:1} as any);assert.equal(res.error,null);assert.deepEqual(res.data?.alerts.map(a=>[a.name,Number(a.threshold),a.emails]),[[content(i),1.75,["qa@example.invalid"]]]);}
    };
  }
  if(project==="chatui"){
    const {UserSettingsStore}=await import("./userSettingsStore");
    const store=new UserSettingsStore(()=>{throw new Error("Unexpected MongoDB access")},process.env.CHATUI_MATRIXONE_SETTINGS_URL);
    const scope=(i:number)=>({sessionId:key(i),userId:{$exists:false as const}});
    const fields=(i:number)=>process.env.MO_APP_PAYLOAD_BYTES && i>=0
      ? {activeModel:"local",customPrompts:{summary:content(i)}}
      : {activeModel:content(i),customPrompts:{summary:key(i)}};
    return {
      put:i=>store.updateOne(scope(i),{$set:fields(i)},{upsert:true}),
      get:async i=>{const value=await store.findOne(scope(i)),expected=fields(i);assert.equal(value?.activeModel,expected.activeModel);assert.deepEqual(value?.customPrompts,expected.customPrompts);}
    };
  }
  if(project==="deplao"){
    const {PluginLogStore}=await import("../sources/deplao/src/services/plugins/PluginStorage");
    const log=new PluginLogStore(()=>{});
    const get=(i:number)=>{
      const rows=log.list(key(i),1);
      const expected=content(i).slice(0,4000);
      assert.deepEqual(rows.map(row=>[row.level,row.message]),[["info",expected]]);
      if(i>=0 && process.env.MO_APP_PAYLOAD_BYTES && process.env.MO_COLD_VALUE_RECEIPT){
        const value=rows[0].message;
        writeFileSync(process.env.MO_COLD_VALUE_RECEIPT,JSON.stringify({utf8_bytes:Buffer.byteLength(value),
          utf16_units:value.length,sha256:createHash("sha256").update(value).digest("hex")}));
      }
    };
    return {put:i=>{log.append(key(i),"info",content(i));log.flush();get(i);},get};
  }
  if(project==="promptfoo"){
    const {getTraceStore}=await import(process.env.APP_SOURCE+"/src/tracing/store.ts");
    const store=getTraceStore();
    const trace=(i:number)=>(i+2).toString(16).padStart(32,"0");
    const spanId="0000000000000001";
    return {
      put:async i=>{await store.createTrace({traceId:trace(i),evaluationId:"local",testCaseId:key(i),metadata:{sequence:i}});const res=await store.addSpans(trace(i),[{spanId,name:"summary",startTime:1000,endTime:1050,attributes:{sample:content(i)}}]);assert.equal(res.stored,true);},
      get:async i=>{
        const value=content(i);
        const visible=await store.getTrace(trace(i));
        assert.equal(visible?.testCaseId,key(i));assert.deepEqual(visible?.metadata,{sequence:i});
        assert.equal(visible?.spans[0].attributes?.sample,value.length>400?value.slice(0,400)+"…":value);
        const spans=await store.getSpans(trace(i),{includeInternalSpans:true,sanitizeAttributes:false});
        assert.equal(spans.length,1);assert.equal(spans[0].attributes?.sample,value);
      }
    };
  }
  if(project==="orkas"){
    const {openVecStore}=await import("./vec_store");
    const store=openVecStore(process.env.OAB_CASE_DIR!);
    const vector=(i:number)=>{const v=new Float32Array(512);v[i<0?0:1+i%511]=1;return v;};
    return {
      put:i=>store.upsertFile({id:key(i),kind:"text",bytes:42,mtime:10,sha1:key(i),chunks:[{title:key(i),content:content(i),embedding:vector(i)}]}),
      get:i=>{assert.deepEqual(store.readFileChunks(key(i)),[{chunk_idx:1,title:key(i),content:content(i)}]);const [hit]=store.search(vector(i),i<0?{k:1}:{k:1,path:key(i)});assert.equal(hit?.rel_path,key(i));assert.equal(hit?.distance,0);}
    };
  }
  if(project==="openclaw"){
    const {openReportRunJournal}=await import("./src/run-journal");
    const {DatabaseSync}=await import("node:sqlite");
    const journal=openReportRunJournal(new DatabaseSync(":memory:"),process.env.OPENCLAW_TEAM_REPORT_RUNS_MATRIXONE_URL);
    const periods=[{period:"day" as const,key:"2026-12-01"}];
    let recovered:Map<string,any>|undefined;
    return {
      put:i=>{journal.start({id:key(i),kind:"manual",startedAtMs:i<0?Number.MAX_SAFE_INTEGER:i,periods});journal.finish(key(i),{finishedAtMs:i<0?Number.MAX_SAFE_INTEGER:i+1,status:"ok",stats:{label:content(i)}});},
      get:i=>{let row;if(i<0)row=journal.list(1,{kind:"manual",status:"ok"})[0];else {recovered??=new Map(journal.list(Number(process.env.RECOVERY_ROW_LIMIT),{kind:"manual",status:"ok"}).map(r=>[r.id,r]));row=recovered.get(key(i));}assert.equal(row?.id,key(i));assert.equal(row?.stats?.label,content(i));assert.deepEqual(row?.periods,periods);}
    };
  }
  if(project==="chatbox"){
    const {openImageHistory}=await import("./src/renderer/storage/image-history.node.ts");
    const api=openImageHistory(new URL(process.env.STEADY_MATRIX_URL!));
    await api.initialize();
    return {
      put:i=>api.create({id:key(i),prompt:content(i),createdAt:1700000000000+i,referenceImages:[],generatedImages:["image-"+i],model:{provider:"offline",modelId:"fixture"},status:"done",parentIds:[]}),
      get:async i=>{const row=await api.getById(key(i));assert.equal(row?.prompt,content(i));assert.deepEqual(row?.generatedImages,["image-"+i]);}
    };
  }
  if(project==="archon"){
    const {upsertWorkflowNodeSession,listWorkflowNodeSessions}=await import("@archon/core/db/workflow-node-sessions");
    return {
      put:i=>upsertWorkflowNodeSession({workflow_name:"合成任务",node_id:"extract",scope_key:key(i),provider:"local",model:"fixture",provider_session_id:content(i),last_run_id:null}),
      get:async i=>{const rows=await listWorkflowNodeSessions({workflow_name:"合成任务",scope_key:key(i)});assert.equal(rows.length,1);assert.equal(rows[0].provider_session_id,content(i));}
    };
  }
  if(project==="agentsbuilder"){
    const {createVectorStore}=await import("./src/index.ts");
    const embedding=(i:number)=>{const v=Array(1536).fill(0);v[Math.abs(i)%1536]=1;return v;};
    const api=await createVectorStore({storeName:"knowledge",partitionKey:"steady",baseDir:process.env.OAB_CASE_DIR,generateEmbeddings:async()=>embedding(0)});
    return {
      put:i=>api.upsert({id:key(i),content:content(i),embedding:embedding(i),metadata:{offset:i},sessionId:"one"}),
      get:async i=>{const row=await api.get(key(i));assert.equal(row?.content,content(i));assert.deepEqual(row?.metadata,{offset:i});assert.deepEqual(row?.embedding,embedding(i));}
    };
  }
  if(project==="ogam"){
    const {openKnowledgeDatabase}=await import("./src/services/rag/database.node.ts");
    const api=openKnowledgeDatabase(new URL(process.env.STEADY_MATRIX_URL!));await api.ensureReady();
    return {
      put:i=>api.insertDocument({projectId:"library",name:content(i),documentId:key(i),syncId:key(i),size:1024+i,path:"/local/"+key(i)}),
      get:i=>{const row=api.getDocumentBySyncId(key(i));assert.equal(row?.name,content(i));assert.equal(row?.document_id,key(i));}
    };
  }
  if(project==="librechat"){
    const {default:mongoose}=await import("mongoose");
    const {createToolFavoriteMethods}=await import("~/methods/favorite");
    const {tenantStorage}=await import("~/config/tenantContext");
    const repo=createToolFavoriteMethods(mongoose);
    const user=(i:number)=>(i+2).toString(16).padStart(24,"0");
    return {
      put:i=>tenantStorage.run({tenantId:"bench"},async()=>{assert.deepEqual(await repo.addToolFavorite({userId:user(i),itemType:"skill",itemId:content(i)}),{ok:true,added:true});}),
      get:i=>tenantStorage.run({tenantId:"bench"},async()=>{assert.deepEqual(await repo.getToolFavorites(user(i)),[{itemType:"skill",itemId:content(i)}]);})
    };
  }
  if(project==="langwatch"){
    const {PrismaClient}=await import("@prisma/client");
    const {PrismaPromptTagRepository}=await import("./repo/prisma/prisma.prompt-tag.repository.ts");
    const repo=PrismaPromptTagRepository.create({prisma:new PrismaClient() as never});
    const scope=(i:number)=>({organizationId:"local",name:key(i)});
    return {
      put:i=>repo.create({...scope(i),createdById:content(i)}),
      get:async i=>{assert.equal((await repo.findByName(scope(i)))?.createdById,content(i));}
    };
  }
  throw new Error("Unknown application "+project);
}
async function main(){
  const api=await open(process.argv[2]);
  const stdin=createInterface({input:process.stdin});
  const emit=(p:unknown)=>process.stdout.write("MO_BENCH "+JSON.stringify(p)+"\n");
  const pending=new Set<Promise<void>>();
  for await(const line of stdin){
    const [seq,method,id]=JSON.parse(line);
    const task=Promise.resolve().then(async()=>{
      if(method==="write")await api.put(id);
      else if(method==="read")await api.get(id);
      else throw new Error("Unknown method");
    }).then(()=>{emit([seq,true]);},e=>{emit([seq,false,String(e?.stack??e).slice(0,4096)]);});
    pending.add(task);task.finally(()=>pending.delete(task));
  }
  await Promise.all(pending);
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1);});
