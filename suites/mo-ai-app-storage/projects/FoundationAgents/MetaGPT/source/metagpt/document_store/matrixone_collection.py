"""Chroma-compatible skill add, lookup and delete operations on MatrixOne."""
import hashlib
import json

from sqlalchemy import create_engine


class MatrixOneSkillCollection:
    def __init__(self, url, name, embedding, get_or_create):
        self.embedding = embedding
        self.dimension = len(embedding(["vector dimension"])[0])
        if not 1 <= self.dimension <= 16384:
            raise ValueError("Unsupported embedding dimension")
        self.table = "skill_" + hashlib.sha256(name.encode()).hexdigest()[:40]
        self.engine = create_engine(url, pool_pre_ping=True)
        clause = "IF NOT EXISTS " if get_or_create else ""
        with self.engine.begin() as db:
            db.exec_driver_sql(
                f"CREATE TABLE {clause}{self.table} (doc_id VARCHAR(512) PRIMARY KEY, "
                f"document LONGTEXT NOT NULL, metadata JSON NOT NULL, embedding VECF32({self.dimension}) NOT NULL)"
            )

            columns = db.exec_driver_sql(f"SHOW COLUMNS FROM {self.table}").mappings()
            document_type = next(row["Type"] for row in columns if row["Field"] == "document")
            if document_type.lower() == "text":
                db.exec_driver_sql(f"ALTER TABLE {self.table} MODIFY COLUMN document LONGTEXT NOT NULL")

    def _serialize(self, vector):
        if len(vector) != self.dimension:
            raise ValueError("Wrong embedding dimension")
        return json.dumps([float(x) for x in vector], allow_nan=False)

    def add(self, documents, metadatas, ids):
        records = [(ident, doc, json.dumps(meta, ensure_ascii=False), self._serialize(vec))
                   for ident, doc, meta, vec in zip(ids, documents, metadatas, self.embedding(documents), strict=True)]
        if not records:
            return
        with self.engine.begin() as db:
            db.exec_driver_sql(f"INSERT INTO {self.table} VALUES (%s,%s,%s,%s) "
                               "ON DUPLICATE KEY UPDATE doc_id=VALUES(doc_id)", records)

    def delete(self, ids):
        if ids:
            with self.engine.begin() as db:
                db.exec_driver_sql(f"DELETE FROM {self.table} WHERE doc_id=%s", [(ident,) for ident in ids])

    def query(self, query_texts, n_results, where=None, where_document=None):
        output = {"ids": [], "documents": [], "metadatas": [], "distances": [], "embeddings": None}
        if n_results <= 0:
            raise ValueError("n_results must be positive")
        clauses, filters = [], []
        for key, value in (where or {}).items():
            if not isinstance(value, (str, int, float, bool)):
                raise ValueError("Skill metadata filters support scalar equality")
            clauses.append("JSON_EXTRACT(metadata, %s) = CAST(%s AS JSON)")
            filters.extend(["$."+json.dumps(key), json.dumps(value)])
        if where_document:
            if set(where_document) != {"$contains"}:
                raise ValueError("Skill document filters support $contains")
            clauses.append("LOCATE(%s,document)>0")
            filters.append(where_document["$contains"])
        predicate = " WHERE "+" AND ".join(clauses) if clauses else ""
        query = (f"SELECT doc_id, document, metadata, l2_distance(embedding,CAST(%s AS VECF32({self.dimension}))) AS dist "
                 f"FROM {self.table}{predicate} ORDER BY dist,doc_id LIMIT %s")
        with self.engine.connect() as db:
            for vector in self.embedding(query_texts):
                rows = db.exec_driver_sql(query, (self._serialize(vector), *filters, n_results)).all()
                output["ids"].append([r.doc_id for r in rows])
                output["documents"].append([r.document for r in rows])
                output["metadatas"].append([json.loads(r.metadata) for r in rows])
                output["distances"].append([float(r.dist)**2 for r in rows])
        return output

    def close(self):
        self.engine.dispose()
