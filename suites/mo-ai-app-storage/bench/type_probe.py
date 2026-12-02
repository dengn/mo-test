import pymysql
db=pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True)
with db.cursor() as c:
 c.execute('CREATE DATABASE probe_json_6674873f')
 c.execute('USE probe_json_6674873f')
 for i,col in enumerate(["JSON NOT NULL DEFAULT ('{}')","TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(j))","VARCHAR(65535) NOT NULL DEFAULT '{}' CHECK (json_valid(j))","LONGTEXT NOT NULL DEFAULT '{}' CHECK (json_valid(j))"]):
  try:
   c.execute(f'CREATE TABLE p{i} (id INT PRIMARY KEY, j {col})')
   c.execute(f'INSERT INTO p{i} (id) VALUES (1)')
   c.execute(f'SELECT j FROM p{i}');print(i,'default',c.fetchall())
   try:c.execute(f"INSERT INTO p{i} VALUES (2,'invalid')");print(i,'accepted invalid')
   except Exception as e:print(i,'rejected invalid',str(e)[:150])
  except Exception as e:print(i,str(e)[:200])
