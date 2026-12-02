"""Reconcile every retained skill via ChromaStore.search, using its document filter for bulk retrieval."""
import hashlib
import json
import math
from pathlib import Path


def skill_embeddings(documents):
    return [[(value-128)/128 for value in hashlib.shake_256(doc.encode()).digest(384)] for doc in documents]


def reconcile(repo,ids,folder,group_limit=1024):
    expected=set(ids)
    assert len(expected)==len(ids)
    pending=[("",sorted(expected))]
    query_count=verified=0
    seed_checked=False
    while pending:
        prefix,group=pending.pop()
        # The generated descriptions contain this literal marker only at the start.
        if len(group)>group_limit:
            children={}
            exact=[]
            for ident in group:
                text=str(ident)
                if text==prefix:exact.append(ident)
                else:children.setdefault(text[:len(prefix)+1],[]).append(ident)
            pending.extend(sorted(children.items()))
            if not exact:continue
            group=exact
            query="skill "+prefix
            result=repo.search(query,1)
        else:
            query="verify ranked skills "+prefix
            result=repo.search(query,len(group)+1,document_filter={"$contains":"skill "+prefix})
        query_count+=1
        result_ids,documents,metas,distances=(result[key][0] for key in ("ids","documents","metadatas","distances"))
        assert {str(i) for i in group}==set(result_ids) and len(result_ids)==len(group),(prefix,len(group),len(result_ids))
        q=skill_embeddings([query])[0]
        prior=-1.0
        for ident,doc,meta,d2 in zip(result_ids,documents,metas,distances,strict=True):
            assert doc=="skill "+ident and meta=={"name":ident}
            actual=math.dist(q,skill_embeddings([doc])[0])**2
            assert math.isclose(actual,d2,rel_tol=2e-5,abs_tol=1e-7),(ident,actual,d2)
            assert d2+1e-7>=prior
            prior=d2
        verified+=len(group)
        seed_checked=seed_checked or -1 in group
        progress=folder/"cold-progress.json"
        tmp=progress.with_suffix(".part")
        tmp.write_text(json.dumps(dict(checked=verified-int(seed_checked),expected=len(ids)-int(-1 in expected),application_searches=query_count)))
        tmp.replace(progress)
    assert verified==len(ids)
    receipt=dict(acknowledged_skills=verified-int(seed_checked),seed_checked=seed_checked,application_searches=query_count,group_limit=group_limit,
                 dimensions=384,values_checked=["document","metadata","id","squared L2 distance","result order"])
    (folder/"skill-search-readback.json").write_text(json.dumps(receipt,indent=2))
    return receipt
