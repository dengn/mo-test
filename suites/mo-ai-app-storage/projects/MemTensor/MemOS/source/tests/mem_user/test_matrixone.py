import os

import pytest

from memos.configs.mem_user import UserManagerConfigFactory
from memos.mem_user.factory import UserManagerFactory
from memos.mem_user.persistent_factory import PersistentUserManagerFactory
from memos.mem_user.user_manager import UserRole


def test_matrixone_backend_registration():
    config = UserManagerConfigFactory(backend="matrixone", config={})
    assert config.config.port == 6001
    assert "matrixone" in UserManagerFactory.backend_to_class
    assert "matrixone" in PersistentUserManagerFactory.backend_to_class


def test_matrixone_persisted_root():
    database = os.getenv("MEMOS_TEST_MATRIXONE_DATABASE")
    if not database:
        pytest.skip("Needs a dedicated MatrixOne test database")
    config = UserManagerConfigFactory(
        backend="matrixone",
        config={
            "host": "127.0.0.1",
            "port": int(os.getenv("MEMOS_TEST_MATRIXONE_PORT", "6001")),
            "password": os.environ["MEMOS_TEST_PASSWORD"],
            "database": database,
        },
    )
    manager = PersistentUserManagerFactory.from_config(config)
    try:
        assert manager.get_user("root").role is UserRole.ROOT
    finally:
        manager.close()


def test_mos_config_defaults_round_trip():
    from pathlib import Path

    from memos import MOSConfig

    sample = Path(__file__).resolve().parents[2] / "examples/data/config/simple_memos_config.json"
    config = MOSConfig.model_validate_json(sample.read_text())
    assert MOSConfig.model_validate_json(config.model_dump_json()) == config
