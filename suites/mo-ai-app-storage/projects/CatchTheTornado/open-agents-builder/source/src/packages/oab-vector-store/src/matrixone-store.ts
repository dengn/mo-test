import { createPool, type Pool, type RowDataPacket } from 'mysql2/promise';
import type { VectorStore, VectorStoreConfig, VectorStoreEntry } from './types';
import { generateEntryId } from './utils';

const pools = new Map<string, Pool>();
const columns = 'doc_id,content,vec AS embedding,details,created_at,updated_at,session_id,expires';
const scope = 'partition_key=? AND store_name=?';

function hydrate(row: RowDataPacket): VectorStoreEntry {
  return {
    id: row.doc_id, content: row.content, embedding: JSON.parse(row.embedding),
    metadata: typeof row.details === 'string' ? JSON.parse(row.details) : row.details,
    createdAt: row.created_at, updatedAt: row.updated_at,
    sessionId: row.session_id ?? undefined, expiry: row.expires ?? undefined,
  };
}

export async function createMatrixOneVectorStore(config: VectorStoreConfig): Promise<VectorStore> {
  const url = process.env.VECTOR_STORE_MATRIXONE_URL;
  if (!url) throw new Error('VECTOR_STORE_MATRIXONE_URL is required');
  const db = pools.get(url) ?? createPool(url);
  pools.set(url, db);
  const keys = [config.partitionKey, config.storeName];
  await db.query(`CREATE TABLE IF NOT EXISTS oab_vector_stores (
    partition_key VARCHAR(255), store_name VARCHAR(255), created_at VARCHAR(40), updated_at VARCHAR(40),
    last_accessed VARCHAR(40), PRIMARY KEY(partition_key,store_name))`);
  await db.query(`CREATE TABLE IF NOT EXISTS oab_vector_entries (
    partition_key VARCHAR(255), store_name VARCHAR(255), doc_id VARCHAR(255), content LONGTEXT NOT NULL,
    vec VECF32(1536) NOT NULL, details JSON NOT NULL, created_at VARCHAR(40), updated_at VARCHAR(40),
    session_id VARCHAR(255), expires VARCHAR(40), PRIMARY KEY(partition_key,store_name,doc_id))`);
  const contentType = async () => {
    const [columns] = await db.query<RowDataPacket[]>('SHOW COLUMNS FROM oab_vector_entries');
    return String(columns.find(column => column.Field === 'content')?.Type).toLowerCase();
  };
  if (await contentType() === 'text') {
    try {
      await db.query('ALTER TABLE oab_vector_entries MODIFY COLUMN content LONGTEXT NOT NULL');
    } catch (error) {
      if (await contentType() !== 'longtext') throw error;
    }
  }
  const time = new Date().toISOString();
  await db.query('INSERT INTO oab_vector_stores VALUES (?,?,?,?,?) ON DUPLICATE KEY UPDATE store_name=VALUES(store_name)', [...keys,time,time,time]);

  const rows = async (sql: string, args: unknown[] = []) => {
    const [result] = await db.query<RowDataPacket[]>(sql, [...keys, ...args]);
    return result;
  };
  async function set(id: string, item: VectorStoreEntry) {
    if (item.embedding.length !== 1536 || !item.embedding.every(Number.isFinite)) throw new RangeError('Expected 1536 finite vector components');
    const now = new Date().toISOString();
    const conn = await db.getConnection();
    try {
      await conn.beginTransaction();
      await conn.query(`INSERT INTO oab_vector_entries VALUES (?,?,?,?,?,?,?,?,?,?)
        ON DUPLICATE KEY UPDATE content=VALUES(content),vec=VALUES(vec),details=VALUES(details),
        updated_at=VALUES(updated_at),session_id=VALUES(session_id),expires=VALUES(expires)`,
        [...keys,id,item.content,JSON.stringify(item.embedding),JSON.stringify(item.metadata),now,now,item.sessionId ?? null,item.expiry ?? null]);
      await conn.query(`DELETE FROM oab_vector_entries WHERE ${scope} AND expires IS NOT NULL AND expires<?`,[...keys,now]);
      await conn.query(`UPDATE oab_vector_stores SET updated_at=? WHERE ${scope}`,[now,...keys]);
      await conn.commit();
    } catch (err) {
      await conn.rollback();
      throw err;
    } finally { conn.release(); }
  }
  return {
    set,
    upsert: item => set(item.id || generateEntryId(), item),
    async get(id) {
      const now = new Date().toISOString();
      const result = await rows(`SELECT ${columns} FROM oab_vector_entries WHERE ${scope} AND doc_id=? AND (expires IS NULL OR expires>=?)`,[id,now]);
      await db.query(`UPDATE oab_vector_stores SET last_accessed=? WHERE ${scope}`,[now,...keys]);
      return result.length ? hydrate(result[0]) : null;
    },
    async delete(id) { await rows(`DELETE FROM oab_vector_entries WHERE ${scope} AND doc_id=?`,[id]); },
    async clear() { await rows(`DELETE FROM oab_vector_entries WHERE ${scope}`); },
    getConfig: () => config,
    async entries(page) {
      const [{n}] = await rows(`SELECT COUNT(*) AS n FROM oab_vector_entries WHERE ${scope}`);
      const query = `SELECT ${columns} FROM oab_vector_entries WHERE ${scope} ORDER BY created_at,doc_id`;
      const result = page ? await rows(query+' LIMIT ? OFFSET ?',[page.limit,page.offset]) : await rows(query);
      return {items: result.map(hydrate),total:Number(n),hasMore: !!page && page.offset + page.limit < Number(n)};
    },
    async search(query, topK=5) {
      const embedding = await config.generateEmbeddings(query);
      const result = await rows(`SELECT ${columns} FROM oab_vector_entries WHERE ${scope}
        ORDER BY L2_DISTANCE(vec,CAST(? AS VECF32(1536))),doc_id LIMIT ?`,[JSON.stringify(embedding),topK]);
      return result.map(hydrate);
    },
    async getMetadata() {
      const [row] = await rows(`SELECT * FROM oab_vector_stores WHERE ${scope}`);
      const [{n}] = await rows(`SELECT COUNT(*) AS n FROM oab_vector_entries WHERE ${scope}`);
      return {name:config.storeName,partitionKey:config.partitionKey,itemCount:Number(n),createdAt:row.created_at,
        updatedAt:row.updated_at,lastAccessed:row.last_accessed};
    },
  };
}
