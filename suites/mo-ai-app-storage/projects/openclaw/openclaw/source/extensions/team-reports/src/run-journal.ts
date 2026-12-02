import { createRequire } from "node:module";
import type { SQLInputValue } from "node:sqlite";
import type { ReportRun, TeamReportsOperations } from "./store-contract.js";
import { runPeriodsSchema, runStatsSchema } from "./store-schema.js";

interface Statements {
  prepare(sql: string): {
    run(...args: SQLInputValue[]): {changes: number | bigint};
    all(...args: SQLInputValue[]): Record<string, unknown>[];
  };
}

export class ReportRunJournal {
  constructor(private db: Statements, private dispose?: () => void) {}

  start(run: TeamReportsOperations["startRun"]["input"]): void {
    this.db.prepare("INSERT INTO team_reports_runs(id,kind,started_at_ms,status,periods_json) VALUES(?,?,?,'running',?)")
      .run(run.id, run.kind, run.startedAtMs, JSON.stringify(run.periods));
  }

  finish(id: string, result: TeamReportsOperations["finishRun"]["input"]["result"]): void {
    const updated = this.db.prepare("UPDATE team_reports_runs SET finished_at_ms=?,status=?,stats_json=?,error=? WHERE id=? AND status='running'")
      .run(result.finishedAtMs,result.status,result.stats ? JSON.stringify(result.stats) : null,result.error?.slice(0,2000) ?? null,id);
    if (Number(updated.changes) !== 1) throw new Error(`Team Reports run ${id} is not running.`);
  }

  list(limit: number, filter: TeamReportsOperations["listRuns"]["input"]["filter"]): ReportRun[] {
    const where = [];
    const args: SQLInputValue[] = [];
    if (filter.kind) { where.push("kind=?"); args.push(filter.kind); }
    if (filter.status) { where.push("status=?"); args.push(filter.status); }
    const condition = where.length ? " WHERE "+where.join(" AND ") : "";
    return this.db.prepare("SELECT * FROM team_reports_runs"+condition+" ORDER BY started_at_ms DESC,id ASC LIMIT ?")
      .all(...args,limit).map(row => ({
        id: String(row.id), kind: row.kind as ReportRun["kind"], startedAtMs: Number(row.started_at_ms),
        finishedAtMs: row.finished_at_ms == null ? null : Number(row.finished_at_ms), status: row.status as ReportRun["status"],
        periods: runPeriodsSchema.parse(JSON.parse(String(row.periods_json))),
        stats: row.stats_json == null ? null : runStatsSchema.parse(JSON.parse(String(row.stats_json))),
        error: row.error == null ? null : String(row.error),
      }));
  }

  prune(cutoff: number): number {
    return Number(this.db.prepare("DELETE FROM team_reports_runs WHERE started_at_ms<? AND status!='running'").run(cutoff).changes);
  }

  close(): void { this.dispose?.(); }
}

export function openReportRunJournal(sqlite: Statements, url?: string): ReportRunJournal {
  if (!url) return new ReportRunJournal(sqlite);
  const endpoint = new URL(url);
  if (endpoint.protocol !== "matrixone:" || endpoint.pathname.length < 2) throw new Error("Expected a MatrixOne database for this team's report runs");
  const Client = createRequire(import.meta.url)("sync-mysql");
  const db = new Client({host:endpoint.hostname,port:Number(endpoint.port || 6001),database:decodeURIComponent(endpoint.pathname.slice(1)),
    user:decodeURIComponent(endpoint.username),password:decodeURIComponent(endpoint.password),charset:"UTF8MB4"});
  try {
    db.query(`CREATE TABLE IF NOT EXISTS team_reports_runs (
      id VARCHAR(512) PRIMARY KEY,kind VARCHAR(32) NOT NULL,started_at_ms BIGINT NOT NULL,finished_at_ms BIGINT,
      status VARCHAR(16) NOT NULL,periods_json LONGTEXT NOT NULL,stats_json LONGTEXT,error TEXT,INDEX run_started(started_at_ms))`);
    const columns = () => new Map<string, string>(db.query("SHOW COLUMNS FROM team_reports_runs")
      .map((row: {Field: string; Type: string}) => [row.Field, row.Type.toLowerCase()]));
    const original = columns();
    for (const [name, definition] of [["periods_json", "LONGTEXT NOT NULL"], ["stats_json", "LONGTEXT"]] as const) {
      if (original.get(name) === "longtext") continue;
      try {
        db.query(`ALTER TABLE team_reports_runs MODIFY COLUMN ${name} ${definition}`);
      } catch (error) {
        if (columns().get(name) !== "longtext") throw error;
      }
    }
  } catch (error) {
    db.dispose();
    throw error;
  }
  return new ReportRunJournal({prepare(sql) {
    return {run:(...args)=>({changes:db.query(sql,args).affectedRows}),all:(...args)=>db.query(sql,args)};
  }},()=>db.dispose());
}
