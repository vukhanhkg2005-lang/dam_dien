"""Store contract and opt-in integration tests against fresh, disposable schemas."""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from src.routes import Routes
from src.trip_store import Problem, TripStore
from src.trips import Trips


LOCAL = Path(__file__).resolve().parents[1] / ".local"
DSN = os.environ.get("TEST_DATABASE_URL")


class InjectedStoreTest(unittest.TestCase):
    def test_supplied_store_owns_state_and_rejects_stale_write(self):
        LOCAL.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=LOCAL) as folder:
            store = TripStore(Path(folder) / "local.sqlite3")
            service = Trips(None, Routes(), store=store)
            trip = service.create("a", {"soc": 58, "weather": "dry"})
            with self.assertRaises(Problem) as stale, store.connect(write=True) as db:
                store.save(db, "a", trip)
            self.assertEqual(stale.exception.status, 409)
            self.assertEqual(service.get("a", trip["id"]), trip)


@unittest.skipUnless(DSN, "set TEST_DATABASE_URL for PostgreSQL/PostGIS integration")
class PostgresStoreTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        self.admin = psycopg.connect(DSN, autocommit=True, connect_timeout=5)
        self.addCleanup(self.admin.close)
        self.schema = "test_" + uuid4().hex
        self.admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.addCleanup(self.drop_schema, self.schema)
        self.routes = Routes()
        self.service = self.open_service(self.schema)
        self.store = self.service.store

    def drop_schema(self, schema):
        from psycopg import sql
        self.admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

    @staticmethod
    def scoped_dsn(schema):
        from psycopg.conninfo import make_conninfo
        return make_conninfo(DSN, options=f"-csearch_path={schema},public")

    def open_service(self, schema):
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        from src.pg_store import PgStore

        dsn = self.scoped_dsn(schema)
        store = PgStore(dsn)
        self.addCleanup(store.close)
        pool = ConnectionPool(dsn, min_size=1, max_size=3, open=True, kwargs={
            "autocommit": True, "prepare_threshold": None, "row_factory": dict_row})
        self.addCleanup(pool.close)
        saver = PostgresSaver(pool)
        saver.setup()
        return Trips(None, self.routes, store=store, checkpointer=saver)

    def pending(self):
        trip = self.service.create("a", {"soc": 58, "weather": "dry"})
        return self.service.change("a", trip["id"], "event", {"revision": 1, "kind": "full"})

    def test_nearby_and_no_sqlite_fallback(self):
        self.assertTrue(self.store.health())
        count = self.store.sync_stations(self.routes)
        self.assertGreater(count, 0)
        self.assertEqual(count, self.store.sync_stations(self.routes))
        station = next(n for n in self.routes.legacy["nodes"] if n["id"] == "longkhanh")
        rows = self.store.nearby(station["lat"], station["lon"], 1)
        self.assertEqual([r["id"] for r in rows], ["longkhanh"])
        self.assertTrue(rows[0]["simulated"])
        self.assertEqual(rows[0]["distance_m"], 0)
        with self.assertRaises(ValueError):
            Trips(None, self.routes, store=self.store)
        self.store.close()
        self.assertFalse(self.store.health())
        with self.assertRaises(Problem) as offline:
            self.service.create("a", {"soc": 58, "weather": "dry"})
        self.assertEqual(offline.exception.status, 503)

    def test_owner_revision_and_concurrent_decisions(self):
        trip = self.pending()
        with self.assertRaises(Problem) as foreign:
            self.service.get("b", trip["id"])
        self.assertEqual(foreign.exception.status, 404)

        def decide(accept):
            try:
                return self.service.change("a", trip["id"], "decision", {"revision": 2, "accept": accept})
            except Problem as e:
                return e.status

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(decide, [True, False]))
        self.assertEqual(results.count(409), 1)
        current = self.service.get("a", trip["id"])
        self.assertIn(current, results)
        self.assertEqual(current["revision"], 3)
        with self.store.connect() as db:
            self.assertEqual(self.store.approval(db, trip["id"], 2)[2], current["state"] == "active")

    def test_write_lock_is_per_trip(self):
        from psycopg.errors import LockNotAvailable

        first, second = [self.service.create("a", {"soc": 58, "weather": "dry"}) for _ in range(2)]
        with self.store.connect(write=True) as tx:
            self.store.read(tx, "a", first["id"], lock=True)
            with self.store.connect(write=True) as other:
                self.store.read(other, "a", second["id"], lock=True)
                with self.assertRaises(LockNotAvailable), other.transaction():
                    other.execute("SELECT id FROM trips WHERE id=%s FOR UPDATE NOWAIT", (first["id"],))

    def test_isolated_restore_pending_claimed_and_history(self):
        from scripts.pg_vault import backup, restore

        LOCAL.mkdir(exist_ok=True)
        pending, claimed, resolved = self.pending(), self.pending(), self.pending()
        accepted = self.service.change("a", resolved["id"], "decision", {"revision": 2, "accept": True})
        self.service.ask("a", pending["id"], "VF 8 có dung lượng pin bao nhiêu?", True, None)
        with self.store.connect() as db:
            history = self.store.dialogue(db, pending["id"])
        self.assertTrue(history[1])
        with patch.object(self.service.agent, "resume", side_effect=OSError), self.assertRaises(OSError):
            self.service.change("a", claimed["id"], "decision", {"revision": 2, "accept": True})
        schema = "restore_" + uuid4().hex
        with tempfile.TemporaryDirectory(dir=LOCAL) as folder:
            root = Path(folder)
            tag = backup(root, self.scoped_dsn(self.schema))
            restore(root, tag, DSN, schema)
            self.addCleanup(self.drop_schema, schema)
            with self.assertRaises(ValueError):
                restore(root, tag, DSN, schema)
            source = root / tag / "trips.json"
            source.write_bytes(source.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                restore(root, tag, DSN, "bad_" + uuid4().hex)
        restored = self.open_service(schema)
        with restored.store.connect() as db:
            self.assertEqual(restored.store.dialogue(db, pending["id"]), history)
            self.assertEqual(restored.store.approval(db, resolved["id"], 2)[2], 1)
        self.assertEqual(restored.get("a", resolved["id"]), accepted)
        with self.assertRaises(Problem) as foreign:
            restored.get("b", pending["id"])
        self.assertEqual(foreign.exception.status, 404)
        recovered = restored.get("a", claimed["id"])
        self.assertEqual(recovered["revision"], 3)
        self.assertEqual(recovered["active"], claimed["proposal"])
        self.assertEqual(restored.get("a", claimed["id"]), recovered)
        result = restored.change("a", pending["id"], "decision", {"revision": 2, "accept": False})
        self.assertEqual(result["state"], "blocked")
        self.assertEqual(self.service.get("a", pending["id"]), pending)
