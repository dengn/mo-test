import { pathToFileURL } from 'node:url';
import type { Client } from '@libsql/client';
import type { Pool, RowDataPacket } from 'mysql2/promise';
import { getDbPath } from '../database/index';
import { getEnvBool } from '../envars';

const events = 'promptfoo_trace_eval_events';
const identity = 'promptfoo_trace_eval_identity';

/** Mirror only committed evaluation identities when the application's evaluation database is SQLite. */
export class TraceEvaluationIds {
  private local?: Client;
  private stream = '';
  private applied = -1;
  private pending?: Promise<void>;

  async open(pool: Pool) {
    const { createClient } = await import('@libsql/client/node');
    this.local ??= createClient({
      url: getEnvBool('IS_TESTING')
        ? 'file::memory:?cache=shared'
        : pathToFileURL(getDbPath()).href,
      concurrency: 1,
    });
    await this.local.execute('PRAGMA busy_timeout=5000');
    const tx = await this.local.transaction('write');
    try {
      await tx.execute(
        `CREATE TABLE IF NOT EXISTS ${identity}(singleton INTEGER PRIMARY KEY, stream TEXT NOT NULL)`,
      );
      await tx.execute(
        `CREATE TABLE IF NOT EXISTS ${events}(seq INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, eval_id TEXT NOT NULL)`,
      );
      await tx.execute(`CREATE TRIGGER IF NOT EXISTS promptfoo_trace_eval_insert AFTER INSERT ON evals
        BEGIN INSERT INTO ${events}(action,eval_id) VALUES('put',NEW.id); END`);
      await tx.execute(`CREATE TRIGGER IF NOT EXISTS promptfoo_trace_eval_delete AFTER DELETE ON evals
        BEGIN INSERT INTO ${events}(action,eval_id) VALUES('delete',OLD.id); END`);
      await tx.execute(`CREATE TRIGGER IF NOT EXISTS promptfoo_trace_eval_update AFTER UPDATE OF id ON evals
        WHEN OLD.id <> NEW.id BEGIN INSERT INTO ${events}(action,eval_id) VALUES('delete',OLD.id),('put',NEW.id); END`);
      const found = await tx.execute(`SELECT stream FROM ${identity} WHERE singleton=1`);
      if (!found.rows.length) {
        await tx.execute(`INSERT INTO ${events}(action,eval_id) SELECT 'put',id FROM evals`);
        await tx.execute(`INSERT INTO ${identity} VALUES(1,lower(hex(randomblob(16))))`);
      }
      this.stream = String(
        (await tx.execute(`SELECT stream FROM ${identity} WHERE singleton=1`)).rows[0].stream,
      );
      await tx.commit();
    } finally {
      tx.close();
    }
    await pool.query(
      'CREATE TABLE IF NOT EXISTS promptfoo_trace_eval_cursor (id INT PRIMARY KEY, source_id CHAR(32) NOT NULL, seq BIGINT NOT NULL)',
    );
    await pool.execute(
      'INSERT INTO promptfoo_trace_eval_cursor VALUES(1,?,0) ON DUPLICATE KEY UPDATE id=VALUES(id)',
      [this.stream],
    );
    const [rows] = await pool.query<RowDataPacket[]>(
      'SELECT source_id,seq FROM promptfoo_trace_eval_cursor WHERE id=1',
    );
    if (rows[0].source_id !== this.stream)
      throw new Error('This trace database belongs to a different Promptfoo evaluation database');
    this.applied = Number(rows[0].seq);
    const latest = await this.local.execute(`SELECT COALESCE(MAX(seq),0) AS seq FROM ${events}`);
    if (Number(latest.rows[0].seq) < this.applied)
      throw new Error('Evaluation journal predates the native trace cursor');
  }

  private async replay(pool: Pool, end: number) {
    const connection = await pool.getConnection();
    try {
      while (this.applied < end) {
        await connection.beginTransaction();
        const [cursor] = await connection.query<RowDataPacket[]>(
          'SELECT seq FROM promptfoo_trace_eval_cursor WHERE id=1 FOR UPDATE',
        );
        let seq = Number(cursor[0].seq);
        if (seq < end) {
          const page = await this.local!.execute({
            sql: `SELECT seq,action,eval_id FROM ${events} WHERE seq>? AND seq<=? ORDER BY seq LIMIT 256`,
            args: [seq, end],
          });
          if (!page.rows.length)
            throw new Error('Evaluation identity journal is missing committed entries');
          let index = 0;
          while (index < page.rows.length) {
            const action = page.rows[index].action;
            const ids = new Set<string>();
            do {
              const event = page.rows[index++];
              ids.add(String(event.eval_id));
              seq = Number(event.seq);
            } while (index < page.rows.length && page.rows[index].action === action);
            const values = Array.from(ids);
            if (action === 'put') {
              const rows = values.map(() => '(?)').join(',');
              await connection.execute(
                `INSERT INTO promptfoo_trace_evaluations(id) VALUES ${rows} ON DUPLICATE KEY UPDATE id=VALUES(id)`,
                values,
              );
            } else if (action === 'delete') {
              const params = values.map(() => '?').join(',');
              await connection.execute(
                `DELETE FROM spans WHERE trace_id IN (SELECT trace_id FROM traces WHERE evaluation_id IN (${params}))`,
                values,
              );
              await connection.execute(
                `DELETE FROM traces WHERE evaluation_id IN (${params})`,
                values,
              );
              await connection.execute(
                `DELETE FROM promptfoo_trace_evaluations WHERE id IN (${params})`,
                values,
              );
            } else {
              throw new Error('Unknown evaluation identity change');
            }
          }
          await connection.execute('UPDATE promptfoo_trace_eval_cursor SET seq=? WHERE id=1', [
            seq,
          ]);
        }
        await connection.commit();
        this.applied = seq;
      }
    } catch (error) {
      await connection.rollback();
      throw error;
    } finally {
      connection.release();
    }
  }

  async synchronize(pool: Pool) {
    const latest = await this.local!.execute(`SELECT COALESCE(MAX(seq),0) AS seq FROM ${events}`);
    const end = Number(latest.rows[0].seq);
    while (this.applied < end) {
      this.pending ??= this.replay(pool, end).finally(() => {
        this.pending = undefined;
      });
      await this.pending;
    }
  }
}
