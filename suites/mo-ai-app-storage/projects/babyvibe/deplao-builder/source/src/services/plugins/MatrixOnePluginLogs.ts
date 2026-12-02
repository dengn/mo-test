type LogInput = { plugin_id: string; level: string; message: string; created_at: number };
type LogRow = { id: number; level: string; message: string; created_at: number };

/** The configured database belongs to a single Deplao workspace. */
export class MatrixOnePluginLogs {
    private db: { query(sql: string, values?: unknown[]): any };

    constructor(dsn: string) {
        const url = new URL(dsn);
        if (url.protocol !== 'matrixone:' || url.pathname.length < 2) {
            throw new Error('Expected a MatrixOne database URL for this workspace');
        }
        const Client = require('sync-mysql');
        this.db = new Client({
            host: url.hostname, port: Number(url.port || 6001),
            user: decodeURIComponent(url.username), password: decodeURIComponent(url.password),
            database: decodeURIComponent(url.pathname.slice(1)), charset: 'UTF8MB4',
        });
        this.db.query(`CREATE TABLE IF NOT EXISTS plugin_logs (
            id BIGINT PRIMARY KEY AUTO_INCREMENT, plugin_id VARCHAR(255) NOT NULL,
            level VARCHAR(16) NOT NULL, message TEXT NOT NULL, created_at BIGINT NOT NULL,
            INDEX idx_plugin_logs (plugin_id, id))`);
    }

    insert(rows: LogInput[]): void {
        const values = rows.flatMap(r => [r.plugin_id, r.level, r.message, r.created_at]);
        const placeholders = rows.map(() => '(?,?,?,?)').join(',');
        this.db.query('INSERT INTO plugin_logs (plugin_id,level,message,created_at) VALUES ' + placeholders, values);
    }

    prune(keep: number): void {
        const plugins: {plugin_id: string}[] = this.db.query('SELECT DISTINCT plugin_id FROM plugin_logs');
        for (const { plugin_id } of plugins) {
            const [cut] = this.db.query('SELECT id FROM plugin_logs WHERE plugin_id=? ORDER BY id DESC LIMIT 1 OFFSET ?', [plugin_id, keep]);
            if (cut) this.db.query('DELETE FROM plugin_logs WHERE plugin_id=? AND id<=?', [plugin_id, cut.id]);
        }
    }

    list(id: string, limit: number): LogRow[] {
        return this.db.query('SELECT id,level,message,created_at FROM plugin_logs WHERE plugin_id=? ORDER BY id DESC LIMIT ?', [id, limit]);
    }

    clear(id: string): void {
        this.db.query('DELETE FROM plugin_logs WHERE plugin_id=?', [id]);
    }
}
