import os
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """ZenML SQL store initialization and default registrations, deployment tags, cold lookup and deletion."""
    os.environ["ZENML_CONFIG_PATH"]=str(out/("zenml-config-"+kind))
    os.environ["ZENML_ANALYTICS_OPT_IN"]="false"
    from zenml.zen_stores.sql_zen_store import SqlZenStore,SqlZenStoreConfiguration
    from zenml.models import TagRequest
    from zenml.enums import ColorVariants
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "mysql")
    def connect():return SqlZenStore(config=SqlZenStoreConfiguration(url=uri.render_as_string(hide_password=False)),skip_default_registrations=False)
    store=connect()
    tags=[]
    for i in range(2):
        request=TagRequest(name=f"training-{i}",color=list(ColorVariants)[0],exclusive=bool(i))
        tags.append(store.create_tag(request))
    store.engine.dispose()
    store=connect()
    values=[]
    for t in tags:
        got=store.get_tag(t.id)
        values.append([got.name,got.exclusive])
    assert values==[["training-0",False],["training-1",True]]
    store.delete_tag(tags[0].id)
    try:store.get_tag(tags[0].id)
    except KeyError:pass
    else:raise AssertionError("deleted tag remained")
    store.engine.dispose()
    return values
