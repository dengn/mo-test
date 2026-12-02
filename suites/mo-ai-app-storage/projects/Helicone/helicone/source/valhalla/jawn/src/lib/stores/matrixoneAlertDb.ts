import { randomUUID } from "node:crypto";
import { createPool, type Pool } from "mysql2/promise";
import type { Result } from "../../packages/common/result";

let pool: Pool | undefined;

// Only the parameterized statements owned by AlertStore are sent through this adapter.
export async function executeAlertQuery<T>(url: string, query: string, parameters: unknown[]): Promise<Result<T[],string>> {
  try {
    pool ??= createPool(url);
    const args: unknown[] = [];
    const sql = query.replace(/\bgrouping\b/g, String.fromCharCode(96) + "grouping" + String.fromCharCode(96)).replace(/\$(\d+)/g, (_, idx) => {
      const value=parameters[Number(idx)-1] ?? null;
      args.push(Array.isArray(value) ? JSON.stringify(value) : value);
      return "?";
    });
    if (/^\s*INSERT INTO alert\s*\(/i.test(sql)) {
      const id=randomUUID();
      const statement=sql.replace(/(INSERT INTO alert\s*\()/i,"$1id, ").replace(/(VALUES\s*\()/i,"$1?, ").replace(/\s+RETURNING id\s*$/i,"");
      await pool.execute(statement,[id,...args] as never);
      return {data:[{id} as T],error:null};
    }
    const [result]=await pool.query(sql,args);
    const rows=Array.isArray(result) ? result.map(row=>{
      const out={...row};
      for(const field of ["emails","slack_channels","filter"]){
        if(typeof out[field]==="string")out[field]=JSON.parse(out[field]);
      }
      for(const field of ["soft_delete","grouping_is_property"]){
        if(out[field]!==null && out[field]!==undefined)out[field]=Boolean(out[field]);
      }
      return out as T;
    }) : [];
    return {data:rows,error:null};
  } catch(error) {
    return {data:null,error:error instanceof Error?error.message:String(error)};
  }
}
