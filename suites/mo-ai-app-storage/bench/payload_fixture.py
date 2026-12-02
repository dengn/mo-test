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

# The sized value must be returned by a normal cold application read.
FIELDS={
    "llama":"assistant message content retrieved by thread", "graph":"user message carried through a completed graph checkpoint",
    "basic":"memory project description", "superagi":"system tool response body after its Tool lookup prefix",
    "metagpt":"skill metadata name returned by vector search", "everos":"reflection report source member identifier",
    "openclaw":"report completion stats.label", "deplao":"plugin log message", "clawith":"system setting value.models[0]",
    "tracely":"assistant chat message content", "futureagi":"cached AI metric prompt", "mem0":"history message content",
    "dspy":"program cache response text", "weave":"disk cache value", "crewai":"flow state message", "langflow":"chat message text",
    "chatui":"user settings customPrompts.summary", "vane":"chat title, user query and response block",
    "gruai":"event metadata.answer", "hayhooks":"durable execution input bytes", "anythingllm":"workspace memory content",
    "promptfoo":"trace span attribute sample", "enclave":"tenant configuration notes", "langbot":"binding state array element", "toolkit":"checkpointed human message",
    "orkas":"knowledge base chunk content", "hermesagent":"goal text", "maxkb":"long-term memory text", "xagent":"running record data.answer",
    "raggenie":"chat answer text", "quivr":"optimization trial sample attribute", "helicone":"alert name", "chatbox":"image history prompt",
    "agentsbuilder":"knowledge item content", "ogam":"document name", "archon":"provider session identifier",
    "librechat":"favorite item identifier", "langwatch":"prompt tag creator identifier", "langtrace":"prompt set name and prompt value checked through promptset statistics and prompt lookup",
    "labelstudio":"task data.text read through its annotation", "superduper":"prediction label", "xsafeclaw":"synchronized message content_text",
    "llmgraphbuilder":"human chat message content", "kag":"checkpoint dictionary value", "evidently":"monitoring project description",
    "aichat":"project instructions", "honcho":"retrieved vector metadata note", "serviette":"document chunk text",
    "dbgpt":"conversation summary", "mindshub":"undelivered message content", "streamer":"product name", "shoppinggpt":"catalog product name returned by product search",
}
