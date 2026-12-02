import { randomUUID } from "node:crypto";
import { createPool, type PoolConnection, type RowDataPacket } from "mysql2/promise";
import { NotFoundError } from "@/lib/api/errors";
import type { CustomModelCost } from "./index";

const url = process.env.LMNR_COST_MATRIXONE_URL;
const pool = url ? createPool(url) : undefined;
const fields = "id,project_id AS projectId,provider,model,costs,created_at AS createdAt,updated_at AS updatedAt";

function unpack(row: RowDataPacket): CustomModelCost {
  return { id: row.id, projectId: row.projectId, provider: row.provider, model: row.model,
    costs: typeof row.costs === "string" ? JSON.parse(row.costs) : row.costs,
    createdAt: row.createdAt, updatedAt: row.updatedAt };
}

async function transact<T>(operation: (client: PoolConnection) => Promise<T>): Promise<T> {
  const client = await pool!.getConnection();
  try {
    await client.beginTransaction();
    const result = await operation(client);
    await client.commit();
    return result;
  } catch (error) {
    await client.rollback();
    throw error;
  } finally {
    client.release();
  }
}

async function insert(client: PoolConnection, projectId: string, provider: string, model: string, costs: Record<string, number>) {
  const id = randomUUID();
  const now = new Date().toISOString();
  await client.execute("INSERT INTO custom_model_costs(id,project_id,provider,model,costs,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
    [id, projectId, provider, model, JSON.stringify(costs), now, now]);
  return { id, projectId, provider, model, costs, createdAt: now, updatedAt: now };
}

export const matrixOneCosts = pool && {
  async list(projectId: string) {
    const [rows] = await pool.execute<RowDataPacket[]>("SELECT "+fields+" FROM custom_model_costs WHERE project_id=? ORDER BY created_at,id", [projectId]);
    return rows.map(unpack);
  },
  async save(id: string | undefined, project: string, provider: string, model: string, costs: Record<string,number>) {
    return transact(async client => {
      if (!id) return insert(client, project, provider, model, costs);
      const [rows] = await client.execute<RowDataPacket[]>("SELECT "+fields+" FROM custom_model_costs WHERE id=? AND project_id=? FOR UPDATE",[id,project]);
      if (!rows.length) throw new NotFoundError("Custom model cost not found");
      const updatedAt = new Date().toISOString();
      await client.execute("UPDATE custom_model_costs SET provider=?,model=?,costs=?,updated_at=? WHERE id=? AND project_id=?",
        [provider,model,JSON.stringify(costs),updatedAt,id,project]);
      return {...unpack(rows[0]), provider,model,costs,updatedAt};
    });
  },
  async remove(project: string, id: string) {
    return transact(async client => {
      const [rows] = await client.execute<RowDataPacket[]>("SELECT model,provider FROM custom_model_costs WHERE project_id=? AND id=? FOR UPDATE",[project,id]);
      if (!rows.length) throw new NotFoundError("Custom model cost not found");
      await client.execute("DELETE FROM custom_model_costs WHERE project_id=? AND id=?",[project,id]);
      return [{provider:String(rows[0].provider),model:String(rows[0].model)}];
    });
  },
  async copy(project: string, source: CustomModelCost[]) {
    return transact(async client => {
      await client.execute("DELETE FROM custom_model_costs WHERE project_id=?", [project]);
      const rows = [];
      for (const cost of source) rows.push(await insert(client,project,cost.provider,cost.model,cost.costs));
      return rows;
    });
  },
};
