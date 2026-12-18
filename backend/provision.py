"""Generate a local SCRAM installer without embedding plaintext in SQL."""
import base64
import hashlib
import hmac
import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parents[1]
LOCAL = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "AgroHelper"


def verifier(password):
    enc = lambda b: base64.b64encode(b).decode("ascii")
    salt = secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 4096)
    key = lambda label: hmac.digest(salted, label, "sha256")
    stored = hashlib.sha256(key(b"Client Key")).digest()
    return f"SCRAM-SHA-256$4096:{enc(salt)}${enc(stored)}:{enc(key(b'Server Key'))}"


def install_sql(password):
    return (ROOT/"database/09_gui.sql").read_text(encoding="utf8").replace("__VERIFIER__",verifier(password))


if __name__ == "__main__":
    LOCAL.mkdir(exist_ok=True, mode=0o700)
    path = LOCAL/"gateway.key"
    if not path.exists():
        with path.open("x", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(36))
    with (LOCAL/"install.sql").open("x", encoding="utf8") as f:
        f.write(install_sql(path.read_text(encoding="ascii").strip()))
    print(LOCAL/"install.sql")

