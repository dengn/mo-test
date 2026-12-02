import re
import sys
import pymysql

def create(name):
    if not re.fullmatch(r"memos_dec_[a-z0-9_]+", name):
        raise ValueError(name)
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as db:
        with db.cursor() as c:
            c.execute(f"CREATE DATABASE `{name}`")

if __name__ == "__main__":
    create(sys.argv[1])
