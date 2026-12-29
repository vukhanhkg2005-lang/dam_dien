"""Trip and approval operations shared by SQLite and PostgreSQL."""
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class TripQueries:
    lock_clause = ""
    revision_column = "json_extract(body, '$.revision')"

    @staticmethod
    def execute(db, query, args):
        return db.execute(query, args)

    def insert(self, db, owner, trip):
        self.execute(db, "INSERT INTO trips (id,owner,body) VALUES (?,?,?)",
                     (trip["id"], owner, json.dumps(trip)))

    def read(self, db, owner, trip_id, *, lock=False):
        query = "SELECT body FROM trips WHERE id=? AND owner=?"
        row = self.execute(db, query + (self.lock_clause if lock else ""), (trip_id, owner)).fetchone()
        if row is None:
            raise Problem(404, "Không tìm thấy hành trình trong phiên này.")
        return json.loads(row[0])

    def save(self, db, owner, trip):
        changed = self.execute(db, f"UPDATE trips SET body=? WHERE id=? AND owner=? AND {self.revision_column}=?",
                               (json.dumps(trip), trip["id"], owner, trip["revision"] - 1))
        if changed.rowcount != 1:
            raise Problem(409, "Hành trình đã thay đổi. Hãy tải lại trước khi duyệt.")
        self.execute(db, "UPDATE trip_dialogue SET history='[]' WHERE trip_id=?", (trip["id"],))

    def stage(self, db, trip, thread, fingerprint):
        self.execute(db, "INSERT INTO approvals VALUES (?, ?, ?, ?, NULL)",
                     (trip["id"], trip["revision"], thread, fingerprint))

    def latest_thread(self, db, trip_id):
        row = self.execute(db, "SELECT thread FROM approvals WHERE trip_id=? ORDER BY revision DESC LIMIT 1",
                           (trip_id,)).fetchone()
        return row[0] if row else None

    def claim(self, db, trip_id, revision, accept):
        self.execute(db, "UPDATE approvals SET decision=? WHERE trip_id=? AND revision=?",
                     (int(accept), trip_id, revision))

    def approval(self, db, trip_id, revision):
        return self.execute(db, "SELECT thread, fingerprint, decision FROM approvals WHERE trip_id=? AND revision=?",
                            (trip_id, revision)).fetchone()

    def dialogue(self, db, trip_id):
        row = self.execute(db, "SELECT driving_mode, history FROM trip_dialogue WHERE trip_id=?", (trip_id,)).fetchone()
        return (bool(row[0]), json.loads(row[1])) if row else (False, [])

    def remember_turn(self, owner, trip, previous, driving_mode, turn):
        trip_id = trip["id"]
        with self.connect(write=True) as db:
            current = self.read(db, owner, trip_id, lock=True)
            _, history = self.dialogue(db, trip_id)
            if current["revision"] != trip["revision"] or history != previous:
                raise Problem(409, "Hành trình hoặc hội thoại vừa thay đổi. Hãy hỏi lại.")
            self.execute(db, """
                INSERT INTO trip_dialogue VALUES (?, ?, ?)
                ON CONFLICT(trip_id) DO UPDATE SET driving_mode=excluded.driving_mode, history=excluded.history
            """, (trip_id, int(driving_mode), json.dumps([*history[-5:], turn])))


class TripStore(TripQueries):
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
