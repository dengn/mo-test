import uuid
import pymysql
import pytest
from component_graphiti import up
from graphiti_core.ingestion import MatrixOneIngestionStateStore

class TestNativeState(up.StoreConformance):
    @pytest.fixture
    def make_store(self,clock):
        name="graphiti_contract_"+uuid.uuid4().hex[:14]
        with pymysql.connect(host='127.0.0.1',port=16001,user='root',password='111',autocommit=True) as db,db.cursor() as c:
            c.execute(f'CREATE DATABASE `{name}`')
        return lambda: MatrixOneIngestionStateStore(f'matrixone+pymysql://root:111@127.0.0.1:16001/{name}',clock)
    test_two_instances = up.TestSQLiteStore.test_two_store_objects_on_one_file
