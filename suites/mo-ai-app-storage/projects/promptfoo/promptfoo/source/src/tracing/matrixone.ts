import { createPool, type RowDataPacket } from 'mysql2/promise';
import { TraceEvaluationIds } from './matrixoneEvaluationIds';
import type { SpanData } from './store';
import type { spansTable } from '../database/tables';

type TraceInput = {
  traceId: string;
  evaluationId: string;
  testCaseId: string;
  metadata?: Record<string, unknown>;
};
const decode = (value: unknown) => (typeof value === 'string' ? JSON.parse(value) : value);

export class MatrixOneTraceRows {
  private pool;
  private ready: Promise<void> | undefined;
  private readonly nativeEvaluations =
    process.env.PROMPTFOO_TRACE_EVALUATION_BACKEND === 'matrixone';
  private readonly evaluations = this.nativeEvaluations ? undefined : new TraceEvaluationIds();
  constructor(url: string) {
    this.pool = createPool(url);
  }

  private async configure() {
    const parent = this.nativeEvaluations ? 'evals' : 'promptfoo_trace_evaluations';
    await this.pool.query(
      'CREATE TABLE IF NOT EXISTS promptfoo_trace_schema (id INT PRIMARY KEY, parent_table VARCHAR(64) NOT NULL)',
    );
    const [installed] = await this.pool.query<RowDataPacket[]>(
      'SELECT parent_table FROM promptfoo_trace_schema WHERE id=1',
    );
    if (installed.length && installed[0].parent_table !== parent)
      throw new Error('This trace schema already has a different evaluation owner');
    if (this.evaluations) {
      await this.pool.query(
        'CREATE TABLE IF NOT EXISTS promptfoo_trace_evaluations (id VARCHAR(512) PRIMARY KEY)',
      );
    }
    if (!installed.length) {
      const [prior] = await this.pool.query<RowDataPacket[]>("SHOW TABLES LIKE 'traces'");
      await this.pool.query(`CREATE TABLE IF NOT EXISTS traces (
        trace_id VARCHAR(256) PRIMARY KEY,evaluation_id VARCHAR(512) NOT NULL,
        test_case_id LONGTEXT NOT NULL,created_at BIGINT NOT NULL,metadata JSON,
        INDEX trace_eval(evaluation_id),CONSTRAINT trace_evaluation_fk FOREIGN KEY(evaluation_id) REFERENCES ${parent}(id))`);
      await this.pool.query(`CREATE TABLE IF NOT EXISTS spans (
        trace_id VARCHAR(256) NOT NULL,span_id VARCHAR(256) NOT NULL,parent_span_id VARCHAR(256),
        name LONGTEXT NOT NULL,start_time BIGINT NOT NULL,end_time BIGINT,attributes JSON,status_code INT,status_message LONGTEXT,
        PRIMARY KEY(trace_id,span_id),FOREIGN KEY(trace_id) REFERENCES traces(trace_id))`);
      if (this.evaluations) {
        await this.evaluations.open(this.pool);
        await this.evaluations.synchronize(this.pool);
      }
      if (prior.length) {
        // An existing orphan must be resolved by supplying its actual parent before enforcing ownership.
        const constraint = async () => {
          const [rows] = await this.pool.query<RowDataPacket[]>('SHOW CREATE TABLE traces');
          const ddl = String(rows[0]['Create Table']).replaceAll('`', '').toLowerCase();
          const match = ddl.match(
            /constraint\s+trace_evaluation_fk\s+foreign key\s*\(evaluation_id\)\s+references\s+(\w+)/,
          );
          if (match && match[1] !== parent)
            throw new Error('Trace table already references a different evaluation owner');
          return !!match;
        };
        if (!(await constraint())) {
          try {
            await this.pool.query(
              `ALTER TABLE traces ADD CONSTRAINT trace_evaluation_fk FOREIGN KEY(evaluation_id) REFERENCES ${parent}(id)`,
            );
          } catch (error) {
            if (!(await constraint())) throw error;
          }
        }
        await this.pool.query('ALTER TABLE spans MODIFY COLUMN name LONGTEXT NOT NULL');
        await this.pool.query('ALTER TABLE spans MODIFY COLUMN status_message LONGTEXT');
        await this.pool.query('ALTER TABLE traces MODIFY COLUMN test_case_id LONGTEXT NOT NULL');
      }
      await this.pool.execute(
        'INSERT INTO promptfoo_trace_schema VALUES(1,?) ON DUPLICATE KEY UPDATE id=VALUES(id)',
        [parent],
      );
      const [binding] = await this.pool.query<RowDataPacket[]>(
        'SELECT parent_table FROM promptfoo_trace_schema WHERE id=1',
      );
      if (binding[0].parent_table !== parent)
        throw new Error('Concurrent trace initialization selected a different evaluation owner');
    } else if (this.evaluations) {
      await this.evaluations.open(this.pool);
    }
  }

  async initialize() {
    this.ready ??= this.configure().catch((error) => {
      this.ready = undefined;
      throw error;
    });
    await this.ready;
    await this.evaluations?.synchronize(this.pool);
  }

  async create(trace: TraceInput) {
    await this.initialize();
    await this.pool.execute(
      'INSERT INTO traces(trace_id,evaluation_id,test_case_id,created_at,metadata) VALUES(?,?,?,?,?) ON DUPLICATE KEY UPDATE trace_id=VALUES(trace_id)',
      [
        trace.traceId,
        trace.evaluationId,
        trace.testCaseId,
        Date.now(),
        trace.metadata ? JSON.stringify(trace.metadata) : null,
      ],
    );
  }

  async traces(field: 'trace_id' | 'evaluation_id', value: string) {
    await this.initialize();
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      'SELECT trace_id AS traceId,evaluation_id AS evaluationId,test_case_id AS testCaseId,metadata FROM traces WHERE ' +
        field +
        '=?',
      [value],
    );
    return rows.map((r) => ({
      traceId: String(r.traceId),
      evaluationId: String(r.evaluationId),
      testCaseId: String(r.testCaseId),
      metadata: decode(r.metadata),
    }));
  }

  async add(traceId: string, spans: SpanData[], skip: boolean) {
    await this.initialize();
    if (!skip && !(await this.traces('trace_id', traceId)).length)
      return { stored: false, reason: `Trace ${traceId} not found` };
    if (spans.length) {
      const rows = spans.map((s) => [
        traceId,
        s.spanId,
        s.parentSpanId ?? null,
        s.name,
        s.startTime,
        s.endTime ?? null,
        s.attributes ? JSON.stringify(s.attributes) : null,
        s.statusCode ?? null,
        s.statusMessage ?? null,
      ]);
      await this.pool.query(
        'INSERT INTO spans(trace_id,span_id,parent_span_id,name,start_time,end_time,attributes,status_code,status_message) VALUES ? ON DUPLICATE KEY UPDATE span_id=VALUES(span_id)',
        [rows],
      );
    }
    return { stored: true };
  }

  async spans(traceId: string): Promise<(typeof spansTable.$inferSelect)[]> {
    await this.initialize();
    const [rows] = await this.pool.execute<RowDataPacket[]>(
      'SELECT trace_id AS traceId,span_id AS spanId,parent_span_id AS parentSpanId,name,start_time AS startTime,end_time AS endTime,attributes,status_code AS statusCode,status_message AS statusMessage FROM spans WHERE trace_id=? ORDER BY start_time,span_id',
      [traceId],
    );
    return rows.map((r) => ({
      ...r,
      id: r.spanId,
      attributes: decode(r.attributes),
    })) as (typeof spansTable.$inferSelect)[];
  }

  async deleteOld(retentionDays: number) {
    await this.initialize();
    const cutoff = Date.now() - retentionDays * 86400000;
    const client = await this.pool.getConnection();
    try {
      await client.beginTransaction();
      await client.execute(
        'DELETE FROM spans WHERE trace_id IN (SELECT trace_id FROM traces WHERE created_at<?)',
        [cutoff],
      );
      await client.execute('DELETE FROM traces WHERE created_at<?', [cutoff]);
      await client.commit();
    } catch (e) {
      await client.rollback();
      throw e;
    } finally {
      client.release();
    }
  }
}
