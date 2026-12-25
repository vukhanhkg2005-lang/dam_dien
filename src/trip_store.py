"""Authoritative SQLite trip state and approval journal."""
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class TripStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS trips (id TEXT PRIMARY KEY, owner TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS approvals (
                    trip_id TEXT NOT NULL, revision INTEGER NOT NULL, thread TEXT NOT NULL,
                    fingerprint TEXT NOT NULL, decision INTEGER, PRIMARY KEY (trip_id, revision)
                );
                CREATE TABLE IF NOT EXISTS trip_dialogue (
                    trip_id TEXT PRIMARY KEY, driving_mode INTEGER NOT NULL, history TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def read(db, owner, trip_id):
        row = db.execute("SELECT body FROM trips WHERE id=? AND owner=?", (trip_id, owner)).fetchone()
        if row is None:
            raise Problem(404, "Không tìm thấy hành trình trong phiên này.")
        return json.loads(row[0])

    @staticmethod
    def save(db, owner, trip):
        db.execute("UPDATE trips SET body=? WHERE id=? AND owner=?", (json.dumps(trip), trip["id"], owner))
        db.execute("UPDATE trip_dialogue SET history='[]' WHERE trip_id=?", (trip["id"],))

    @staticmethod
    def approval(db, trip_id, revision):
        return db.execute("SELECT thread, fingerprint, decision FROM approvals WHERE trip_id=? AND revision=?",
                          (trip_id, revision)).fetchone()

    @staticmethod
    def dialogue(db, trip_id):
        row = db.execute("SELECT driving_mode, history FROM trip_dialogue WHERE trip_id=?", (trip_id,)).fetchone()
        return (bool(row[0]), json.loads(row[1])) if row else (False, [])

    def remember_turn(self, owner, trip, previous, driving_mode, turn):
        trip_id = trip["id"]
        with self.connect(write=True) as db:
            current = self.read(db, owner, trip_id)
            _, history = self.dialogue(db, trip_id)
            if current["revision"] != trip["revision"] or history != previous:
                raise Problem(409, "Hành trình hoặc hội thoại vừa thay đổi. Hãy hỏi lại.")
            db.execute("""
                INSERT INTO trip_dialogue VALUES (?, ?, ?)
                ON CONFLICT(trip_id) DO UPDATE SET driving_mode=excluded.driving_mode, history=excluded.history
            """, (trip_id, driving_mode, json.dumps([*history[-5:], turn])))
