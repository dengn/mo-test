"""Execute portable, self-contained upstream table definitions on the native server."""
import hashlib,json,re
from pathlib import Path
import pymysql
import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel
root=Path(__file__).resolve().parents[1];out=root/"results"
proof=json.loads((out/"main-live-verified.json").read_text())
def create_chunks(s):
    pattern=r'\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[`"\[]?[\w]+[`"\]]?\s*\.\s*)?[`"\[]?[\w]+[`"\]]?\s*\('
    for m in re.finditer(pattern,s,re.I):
        start=m.start();end=s.find(';',m.end(),m.end()+22000)
        if end!=-1:yield s[start:end+1]
def convert(chunk):
    low=chunk.lower()
    if any(x in low for x in ('/*','--','foreign key','references ',' temporary ',' tablespace ','engine=','partition by',' like ',' as select','execute','outfile','load_file',';select')):return
    for dialect in ("mysql","postgres","sqlite"):
        try:
            t=sqlglot.parse_one(chunk,dialect=dialect)
            if not isinstance(t,exp.Create) or t.args.get("kind")!="TABLE" or t.args.get("expression") or t.args.get("properties"):continue
            schema=t.this
            if not isinstance(schema,exp.Schema) or not isinstance(schema.this,exp.Table) or schema.this.db or schema.this.catalog:continue
            table=schema.this.name
            if not re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]{0,55}',table):return
            # Freeze a narrow grammar for executing upstream DDL, with no function calls outside literal defaults.
            allowed={"Create","Schema","Table","Identifier","ColumnDef","DataType","DataTypeParam","Literal","ColumnConstraint","NotNullColumnConstraint","PrimaryKeyColumnConstraint","AutoIncrementColumnConstraint","DefaultColumnConstraint","UniqueColumnConstraint","PrimaryKey","Boolean","Null","Paren","CurrentTimestamp","CurrentDate","Neg","Constraint"}
            if any(type(x).__name__ not in allowed for x in t.walk()):continue
            sql=t.sql(dialect="mysql",unsupported_level=ErrorLevel.RAISE)
            if len(sql)>22000:continue
            columns=[e.name for e in schema.expressions if isinstance(e,exp.ColumnDef)]
            if columns:return dialect,table,columns,sql
        except Exception:continue
def run(row):
    name=row["project"];db="schema_"+hashlib.sha256(name.encode()).hexdigest()[:12]+"_"+proof["sha"][:8]
    results=[];attempted=set()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as conn,conn.cursor() as c:
        c.execute("select version()");assert c.fetchone()[0]==proof["version"]
        prefix=db
        attempt=1
        c.execute("SHOW DATABASES")
        existing={row[0] for row in c.fetchall()}
        while db in existing:
            attempt+=1
            db=f"{prefix}_{attempt}"
        c.execute(f'CREATE DATABASE `{db}`');conn.select_db(db)
        for s in row["schemas"]:
            raw=(out/"pinned-schemas"/(s["sha256"]+".sql")).read_bytes();assert hashlib.sha256(raw).hexdigest()==s["sha256"]
            for chunk in create_chunks(raw.decode(errors="replace")):
                try:entry=convert(chunk)
                except Exception:entry=None
                if not entry:continue
                read,table,cols,sql=entry
                if table in attempted:continue
                attempted.add(table)
                result=dict(table=table,parse_dialect=read,source=s["source"],source_sha256=s["sha256"],original=chunk,matrixone_ddl=sql)
                try:
                    c.execute(sql);c.execute(f"SHOW COLUMNS FROM `{table}`")
                    observed=[col[0] for col in c.fetchall()]
                    assert [x.lower() for x in observed]==[x.lower() for x in cols],observed
                    c.execute(f"SHOW CREATE TABLE `{table}`");result.update(created=True,reflected=c.fetchone()[1])
                except Exception as e:result.update(created=False,error=str(e))
                results.append(result)
                if len(results)>=8:break
            if len(results)>=8:break
    return dict(project=name,commit=row["commit"],matrixone=proof['sha'],scope="isolated native DDL and reflected column names; no application requests",tables=results)
target=out/"native-schema-probes.jsonl"
completed={v["project"] for line in target.read_text().splitlines() if (v:=json.loads(line))["matrixone"]==proof["sha"]} if target.exists() else set()
with target.open("a") as file:
    for line in (out/"pinned-schema-inventory.jsonl").read_text().splitlines():
        row=json.loads(line)
        if not row["schemas"] or row["project"] in completed:continue
        record=run(row);file.write(json.dumps(record,ensure_ascii=False)+"\n");file.flush()
