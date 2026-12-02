"""Relational persistence for DeepTutor's per-chapter reading quiz rewards."""
import time
from sqlalchemy import create_engine

class MatrixOneRewards:
    def __init__(self,url):
        self.engine=create_engine(url,pool_pre_ping=True)
        with self.engine.begin() as c:
            if "matrixone" not in c.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("Expected a MatrixOne reward store")
            c.exec_driver_sql("CREATE TABLE IF NOT EXISTS reading_quiz_rewards(material_id VARCHAR(1024),locator BIGINT,stars BIGINT NOT NULL,updated_at DOUBLE NOT NULL,PRIMARY KEY(material_id,locator))")

    def upsert(self,material_id,locator,stars):
        material=str(material_id or "").strip()
        if not material:raise ValueError("material_id is required")
        locator=int(locator);stars=max(1,int(stars));now=time.time()
        with self.engine.begin() as c:
            c.exec_driver_sql("INSERT INTO reading_quiz_rewards VALUES (%s,%s,0,%s) ON DUPLICATE KEY UPDATE stars=reading_quiz_rewards.stars",(material,locator,now))
            previous=c.exec_driver_sql("SELECT stars FROM reading_quiz_rewards WHERE material_id=%s AND locator=%s FOR UPDATE",(material,locator)).scalar_one()
            if stars>previous:
                c.exec_driver_sql("UPDATE reading_quiz_rewards SET stars=%s,updated_at=%s WHERE material_id=%s AND locator=%s",(stars,now,material,locator))
        return {"locator":locator,"stars":max(stars,previous),"updated_at":now,"awarded":stars>previous}

    def list(self,material):
        with self.engine.connect() as c:
            rows=c.exec_driver_sql("SELECT locator,stars,updated_at FROM reading_quiz_rewards WHERE material_id=%s ORDER BY locator",(str(material or "").strip(),)).mappings().all()
            return [dict(row) for row in rows]

    def totals(self,materials):
        wanted=tuple(dict.fromkeys(str(item).strip() for item in materials if str(item).strip()))
        if not wanted:return {}
        slots=",".join("%s" for _ in wanted)
        with self.engine.connect() as c:
            rows=c.exec_driver_sql(f"SELECT material_id,SUM(stars) FROM reading_quiz_rewards WHERE material_id IN ({slots}) GROUP BY material_id",wanted)
            return {key:int(stars) for key,stars in rows}
