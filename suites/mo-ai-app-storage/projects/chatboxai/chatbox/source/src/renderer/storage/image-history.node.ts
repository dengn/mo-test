import { DatabaseSync } from 'node:sqlite'
import { fileURLToPath } from 'node:url'
import { createPool, type RowDataPacket } from 'mysql2/promise'
import { SQLiteImageGenerationStorage, type ImageHistoryConnection } from './SQLiteImageGenerationStorage'
import { CAPACITOR_IMAGE_GENERATION_SCHEMA_SQL } from '../../../packages/chatbox-core/src/persistence/capacitor-compatible-schema'

export function openImageHistory(url: URL): SQLiteImageGenerationStorage {
  return new SQLiteImageGenerationStorage(async () => {
    if (url.protocol === 'file:') {
      const db = new DatabaseSync(fileURLToPath(url))
      db.exec(CAPACITOR_IMAGE_GENERATION_SCHEMA_SQL)
      return {
        query: async (sql, args = []) => ({ values: db.prepare(sql).all(...args) }),
        run: async (sql, args = []) => { db.prepare(sql).run(...args); return {} },
        execute: async (sql) => { db.exec(sql); return {} },
      } as ImageHistoryConnection
    }
    if (url.protocol !== 'matrixone:') throw new Error('Expected SQLite file or MatrixOne endpoint')
    const db = createPool({host:url.hostname,port:Number(url.port || 6001),user:decodeURIComponent(url.username),
      password:decodeURIComponent(url.password),database:decodeURIComponent(url.pathname.slice(1))})
    try {
      await db.query(`CREATE TABLE IF NOT EXISTS image_generation (
        id VARCHAR(255) PRIMARY KEY, prompt LONGTEXT NOT NULL, reference_images LONGTEXT NOT NULL,
        generated_images LONGTEXT NOT NULL,generated_image_thumbnails LONGTEXT,created_at BIGINT NOT NULL,
        model_provider VARCHAR(255) NOT NULL,model_id VARCHAR(255) NOT NULL,dalle_style VARCHAR(32),
        image_generate_num INT,status VARCHAR(32) NOT NULL,parent_id LONGTEXT,error LONGTEXT,error_code LONGTEXT,
        error_item_uuid VARCHAR(128),task_id VARCHAR(255),aspect_ratio VARCHAR(32),source LONGTEXT,
        INDEX idx_image_generation_created_at(created_at))`)
      const columns = async () => {
        const [rows] = await db.query<RowDataPacket[]>('SHOW COLUMNS FROM image_generation')
        return new Map(rows.map(row => [String(row.Field), String(row.Type).toLowerCase()]))
      }
      const current = await columns()
      const required = ['prompt', 'reference_images', 'generated_images']
      const optional = ['generated_image_thumbnails', 'parent_id', 'error', 'error_code', 'source']
      for (const name of [...required, ...optional]) {
        if (current.get(name) !== 'text') continue
        const nullable = required.includes(name) ? 'NOT NULL' : 'NULL'
        try {
          await db.query(`ALTER TABLE image_generation MODIFY COLUMN ${name} LONGTEXT ${nullable}`)
        } catch (error) {
          if ((await columns()).get(name) !== 'longtext') throw error
        }
      }
    } catch (error) {
      await db.end()
      throw error
    }
    return {
      query: async (sql, args = []) => { const [rows]=await db.query(sql,args); return {values:rows} },
      run: async (sql, args = []) => { await db.query(sql,args); return {} },
      execute: async (sql) => { await db.query(sql); return {} },
    } as ImageHistoryConnection
  })
}
