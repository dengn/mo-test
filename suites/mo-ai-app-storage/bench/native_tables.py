import json,re
from pathlib import Path
import pymysql
def audit_schema(name):
    if not re.fullmatch(r'(case_|life_)[a-z0-9_]+',name):raise ValueError(name)
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=name) as conn,conn.cursor() as cur:
        cur.execute('SHOW FULL TABLES')
        rows={}
        for table,kind in cur.fetchall():
            if kind.upper()!="BASE TABLE":continue
            escaped=table.replace("`","``");cur.execute(f"SELECT COUNT(*) FROM `{escaped}`")
            rows[table]=cur.fetchone()[0]
    assert rows and any(rows.values()),f"No populated native table in {name}"
    return {"database":name,"table_counts":rows}
if __name__=="__main__":
    out=Path(__file__).resolve().parents[1]/'results'
    for proof in out.glob("case_*/verified.json"):
        folder=proof.parent
        result=audit_schema(folder.name)
        (folder/'native-tables.json').write_text(json.dumps(result,indent=2))
        print(folder.name,len(result['table_counts']))
