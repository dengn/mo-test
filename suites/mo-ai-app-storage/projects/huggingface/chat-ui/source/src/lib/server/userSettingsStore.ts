import { createHash } from "node:crypto";
import { BSON, ObjectId } from "mongodb";
import type { Collection, Filter, WithId } from "mongodb";
import type { Pool, RowDataPacket } from "mysql2/promise";
import type { Settings } from "$lib/types/Settings";

type Viewer = { userId: ObjectId } | { sessionId: string; userId?: { $exists: boolean } };
type Change = { $set: Partial<Settings>; $setOnInsert?: Partial<Settings> };

function identity(viewer: Viewer) {
	if ("userId" in viewer && viewer.userId instanceof ObjectId) {
		return { key: "user:" + viewer.userId.toHexString(), owner: { userId: viewer.userId } };
	}
	if ("sessionId" in viewer) {
		return { key: "session:" + viewer.sessionId, owner: { sessionId: viewer.sessionId } };
	}
	throw new Error("A user or session is required to access settings");
}

export class UserSettingsStore {
	private ready?: Promise<Pool>;
	constructor(private mongo: () => Collection<Settings>, private url?: string) {}

	private connection(): Promise<Pool> {
		return this.ready ??= (async () => {
			const { createPool } = await import("mysql2/promise");
			const pool = createPool(this.url!);
			try {
				await pool.query("CREATE TABLE IF NOT EXISTS chat_user_settings (owner_key CHAR(64) PRIMARY KEY, document LONGTEXT NOT NULL)");
				return pool;
			} catch (error) {
				await pool.end();
				this.ready = undefined;
				throw error;
			}
		})();
	}

	async findOne(viewer: Viewer, options?: { projection: Record<string, 1> }) {
		if (!this.url) return this.mongo().findOne(viewer as Filter<Settings>, options);
		const pool = await this.connection();
		const key = createHash("sha256").update(identity(viewer).key).digest("hex");
		const [rows] = await pool.execute<RowDataPacket[]>("SELECT document FROM chat_user_settings WHERE owner_key=?", [key]);
		if (!rows.length) return null;
		const record = BSON.EJSON.parse(rows[0].document) as WithId<Settings>;
		if (!options?.projection) return record;
		const fields = new Set(["_id", ...Object.keys(options.projection)]);
		return Object.fromEntries(Object.entries(record).filter(([k]) => fields.has(k))) as WithId<Settings>;
	}

	async updateOne(viewer: Viewer, change: Change, options?: { upsert: boolean }) {
		if (!this.url) {
			await this.mongo().updateOne(viewer as Filter<Settings>, change, options);
			return;
		}
		const { key, owner } = identity(viewer);
		const hashed = createHash("sha256").update(key).digest("hex");
		const pool = await this.connection();
		const db = await pool.getConnection();
		try {
			await db.beginTransaction();
			if (options?.upsert) {
				const initial = BSON.EJSON.stringify({ ...owner, ...change.$setOnInsert, _id: new ObjectId() });
				await db.execute("INSERT INTO chat_user_settings VALUES (?,?) ON DUPLICATE KEY UPDATE owner_key=VALUES(owner_key)", [hashed, initial]);
			}
			const [rows] = await db.execute<RowDataPacket[]>("SELECT document FROM chat_user_settings WHERE owner_key=? FOR UPDATE", [hashed]);
			if (rows.length) {
				const previous = BSON.EJSON.parse(rows[0].document);
				// Mongo's $set replaces whole fields, including maps of custom prompts.
				const document = BSON.EJSON.stringify({ ...previous, ...change.$set });
				await db.execute("UPDATE chat_user_settings SET document=? WHERE owner_key=?", [document, hashed]);
			}
			await db.commit();
			db.release();
		} catch (error) {
			try {
				await db.rollback();
				db.release();
			} catch {
				db.destroy();
			}
			throw error;
		}
	}
}
