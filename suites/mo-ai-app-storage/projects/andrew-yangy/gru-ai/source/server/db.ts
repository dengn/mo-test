import Database from 'better-sqlite3';
import path from 'node:path';
import os from 'node:os';
import fs from 'node:fs';
import type { HookEvent } from './types.js';

const DB_DIR = path.join(os.homedir(), '.conductor');
const DB_PATH = process.env.GRUAI_EVENT_SQLITE_PATH || path.join(DB_DIR, 'conductor.db');

let db: Database.Database | null = null;

export function getDb(): Database.Database {
  if (db) return db;

  fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });

  db = new Database(DB_PATH);
  db.pragma('journal_mode = WAL');
  db.pragma('synchronous = NORMAL');

  db.exec(`
    CREATE TABLE IF NOT EXISTS events (
      id TEXT PRIMARY KEY,
      type TEXT NOT NULL,
      session_id TEXT NOT NULL,
      timestamp TEXT NOT NULL,
      message TEXT NOT NULL DEFAULT '',
      project TEXT,
      metadata_json TEXT
    )
  `);

  // Index for querying by session and time
  db.exec(`
    CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
  `);
  db.exec(`
    CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp DESC);
  `);

  console.log(`[db] SQLite database initialized at ${DB_PATH}`);
  return db;
}

export function insertEvent(event: HookEvent): void {
  const database = getDb();
  const stmt = database.prepare(`
    INSERT OR REPLACE INTO events (id, type, session_id, timestamp, message, project, metadata_json)
    VALUES (?, ?, ?, ?, ?, ?, ?)
  `);
  stmt.run(
    event.id,
    event.type,
    event.sessionId,
    event.timestamp,
    event.message,
    event.project ?? null,
    event.metadata ? JSON.stringify(event.metadata) : null
  );
}

export function getRecentEvents(limit = 100): HookEvent[] {
  const database = getDb();
  const rows = database.prepare('SELECT * FROM events ORDER BY timestamp DESC LIMIT ?').all(limit) as EventRow[];
  return decodeEvents(rows);
}

interface EventRow {
  id: string;
  type: string;
  session_id: string;
  timestamp: string;
  message: string;
  project: string | null;
  metadata_json: string | null;
}

function decodeEvents(rows: EventRow[]): HookEvent[] {
  return rows.map((row) => ({
    id: row.id,
    type: row.type,
    sessionId: row.session_id,
    timestamp: row.timestamp,
    message: row.message,
    project: row.project ?? undefined,
    metadata: row.metadata_json ? JSON.parse(row.metadata_json) : undefined,
  }));
}

export function closeDb(): void {
  if (db) {
    db.close();
    db = null;
  }
}

let matrixPool: import('mysql2/promise').Pool | undefined;
let opening: Promise<void> | undefined;

async function openMatrixOne(url: string): Promise<void> {
  const mysql = await import('mysql2/promise');
  const pool = mysql.createPool(url);
  try {
    await pool.query(`
      CREATE TABLE IF NOT EXISTS events (
        id VARCHAR(255) PRIMARY KEY, type VARCHAR(255) NOT NULL, session_id VARCHAR(255) NOT NULL,
        timestamp VARCHAR(64) NOT NULL, message LONGTEXT NOT NULL, project LONGTEXT, metadata_json LONGTEXT,
        INDEX idx_events_session (session_id), INDEX idx_events_timestamp (timestamp)
      )`);
    async function columnTypes() {
      const [rows] = await pool.query<import('mysql2/promise').RowDataPacket[]>('SHOW COLUMNS FROM events');
      return new Map(rows.map(row => [String(row.Field), String(row.Type).toLowerCase()]));
    }
    const existing = await columnTypes();
    for (const [name, definition] of [['message', 'LONGTEXT NOT NULL'], ['project', 'LONGTEXT'], ['metadata_json', 'LONGTEXT']] as const) {
      if (existing.get(name) === 'longtext') continue;
      try {
        await pool.query(`ALTER TABLE events MODIFY COLUMN ${name} ${definition}`);
      } catch (error) {
        if ((await columnTypes()).get(name) !== 'longtext') throw error;
      }
    }
    matrixPool = pool;
  } catch (error) {
    await pool.end();
    throw error;
  }
}

export async function openEventStore(): Promise<void> {
  const url = process.env.GRUAI_MATRIXONE_URL;
  if (!url) {
    getDb();
    return;
  }
  opening ??= openMatrixOne(url).catch(error => {
    opening = undefined;
    throw error;
  });
  await opening;
}

export async function persistEvent(event: HookEvent): Promise<void> {
  if (!matrixPool) return insertEvent(event);
  await matrixPool.execute(
    'INSERT INTO events (id,type,session_id,timestamp,message,project,metadata_json) VALUES (?,?,?,?,?,?,?) ' +
    'ON DUPLICATE KEY UPDATE type=VALUES(type),session_id=VALUES(session_id),timestamp=VALUES(timestamp),' +
    'message=VALUES(message),project=VALUES(project),metadata_json=VALUES(metadata_json)',
    [event.id,event.type,event.sessionId,event.timestamp,event.message,event.project ?? null,
     event.metadata ? JSON.stringify(event.metadata) : null]
  );
}

export async function readRecentEvents(limit = 100): Promise<HookEvent[]> {
  if (!matrixPool) return getRecentEvents(limit);
  const [rows] = await matrixPool.query('SELECT * FROM events ORDER BY timestamp DESC LIMIT ?', [limit]);
  return decodeEvents(rows as EventRow[]);
}

export async function closeEventStore(): Promise<void> {
  await opening;
  if (matrixPool) {
    const pool = matrixPool;
    matrixPool = undefined;
    opening = undefined;
    await pool.end();
  } else closeDb();
}
