import hashlib
import hmac
import os
import secrets

from .db import ROOT

ABC = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _scrypt(pw: str, s: bytes) -> bytes:
    return hashlib.scrypt(pw.encode(), salt=s, n=2**14, r=8, p=1)


def hash_password(pw: str) -> str:
    s = secrets.token_bytes(16)
    return f"{s.hex()}${_scrypt(pw, s).hex()}"


def verify_password(pw: str, h: str) -> bool:
    s, d = h.split("$")
    return hmac.compare_digest(_scrypt(pw, bytes.fromhex(s)).hex(), d)


def generate_password(n: int = 10) -> str:
    return "".join(secrets.choice(ABC) for _ in range(n))


def get_secret_key() -> str:
    if key := os.getenv("SECRET_KEY"):
        return key
    p = ROOT / ".secret_key"
    if not p.exists():
        p.write_text(secrets.token_hex(32))
        p.chmod(0o600)
    return p.read_text().strip()
