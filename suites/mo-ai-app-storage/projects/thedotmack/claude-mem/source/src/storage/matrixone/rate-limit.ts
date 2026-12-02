// SPDX-License-Identifier: Apache-2.0
import { createPool, type RowDataPacket } from 'mysql2/promise';
import type { RateLimitResult } from '../postgres/rate-limit.js';

type Hit = {subjectId: string; windowStart: Date; limit: number};

export class MatrixOneRateLimitRepository {
  private readonly pool;
  private ready?: Promise<void>;

  constructor(url: string) { this.pool=createPool(url); }

  private async initialize() {
    const [version] = await this.pool.query<RowDataPacket[]>('SELECT VERSION() AS version');
    if (!String(version[0].version).toLowerCase().includes('matrixone')) throw Error('Expected MatrixOne for rate limits');
    await this.pool.query('CREATE TABLE IF NOT EXISTS rate_limit_counters (subject_id VARCHAR(255), window_start BIGINT, hits BIGINT NOT NULL, PRIMARY KEY(subject_id,window_start))');
  }

  async hit(input: Hit): Promise<RateLimitResult> {
    this.ready ??= this.initialize().catch(error=>{this.ready=undefined;throw error});
    await this.ready;
    const connection=await this.pool.getConnection();
    try {
      await connection.beginTransaction();
      const keys=[input.subjectId,input.windowStart.getTime()];
      await connection.query('INSERT INTO rate_limit_counters(subject_id,window_start,hits) VALUES(?,?,1) ON DUPLICATE KEY UPDATE hits=hits+1',keys);
      const [rows]=await connection.query<RowDataPacket[]>('SELECT hits FROM rate_limit_counters WHERE subject_id=? AND window_start=?',keys);
      const count=Number(rows[0].hits);
      await connection.commit();
      return {allowed: count<=input.limit,count,limit:input.limit,windowStart:input.windowStart};
    } catch(error) {
      await connection.rollback();
      throw error;
    } finally {connection.release();}
  }

  close() {return this.pool.end();}
}
