"""PostgreSQL owns trip state; PostGIS indexes the public station snapshot."""
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .trip_store import Problem, TripQueries


def initialize(db):
    """Run inside an existing transaction, including when restoring a fresh schema."""
    schema = db.execute("SELECT current_schema()").fetchone()[0]
    if not schema or schema == "public":
        raise ValueError("Provide a private PostgreSQL schema before public in search_path.")
    db.execute("SELECT pg_advisory_xact_lock(hashtext(current_schema()::text))")
    # Keep original JSON text for replay and fingerprints. PostgreSQL enforces its key fields.
    db.execute("""
        CREATE TABLE IF NOT EXISTS trips (
            id text PRIMARY KEY, owner text NOT NULL, body text NOT NULL,
            revision integer GENERATED ALWAYS AS ((body::jsonb->>'revision')::integer) STORED
                NOT NULL CHECK (revision > 0),
            CHECK ((body::jsonb->>'id') IS NOT DISTINCT FROM id)
        );
        CREATE TABLE IF NOT EXISTS approvals (
            trip_id text REFERENCES trips(id), revision integer CHECK (revision > 0),
            thread text UNIQUE NOT NULL, fingerprint text NOT NULL,
            decision smallint CHECK (decision IN (0,1)), PRIMARY KEY (trip_id, revision)
        );
        CREATE TABLE IF NOT EXISTS trip_dialogue (
            trip_id text PRIMARY KEY REFERENCES trips(id),
            driving_mode smallint NOT NULL CHECK (driving_mode IN (0,1)),
            history text NOT NULL CHECK (jsonb_typeof(history::jsonb) = 'array')
        );
        CREATE TABLE IF NOT EXISTS stations (
            id text PRIMARY KEY, region text NOT NULL, name text NOT NULL,
            charger_kw double precision NOT NULL CHECK (charger_kw > 0),
            simulated boolean NOT NULL, location geography(Point,4326) NOT NULL
        );
        CREATE INDEX IF NOT EXISTS stations_location_gist ON stations USING gist(location)
    """)


class PgStore(TripQueries):
    path = None
    lock_clause = " FOR UPDATE"
    revision_column = "revision"

    def __init__(self, dsn):
        self.pool = ConnectionPool(dsn, min_size=1, max_size=8, timeout=5,
                                   kwargs={"connect_timeout": 4}, open=False)
        self.pool.open()
        try:
            with self.connect(write=True) as db:
                initialize(db)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.pool.close()

    @contextmanager
    def connect(self, *, write=False):
        try:
            with self.pool.connection() as db:
                if not write:
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                db.execute("SET LOCAL lock_timeout = '5s'")
                yield db
        except (psycopg.OperationalError, psycopg.InterfaceError) as error:
            raise Problem(503, "Kho hành trình tạm thời không khả dụng.") from error

    @staticmethod
    def execute(db, query, args):
        # Only the fixed queries in TripQueries use qmark parameter markers.
        return db.execute(query.replace("?", "%s"), args)

    def health(self):
        try:
            with self.connect() as db:
                db.execute("SELECT postgis_version(), revision FROM trips LIMIT 0")
                return True
        except (Problem, psycopg.Error):
            return False

    def sync_stations(self, routes):
        rows = [(n["id"], region, n["name"], n["charger_kw"], n.get("station_location") == "simulated",
                 n["lon"], n["lat"]) for region, route in routes.regions.items()
                for n in route["nodes"] if n["charger_kw"] > 0]
        with self.connect(write=True) as db:
            db.execute("LOCK TABLE stations IN SHARE ROW EXCLUSIVE MODE")
            db.execute("DELETE FROM stations")
            with db.cursor() as cur:
                cur.executemany("""
                    INSERT INTO stations (id,region,name,charger_kw,simulated,location)
                    VALUES (%s,%s,%s,%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography)
                """, rows)
        return len(rows)

    def nearby(self, lat, lon, radius_m):
        with self.connect() as db, db.cursor(row_factory=dict_row) as cur:
            return cur.execute("""
                WITH target AS (SELECT ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography AS point)
                SELECT id, region, name, charger_kw, simulated,
                       ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lon,
                       ST_Distance(location,point) AS distance_m
                FROM stations CROSS JOIN target
                WHERE ST_DWithin(location,point,%s)
                ORDER BY distance_m, id
            """, (lon, lat, radius_m)).fetchall()
