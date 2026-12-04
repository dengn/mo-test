"""DB-API adapter for the SQLite call patterns used by the selected application modules."""
import collections, datetime, os, re, sqlite3
import pymysql
from sqlite3 import Row, IntegrityError, DatabaseError, OperationalError, Error, Connection as SQLiteConnection, Binary, PARSE_DECLTYPES

class Record(tuple):
    def __new__(cls, values, names):
        row=super().__new__(cls,values);row.columns=names;return row
    def keys(self):return self.columns
    def __getitem__(self,key):return super().__getitem__(self.columns.index(key) if isinstance(key,str) else key)

tokens=re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|[?]""")
def translate(query):
    stmt=re.sub(r"^(?:\\s*--[^\\n]*(?:\\n|$))+", "", query.strip()).strip()
    if re.match(r'create\s+table',stmt,re.I):
        stmt=re.sub(r'(\b[A-Za-z_][A-Za-z_0-9]*\s+)BLOB\b',r'\1MEDIUMBLOB',stmt,flags=re.I)
        stmt=re.sub(r'\bINTEGER\s+PRIMARY KEY(?:\s+AUTOINCREMENT)?', 'BIGINT AUTO_INCREMENT PRIMARY KEY',stmt,flags=re.I)
        stmt=re.sub(r'\bINTEGER\b','BIGINT',stmt,flags=re.I)
        stmt=re.sub(r'\b(\w+)\s+TEXT\b',lambda m:m[1]+(' VARCHAR(512)' if re.search(r'(?:id$|_at$|timestamp|^name$|^key$|^role$|^model$|^session$|^namespace$|(?:_|^)key$|(?:_|^)hash$|^source$)',m[1],re.I) or re.match(r'\s+(?:PRIMARY KEY|UNIQUE)',stmt[m.end():],re.I) else ' MEDIUMTEXT'),stmt,flags=re.I)
        stmt=re.sub(r"DEFAULT\s+\(datetime\('now'\)\)",'DEFAULT CURRENT_TIMESTAMP',stmt,flags=re.I)
    stmt=re.sub(r'\bINSERT OR IGNORE\b','INSERT IGNORE',stmt,flags=re.I)
    stmt=re.sub(r'\bINSERT OR REPLACE\b','REPLACE',stmt,flags=re.I)
    stmt=re.sub(r'\bON CONFLICT\s*\(\s*(\w+)(?:\s*,\s*\w+)*\s*\)\s+DO NOTHING\b',r'ON DUPLICATE KEY UPDATE \1=\1',stmt,flags=re.I)
    if re.search(r'\bON CONFLICT\s*\([^()]+\)\s+DO UPDATE SET\b',stmt,re.I):
        stmt=re.sub(r'\bON CONFLICT\s*\([^()]+\)\s+DO UPDATE SET\b','ON DUPLICATE KEY UPDATE',stmt,flags=re.I)
        stmt=re.sub(r'\bexcluded\.(\w+)\b',r'VALUES(\1)',stmt,flags=re.I)
    # Quote a column named key, while retaining SQL constraint and upsert keywords.
    if re.search(r'\bkey\b',stmt,re.I):
        parts=re.split(r"('[^']*(?:''[^']*)*'|`[^`]*`)",stmt)
        for i in range(0,len(parts),2):
            parts[i]=re.sub(r'\bkey\b',lambda m: m[0] if re.search(r'(?:PRIMARY|FOREIGN|DUPLICATE|UNIQUE|ADD|DROP)\s+$',parts[i][:m.start()],re.I) else '`key`',parts[i],flags=re.I)
        stmt=''.join(parts)
    stmt=re.sub(r"strftime\('%s',\s*'now'\)","UNIX_TIMESTAMP()",stmt,flags=re.I)
    return re.sub(r"datetime\('now'\)", 'CURRENT_TIMESTAMP',stmt,flags=re.I)

class Cursor:
    def __init__(self,connection):
        self.conn=connection;self.cursor=connection.raw.cursor()
    def execute(self,query,params=()):
        stmt=translate(query)
        if re.fullmatch(r'PRAGMA\s+journal_mode\s*=\s*WAL;?',stmt,re.I):
            # WAL is a SQLite file setting. A caller inspecting it must see the actual backend.
            stmt="SELECT 'matrixone' AS journal_mode"
        elif re.fullmatch(r'PRAGMA\s+foreign_keys\s*=\s*(ON|1);?',stmt,re.I):
            stmt='SET FOREIGN_KEY_CHECKS=1'
        elif re.fullmatch(r'PRAGMA\s+(?:temp_store\s*=\s*MEMORY|auto_vacuum\s*=\s*INCREMENTAL|incremental_vacuum|wal_autocheckpoint\s*=\s*\d+|synchronous\s*=\s*(?:NORMAL|FULL|[12])|busy_timeout\s*=\s*\d+)\s*;?',stmt,re.I):
            stmt="SELECT 'engine-managed' AS sqlite_file_setting"
        elif table_info:=re.fullmatch(r'PRAGMA\s+table_info\(\s*[`\'"]?(\w+)[`\'"]?\s*\)\s*;?',stmt,re.I):
            stmt=("SELECT ordinal_position-1 AS cid,column_name AS name,column_type AS type,"
                  "IF(is_nullable='NO',1,0) AS `notnull`,column_default AS dflt_value,"
                  "IF(column_key='PRI',1,0) AS pk FROM information_schema.columns "
                  "WHERE table_schema=DATABASE() AND table_name=? ORDER BY ordinal_position")
            params=(table_info[1],)
        index=re.match(r'CREATE\s+(UNIQUE\s+)?INDEX\s+IF\s+NOT\s+EXISTS\s+([A-Za-z0-9_]+)\s+ON\s+`?([A-Za-z0-9_]+)`?',stmt,re.I)
        if index:
            self.cursor.execute('SHOW INDEX FROM `'+index[3]+'`')
            columns=[d[0].lower() for d in self.cursor.description]
            if any(str(r[columns.index('key_name')]).lower()==index[2].lower() for r in self.cursor.fetchall()):return self
            stmt=re.sub(r'IF\s+NOT\s+EXISTS\s+','',stmt,count=1,flags=re.I)
        args=params if isinstance(params,dict) else tuple(params)
        if isinstance(args,dict):
            fields=re.compile(r'''(?:'(?:[^']|'')*'|"(?:""|[^"])*")|:([a-zA-Z_][a-zA-Z_0-9]*)''')
            stmt=fields.sub(lambda m: '%('+m[1]+')s' if m[1] else m[0],stmt.replace('%','%%'))
        elif args:stmt=tokens.sub(lambda x:'%s' if x[0]=='?' else x[0],stmt.replace('%','%%'))
        try:self.cursor.execute(stmt,args if args else None)
        except pymysql.IntegrityError as exc:raise sqlite3.IntegrityError(str(exc)) from exc
        return self
    def executescript(self,script):
        self.conn.executescript(script)
        return self
    def executemany(self,q,rows):
        for args in rows:self.execute(q,args)
        return self
    def _record(self,row):
        if row is None:return None
        values=tuple(v.isoformat(' ') if isinstance(v,datetime.datetime) else v for v in row)
        if self.conn.row_factory is Row:return Record(values,tuple(d[0] for d in self.cursor.description))
        return values
    def fetchone(self):return self._record(self.cursor.fetchone())
    def fetchall(self):return [self._record(row) for row in self.cursor.fetchall()]
    def __iter__(self):return iter(self.fetchall())
    def __getattr__(self,name):return getattr(self.cursor,name)

class Connection:
    def __init__(self,db,autocommit=False):
        if not re.fullmatch(r'x200_[a-z0-9_]+',db):raise ValueError(db)
        self.raw=pymysql.connect(host='127.0.0.1',port=16061,user='root',password='111',database=db,charset='utf8mb4',autocommit=autocommit,connect_timeout=10,read_timeout=40,write_timeout=40)
        self.row_factory=None
    def cursor(self):return Cursor(self)
    def execute(self,q,args=()):return self.cursor().execute(q,args)
    def executemany(self,q,rows):return self.cursor().executemany(q,rows)
    def executescript(self,script):
        pending=''
        for ch in script:
            pending+=ch
            if ch==';' and sqlite3.complete_statement(pending):
                self.execute(pending)
                pending=''
        if pending.strip():self.execute(pending)
    def commit(self):self.raw.commit()
    def rollback(self):self.raw.rollback()
    def close(self):self.raw.close()
    def __enter__(self):return self
    def __exit__(self,kind,value,tb):
        if kind:self.rollback()
        else:self.commit()
    def __del__(self):
        if getattr(self,'raw',None) is not None and self.raw.open:self.raw.close()
def connect(path,*args,**kwargs):
    db=os.environ.get('X50_DATABASE')
    if not db:return sqlite3.connect(path,*args,**kwargs)
    auto=kwargs.get('autocommit') is True or ('autocommit' not in kwargs and kwargs.get('isolation_level','') is None)
    return Connection(db,autocommit=auto)
