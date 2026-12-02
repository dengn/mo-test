"""Run upstream business tests verbatim with a fresh native DB per example."""
import importlib.util
import uuid
from pathlib import Path
import pytest
from memos.configs.mem_user import UserManagerConfigFactory
from memos.mem_user.persistent_factory import PersistentUserManagerFactory
from testdb import create

src = Path(__file__).resolve().parents[1] / "sources/memos/tests/mem_user/test_mem_user.py"
spec = importlib.util.spec_from_file_location("upstream_memos_contracts", src)
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)

class NativeFixture:
    @pytest.fixture
    def user_manager(self):
        name = "memos_dec_contract_" + uuid.uuid4().hex[:12]
        create(name)
        config = UserManagerConfigFactory(backend="matrixone",config={"host":"127.0.0.1","port":16001,"password":"111","database":name})
        manager = PersistentUserManagerFactory.from_config(config)
        yield manager
        manager.close()

class TestUsers(NativeFixture,upstream.TestUserOperations): pass
class TestCubes(NativeFixture,upstream.TestCubeOperations): pass
class TestRoles(NativeFixture,upstream.TestUserRoles): pass
class TestIntegrity(NativeFixture,upstream.TestDatabaseIntegrity): pass
