"""Read the retained corpus through the public vector API and compare every business row."""
import math


async def check_retained(accessor, ids, vector, text):
    expected = set(ids) | {-1}
    assert len(expected) == len(ids) + 1
    query = vector(-1)
    query_norm = math.sqrt(sum(x*x for x in query))
    rows = await accessor.retrieve_ex(query, len(expected) + 1, with_embeddings=True)
    seen = set()
    previous = math.inf
    for row in rows:
        path = row["metadata"]["path"]
        key = int(path.removeprefix("文档"))
        assert key in expected and key not in seen
        assert row["text"] == text(key) and row["metadata"] == {"path":f"文档{key}", "seen_at":42}
        actual = row["embedding"]
        assert actual == vector(key)
        score = sum(x*y for x,y in zip(query,actual,strict=True)) / (query_norm*math.sqrt(sum(x*x for x in actual)))
        assert abs(score-row["score"])<1e-5 and row["score"] <= previous+1e-5
        previous = row["score"]
        seen.add(key)
    assert seen == expected and abs(rows[0]["score"]-1.0) < 1e-5
    assert rows[0]["metadata"]["path"] == "文档-1"
    return dict(acknowledged=len(ids),seed_checked=True,unique_documents=len(seen),dimensions=len(query),
                public_api="retrieve_ex(with_embeddings=True)",validated=["text","document identity","metadata","complete embedding","cosine score","result ordering"])
