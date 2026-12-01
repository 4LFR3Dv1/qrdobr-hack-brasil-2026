"""Composition root for the QRdoBR demo."""
from http.server import ThreadingHTTPServer
from pathlib import Path
import os
from secrets import token_bytes
from tempfile import NamedTemporaryFile

from qrdo.application import QRdoBR
from qrdo.http_adapter import Handler
from qrdo.sqlite_store import SQLiteStore

ROOT = Path(__file__).resolve().parent


def load_guest_secret(db):
    # Retain alongside the database, with restrictive permissions. Atomic publish
    # avoids readers seeing an incomplete key and lets multiple processes start.
    key_path = Path(os.environ.get("QRDOBR_GUEST_KEY_FILE", str(db) + ".guest-key"))
    if not key_path.exists():
        with NamedTemporaryFile(dir=key_path.parent) as temp:
            temp.write(token_bytes(32))
            temp.flush()
            os.fsync(temp.fileno())
            try:
                os.link(temp.name, key_path)
            except FileExistsError:
                pass
    secret = key_path.read_bytes()
    if len(secret) != 32:
        raise RuntimeError("Chave de visitas inválida.")
    return secret


def main():
    store = SQLiteStore(os.environ.get("QRDOBR_DB", str(ROOT / "var" / "demo.sqlite3")))
    store.migrate()
    Handler.service = QRdoBR(store, load_guest_secret(store.path), demo_tariff=int(os.environ.get("QRDOBR_DEMO_TARIFF_CENTS", "1200")))
    Handler.assets = ROOT / "static"
    Handler.origin = os.environ.get("QRDOBR_ORIGIN", "").rstrip("/")
    port = int(os.environ.get("PORT", "8080"))
    with ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), port), Handler) as server:
        print(f"QRdoBR ouvindo na porta {port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
