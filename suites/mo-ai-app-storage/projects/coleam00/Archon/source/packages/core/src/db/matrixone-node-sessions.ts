import { createPool, type Pool, type ResultSetHeader, type RowDataPacket } from 'mysql2/promise';
import type { QueryResult } from './adapters/types';

let connection: Promise<Pool> | undefined;
async function open(): Promise<Pool> {
  const endpoint=process.env.ARCHON_NODE_SESSIONS_MATRIXONE_URL;
  if (!endpoint) throw new Error('Missing MatrixOne node session URL');
  const pool=createPool({ uri:endpoint, timezone:'Z' });
  try {
    await pool.query(`CREATE TABLE IF NOT EXISTS remote_agent_workflow_node_sessions (
      workflow_name VARCHAR(255),node_id VARCHAR(255),scope_key VARCHAR(255),provider VARCHAR(128),
      model TEXT, provider_session_id LONGTEXT NOT NULL, last_run_id VARCHAR(128),
      created_at DATETIME(6) NOT NULL, updated_at DATETIME(6) NOT NULL,
      PRIMARY KEY(workflow_name,node_id,scope_key,provider))`);
    const sessionType = async () => {
      const [columns] = await pool.query<RowDataPacket[]>('SHOW COLUMNS FROM remote_agent_workflow_node_sessions');
      return columns.find(column => column.Field === 'provider_session_id')?.Type.toLowerCase();
    };
    if (await sessionType() === 'text') {
      try {
        await pool.query('ALTER TABLE remote_agent_workflow_node_sessions MODIFY COLUMN provider_session_id LONGTEXT NOT NULL');
      } catch (error) {
        // A concurrent opener may have completed the same migration.
        if (await sessionType() !== 'longtext') throw error;
      }
    }
    return pool;
  } catch (e) { await pool.end(); throw e; }
}

export async function matrixOneSessionQuery<T>(sql:string,params:unknown[]):Promise<QueryResult<T>> {
  connection ??= open().catch(err => { connection=undefined; throw err; });
  const pool=await connection;
  const bind:unknown[]=[];
  const statement=sql.replace(/\$(\d+)/g, (_, n) => {bind.push(params[Number(n)-1]); return '?';});
  const [result]=await pool.query(statement,bind);
  if (Array.isArray(result)) return {rows:result as T[],rowCount:result.length};
  return {rows:[],rowCount:(result as ResultSetHeader).affectedRows};
}
