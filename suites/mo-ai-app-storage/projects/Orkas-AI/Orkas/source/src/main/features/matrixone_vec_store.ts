import {createHash} from 'node:crypto';
import path from 'node:path';
import fs from 'node:fs';
import {createPool, type PoolConnection, type ResultSetHeader, type RowDataPacket} from 'mysql2/promise';
import type {VecStore,VecStatus,VecFileRow,VecSearchOpts} from './vec_store';

type DataStore = Omit<VecStore,'vectorize'|'searchByQuery'>;
const active=new Map<string,DataStore>();

function vector(v:number[]|Float32Array) {
  if(v.length!==512||!Array.from(v).every(Number.isFinite)) throw new Error('expected a finite 512-dimensional embedding');
  return JSON.stringify(Array.from(v));
}

export function openMatrixVecStore(dbDir:string,target:string):DataStore {
  const key=path.resolve(dbDir);
  const cached=active.get(key);
  if(cached)return cached;
  const scope=createHash('sha256').update(key).digest('hex');
  const endpoint=new URL(target);
  const opts={host:endpoint.hostname,port:Number(endpoint.port||6001),user:decodeURIComponent(endpoint.username),password:decodeURIComponent(endpoint.password),
    database:decodeURIComponent(endpoint.pathname.slice(1)),charset:'UTF8MB4'};
  const SyncMysql=require('sync-mysql');
  const reader=new SyncMysql(opts);
  try {
    reader.query(`CREATE TABLE IF NOT EXISTS kb_files (id BIGINT PRIMARY KEY AUTO_INCREMENT,scope CHAR(64) NOT NULL,
    rel_path VARCHAR(2048) NOT NULL,kind VARCHAR(64) NOT NULL,bytes BIGINT NOT NULL,mtime DOUBLE NOT NULL,sha1 VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,error TEXT,chunks INT NOT NULL,created_at DOUBLE NOT NULL,updated_at DOUBLE NOT NULL,UNIQUE(scope,rel_path))`);
    reader.query(`CREATE TABLE IF NOT EXISTS kb_chunks (id BIGINT PRIMARY KEY AUTO_INCREMENT,file_id BIGINT NOT NULL,chunk_idx INT NOT NULL,
      title TEXT,content LONGTEXT NOT NULL,bytes BIGINT NOT NULL,embedding VECF32(512) NOT NULL,UNIQUE(file_id,chunk_idx))`);
    const contentType=()=>reader.query('SHOW COLUMNS FROM kb_chunks')
      .find((row:{Field:string})=>row.Field==='content')?.Type.toLowerCase();
    if(contentType()!=='longtext'){
      try {reader.query('ALTER TABLE kb_chunks MODIFY COLUMN content LONGTEXT NOT NULL');}
      catch(error){if(contentType()!=='longtext')throw error;}
    }
  } catch(error) {
    reader.dispose();
    throw error;
  }
  const pool=createPool(opts);
  fs.mkdirSync(key,{recursive:true});
  fs.writeFileSync(path.join(key,'vector.matrixone'),scope,{mode:0o600});
  const columns='id,rel_path,kind,bytes,mtime,sha1,status,error,chunks,created_at,updated_at';
  async function transaction<T>(operation:(c:PoolConnection)=>Promise<T>) {
    const c=await pool.getConnection();
    try{
      await c.beginTransaction();
      const result=await operation(c);
      await c.commit();
      c.release();
      return result;
    } catch(error){
      try{await c.rollback();c.release();}catch{c.destroy();}
      throw error;
    }
  }
  async function locked(c:PoolConnection,id:string) {
    const [rows]=await c.execute<RowDataPacket[]>('SELECT id FROM kb_files WHERE scope=? AND rel_path=? FOR UPDATE',[scope,id]);
    return rows.length?Number(rows[0].id):undefined;
  }
  const store:DataStore={
    dbDir:key,dbPath:path.join(key,'vector.matrixone'),
    async upsertFile(input){
      const values=input.chunks.map(c=>vector(c.embedding));
      return transaction(async c=>{
        const now=Date.now()/1000;
        let fileId=await locked(c,input.id);
        if(fileId===undefined){
          const [result]=await c.execute<ResultSetHeader>("INSERT INTO kb_files(scope,rel_path,kind,bytes,mtime,sha1,status,chunks,created_at,updated_at) VALUES(?,?,?,?,?,?,'ready',?,?,?)",
            [scope,input.id,input.kind,input.bytes,input.mtime,input.sha1,input.chunks.length,now,now]);fileId=Number(result.insertId);
        }else{
          await c.execute("UPDATE kb_files SET kind=?,bytes=?,mtime=?,sha1=?,status='ready',error=NULL,chunks=?,updated_at=? WHERE id=?",[input.kind,input.bytes,input.mtime,input.sha1,input.chunks.length,now,fileId]);
          await c.execute('DELETE FROM kb_chunks WHERE file_id=?',[fileId]);
        }
        const chunkIds:number[]=[];
        for(const [i,chunk] of input.chunks.entries()){
          const [result]=await c.execute<ResultSetHeader>('INSERT INTO kb_chunks(file_id,chunk_idx,title,content,bytes,embedding) VALUES(?,?,?,?,?,CAST(? AS VECF32(512)))',[fileId,i+1,chunk.title,chunk.content,Buffer.byteLength(chunk.content),values[i]]);
          chunkIds.push(Number(result.insertId));
        }
        return {fileId,chunkIds};
      });
    },
    async setFileStatus(id,status,opts={}){
      await transaction(async c=>{
        const found=await locked(c,id),now=Date.now()/1000;
        if(found!==undefined) {
          await c.execute('UPDATE kb_files SET status=?,error=?,kind=COALESCE(?,kind),bytes=COALESCE(?,bytes),mtime=COALESCE(?,mtime),sha1=COALESCE(?,sha1),updated_at=? WHERE id=?',
            [status,opts.error??null,opts.kind??null,opts.bytes??null,opts.mtime??null,opts.sha1??null,now,found]);
          return;
        }
        if(opts.kind==null||opts.bytes==null||opts.mtime==null||opts.sha1==null)throw new Error('setFileStatus for new id requires kind/bytes/mtime/sha1: '+id);
        await c.execute('INSERT INTO kb_files(scope,rel_path,kind,bytes,mtime,sha1,status,error,chunks,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,0,?,?)',[scope,id,opts.kind,opts.bytes,opts.mtime,opts.sha1,status,opts.error??null,now,now]);
      });
    },
    async deleteFile(id){return transaction(async c=>{
      const found=await locked(c,id);if(found===undefined)return false;
      await c.execute('DELETE FROM kb_chunks WHERE file_id=?',[found]);await c.execute('DELETE FROM kb_files WHERE id=?',[found]);return true;
    });},
    getFile:id=>reader.query('SELECT '+columns+' FROM kb_files WHERE scope=? AND rel_path=?',[scope,id])[0]??null,
    findBySha1:sha=>reader.query('SELECT '+columns+' FROM kb_files WHERE scope=? AND sha1=? ORDER BY id LIMIT 1',[scope,sha])[0]??null,
    listFiles:()=>reader.query('SELECT '+columns+' FROM kb_files WHERE scope=? ORDER BY rel_path',[scope]),
    readFileChunks:id=>reader.query('SELECT c.chunk_idx,c.title,c.content FROM kb_chunks c JOIN kb_files f ON f.id=c.file_id WHERE f.scope=? AND f.rel_path=? ORDER BY c.chunk_idx',[scope,id]),
    statusSummary(){
      const result={total:0,ready:0,processing:0,pending:0,failed:0};
      for(const r of reader.query('SELECT status,COUNT(*) AS n FROM kb_files WHERE scope=? GROUP BY status',[scope])){result.total+=Number(r.n);result[r.status as VecStatus]=Number(r.n);}
      return result;
    },
    search(query,opts:VecSearchOpts={}){
      let sql="SELECT f.id AS file_id,f.rel_path,f.kind,c.chunk_idx,c.title,c.content,L2_DISTANCE(c.embedding,CAST(? AS VECF32(512))) AS distance FROM kb_chunks c JOIN kb_files f ON c.file_id=f.id WHERE f.scope=? AND f.status='ready'";
      const params:(string|number)[]=[vector(query),scope];
      if(opts.dir){const dir=opts.dir.replace(/\/+$/,'');sql+=" AND (f.rel_path=? OR LEFT(f.rel_path,CHAR_LENGTH(?))=?)";params.push(dir,dir+'/',dir+'/');}
      if(opts.path){sql+=' AND f.rel_path=?';params.push(opts.path.replace(/^\/+/,''));}
      if(opts.kind){sql+=' AND f.kind=?';params.push(opts.kind);}
      const rows=reader.query(sql+' ORDER BY distance,c.id LIMIT ?',[...params,Math.min(Math.max(1,opts.k??8),50)]);
      return rows.map((r:any)=>({...r,score:Math.max(-1,Math.min(1,1-r.distance*r.distance/2))}));
    },
    flushPendingVacuum:async()=>{},
    close(){active.delete(key);reader.dispose();void pool.end();},
  };
  active.set(key,store);return store;
}
export function closeMatrixVecStore(dir:string){active.get(path.resolve(dir))?.close();}
export function closeAllMatrixVecStores(){for(const store of [...active.values()])store.close();}
