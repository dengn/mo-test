import pymysql
db=pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True)
with db.cursor() as c:
 c.execute('CREATE DATABASE probe_sequence_6674873f')
 c.execute('USE probe_sequence_6674873f')
 for q in ("CREATE SEQUENCE test_seq AS INT START WITH 1","SELECT nextval('test_seq')","CREATE TABLE f (pk INT PRIMARY KEY, id VARCHAR(32) AS (concat('OF',pk)) STORED UNIQUE)","INSERT INTO f (pk) VALUES (nextval('test_seq'))","SELECT * FROM f"):
  try:c.execute(q);print(q,c.fetchall())
  except Exception as e:print(q,e)
