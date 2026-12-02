import os
import sys
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="disk"

async def exercise(url,out,kind):
    """HolmesGPT's persistent OAuth store updates, preloads and removes synthetic offline records, comparing disk semantics after reopen and verifying native user and account isolation."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/holmesgpt"))
    os.environ["HOLMES_CONFIGPATH_DIR"]=str(out/"holmes-disk")
    import types
    parent="holmes.plugins.toolsets"
    if parent not in sys.modules:
        pkg=types.ModuleType(parent)
        pkg.__path__=[str(root/"sources/holmesgpt/holmes/plugins/toolsets")]
        sys.modules[parent]=pkg
    from holmes.plugins.toolsets.mcp import oauth_token_store as stores
    from holmes.common.env_vars import DEFAULT_CLI_USER
    stores.config_path_dir=os.environ["HOLMES_CONFIGPATH_DIR"]
    stores.get_signing_key=lambda:"local-fixture-only-not-a-credential"
    def new(account="test-account"):
        if kind=="disk":return stores.DiskTokenStore()
        return stores.DalTokenStore.from_matrixone(make_url(url).set(drivername="matrixone").render_as_string(hide_password=False),account)
    store=new()
    for provider,value in (("calendar","synthetic-first"),("notes","synthetic-note"),("calendar","synthetic-replaced")):
        assert store.store_token(provider,{"access_token":value},DEFAULT_CLI_USER,resource="offline-fixture")
    assert store.delete_token("notes",DEFAULT_CLI_USER)
    store=new()
    expected={"access_token":"synthetic-replaced","resource":"offline-fixture"}
    assert store.get_token("calendar",DEFAULT_CLI_USER)==expected
    assert store.get_token("notes",DEFAULT_CLI_USER) is None
    entries=store.get_all_for_preload()
    assert len(entries)==1 and entries[0]["token_data"]==expected
    if kind=="matrixone":
        assert new("different-account").get_token("calendar",DEFAULT_CLI_USER) is None
        assert store.get_token("calendar","different-user") is None
        assert store.get_token("previous-name",DEFAULT_CLI_USER,provider_aliases=["calendar"])==expected
        raw=store._dal.get_all_oauth_tokens_for_cluster(store._get_signing_key_hash())
        assert len(raw)==1 and "synthetic" not in raw[0]["encrypted_token"]
    return {"provider":entries[0]["provider_name"],"value":expected,"deleted":"notes"}
