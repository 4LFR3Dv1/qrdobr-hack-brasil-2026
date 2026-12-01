"""Owner of SQLite layout, constraints, SQL, and transaction boundaries."""
import json
from contextlib import contextmanager
from pathlib import Path
import sqlite3


MIGRATIONS = Path(__file__).resolve().parents[1] / "db" / "migrations"


class SQLiteStore:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def unit(self, *, write=False):
        conn = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield SQLiteUnit(conn)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def migrate(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            files = sorted(MIGRATIONS.glob("*.sql"))
            for index, path in enumerate(files, 1):
                conn.execute("BEGIN IMMEDIATE")
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version > len(files):
                    raise RuntimeError("Database schema is newer than this application.")
                if version == index - 1:
                    sql = path.read_text(encoding="utf-8")
                    # These migrations contain plain DDL, no strings or triggers with embedded semicolons.
                    for statement in sql.split(";"):
                        if statement.strip():
                            conn.execute(statement)
                    conn.execute(f"PRAGMA user_version={index}")
                conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()


class SQLiteUnit:
    def __init__(self, conn):
        self.conn = conn

    def one(self, sql, *args):
        return self.conn.execute(sql, args).fetchone()

    def ping(self):
        self.one("SELECT 1 FROM workspaces LIMIT 1")

    def workspace(self, digest, now):
        return self.one("SELECT id,expires FROM workspaces WHERE operator_hash=? AND expires>?", digest, now)

    def open_workspace(self, ws, digest, expires, now, contexts, limit):
        self.conn.execute("DELETE FROM workspaces WHERE expires<=?", (now,))
        if self.one("SELECT count(*) AS n FROM workspaces")["n"] >= limit:
            return False
        self.conn.execute("INSERT INTO workspaces VALUES(?,?,?)", (ws, digest, expires))
        self.conn.executemany("INSERT INTO contexts VALUES(?,?,?)", [(slug, ws, kind) for kind, slug in contexts.items()])
        return True

    def context(self, ws, kind):
        return self.one("SELECT slug FROM contexts WHERE ws=? AND kind=?", ws, kind)

    def parking_context(self, slug, now):
        return self.one("""SELECT x.slug,x.ws FROM contexts x JOIN workspaces w ON w.id=x.ws
                           WHERE x.slug=? AND x.kind='parking' AND w.expires>?""", slug, now)

    def operations_count(self, context):
        return self.one("SELECT count(*) AS n FROM operations WHERE context=?", context)["n"]

    def insert_operation(self, oid, context, state, at):
        self.conn.execute("INSERT INTO operations(id,context,state,created) VALUES(?,?,?,?)", (oid, context, state, at))

    def operation(self, ws, kind, oid):
        return self.one("""SELECT o.*,x.kind FROM operations o JOIN contexts x ON x.slug=o.context
                           WHERE o.id=? AND x.ws=? AND x.kind=?""", oid, ws, kind)

    def credential_operation(self, digest):
        return self.one("""SELECT o.*, x.kind, x.ws, w.expires AS session_expires, k.revoked, k.expires
                           FROM credentials k JOIN operations o ON o.id=k.operation
                           JOIN contexts x ON x.slug=o.context JOIN workspaces w ON w.id=x.ws
                           WHERE k.hash=?""", digest)

    def guest_visit(self, context, browser_hash):
        return self.one("""SELECT o.*, 'parking' AS kind, k.guest_revision, k.expires
                           FROM guest_visits g JOIN operations o ON o.id=g.operation
                           LEFT JOIN credentials k ON k.operation=o.id AND k.revoked=0
                           WHERE g.context=? AND g.browser_hash=?""", context, browser_hash)

    def bind_guest(self, context, browser_hash, oid):
        self.conn.execute("""INSERT INTO guest_visits VALUES(?,?,?)
                             ON CONFLICT(context,browser_hash) DO UPDATE SET operation=excluded.operation""",
                          (context, browser_hash, oid))

    def is_guest_visit(self, oid):
        return self.one("SELECT 1 FROM guest_visits WHERE operation=?", oid) is not None

    def put_credential(self, digest, oid, expires, replace=False, guest_revision=None):
        if replace:
            self.conn.execute("UPDATE credentials SET revoked=1 WHERE operation=? AND revoked=0", (oid,))
        self.conn.execute("INSERT INTO credentials(hash,operation,expires,guest_revision) VALUES(?,?,?,?)", (digest, oid, expires, guest_revision))

    def transition(self, oid, revision, new_state):
        result = self.conn.execute("""UPDATE operations SET state=?, revision=revision+1
                                      WHERE id=? AND revision=?""", (new_state, oid, revision))
        return result.rowcount == 1

    def append(self, oid, action, actor, at, revision):
        self.conn.execute("INSERT INTO history(operation,action,actor,at,revision) VALUES(?,?,?,?,?)", (oid, action, actor, at, revision))

    def receipt(self, ws, scope, nonce):
        return self.one("""SELECT fingerprint,response,status FROM command_receipts
                           WHERE workspace=? AND scope=? AND nonce=?""", ws, scope, nonce)

    def record_receipt(self, ws, scope, nonce, fingerprint, body, status):
        self.conn.execute("INSERT INTO command_receipts VALUES(?,?,?,?,?,?)",
                          (ws, scope, nonce, fingerprint, json.dumps(body, ensure_ascii=False), status))

    def vehicle(self, oid):
        found=self.one("SELECT plate,model,color,photo FROM vehicle_observations WHERE operation=?",oid)
        return dict(found) if found else None

    def record_vehicle(self, oid, plate, model, color, photo, timestamp):
        self.conn.execute("""INSERT INTO vehicle_observations VALUES(?,?,?,?,?,?)
                             ON CONFLICT(operation) DO UPDATE SET plate=excluded.plate,model=excluded.model,
                             color=excluded.color,photo=excluded.photo,updated=excluded.updated""",
                          (oid,plate,model,color,photo,timestamp))

    def finance(self, oid):
        row = self.one("SELECT cents,quoted_at,method,paid_at,receipt FROM parking_finance WHERE operation=?", oid)
        return dict(row) if row else None

    def create_quote(self, oid, cents, timestamp):
        self.conn.execute("INSERT INTO parking_finance(operation,cents,quoted_at) VALUES(?,?,?)",
                          (oid,cents,timestamp))

    def confirm_payment(self, oid, method, timestamp, receipt):
        return self.conn.execute("""UPDATE parking_finance SET method=?,paid_at=?,receipt=?
                                    WHERE operation=? AND paid_at IS NULL""",
                                 (method,timestamp,receipt,oid)).rowcount == 1

    def finance_summary(self, ws):
        totals = self.one("""SELECT COALESCE(SUM(CASE WHEN f.paid_at IS NULL THEN f.cents ELSE 0 END),0) pending,
                                    COALESCE(SUM(CASE WHEN f.paid_at IS NOT NULL THEN f.cents ELSE 0 END),0) received,
                                    COUNT(f.paid_at) payments
                             FROM parking_finance f JOIN operations o ON o.id=f.operation
                             JOIN contexts x ON x.slug=o.context WHERE x.ws=?""", ws)
        return dict(totals)

    def dashboard(self, ws):
        ctx = {r["kind"]: r["slug"] for r in self.conn.execute("SELECT * FROM contexts WHERE ws=?", (ws,))}
        ops = [dict(r) for r in self.conn.execute("""SELECT o.id,o.state,o.created,o.revision,x.kind,v.plate,v.model,v.color
                 FROM operations o LEFT JOIN vehicle_observations v ON v.operation=o.id
                 JOIN contexts x ON x.slug=o.context WHERE x.ws=? ORDER BY o.rowid DESC""", (ws,))]
        log = [dict(r) for r in self.conn.execute("""SELECT h.action,h.actor,h.at,h.revision,o.id AS operation,x.kind
                 FROM history h JOIN operations o ON o.id=h.operation JOIN contexts x ON x.slug=o.context
                 WHERE x.ws=? ORDER BY h.id DESC LIMIT 35""", (ws,))]
        return {"contexts": ctx, "operations": ops, "history": log, "finance":self.finance_summary(ws)}
