"""Deterministic printable text of the requested UTF-8 size for business payload measurements."""
import base64
from functools import lru_cache
import hashlib
import os

@lru_cache(maxsize=1)
def material(size):
    prefix="离线样本 🪶 ".encode()
    keep=size-len(prefix)
    if keep<0:raise ValueError(size)
    seed=f"MatrixOne application fixture {size}".encode()
    body=base64.b64encode(hashlib.shake_256(seed).digest((keep+3)//4*3))[:keep]
    return (prefix+body).decode()

def for_record(original, index):
    count=os.environ.get("MO_APP_PAYLOAD_BYTES")
    return material(int(count)) if count and index>=0 else original
