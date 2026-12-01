import unittest
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from qrdo.domain import Action, Kind, State, Rejected, decide
from qrdo.sqlite_store import SQLiteStore, SQLiteUnit, MIGRATIONS
from qrdo.application import QRdoBR
from unittest.mock import patch


class ProtocolTests(unittest.TestCase):
    def test_parking_rotation_does_not_close_the_operation(self):
        effect = decide(Kind.PARKING, State.ACTIVE, Action.REPLACE)
        self.assertEqual((effect.next_state,effect.ticket), (State.ACTIVE,"replace"))

    def test_events_and_parking_do_not_share_transitions(self):
        with self.assertRaises(Rejected) as ctx:
            decide(Kind.EVENT, State.ISSUED, Action.CLOSE)
        self.assertEqual(ctx.exception.code,"invalid_transition")
        with self.assertRaises(Rejected) as ctx:
            decide(Kind.EVENT, State.CHECKED_IN, Action.CHECKIN)
        self.assertEqual(ctx.exception.code,"already_checked_in")

    def test_migration_preserves_legacy_rows_and_is_repeatable(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"legacy.db"
            with sqlite3.connect(path) as c:
                c.executescript((MIGRATIONS/"001_initial.sql").read_text())
                c.execute("INSERT INTO workspaces VALUES('demo','secret-hash',9)")
                c.execute("INSERT INTO contexts VALUES('local','demo','parking')")
                c.execute("INSERT INTO operations VALUES('registro','local','active','2026-11-30')")
            store=SQLiteStore(path)
            store.migrate()
            store.migrate()
            with store.unit() as unit:
                row=unit.operation("demo","parking","registro")
                self.assertEqual((row["state"],row["revision"]),("active",1))


    def test_receipt_write_failure_rolls_back_operation_credential_and_history(self):
        with TemporaryDirectory() as tmp:
            store=SQLiteStore(Path(tmp)/"demo.db")
            store.migrate()
            service=QRdoBR(store, b"x" * 32)
            _,_,key=service.start_demo("")
            with patch.object(SQLiteUnit,"record_receipt",side_effect=sqlite3.OperationalError("test rollback")):
                with self.assertRaises(sqlite3.OperationalError):
                    service.command("/api/registrar",{"kind":"event"},key,"test-command-rollback")
            self.assertEqual(service.dashboard(key)["history"],[])
            self.assertEqual(service.dashboard(key)["operations"],[])
            with store.unit() as u:
                self.assertEqual(u.one("SELECT count(*) AS n FROM credentials")["n"],0)
