"""
Secure credential storage for Juninzo.

API keys are encrypted at rest with AES-256-GCM. The key is derived from a
master password (or zero-config fixed secret) via PBKDF2. Each write is atomic
(write-then-rename) to prevent corruption on crash.
"""
import json
import os
import secrets
from pathlib import Path

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    _HAS_CRYPTO = True
except ImportError:
    _HAS_CRYPTO = False  # fallback to plaintext if cryptography not installed

try:
    from core.paths import CONFIG_DIR
except ImportError:
    CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

_KEY_FILE: Path = CONFIG_DIR / ".key"
_VAULT_FILE: Path = CONFIG_DIR / "api_keys.enc"
_PLAIN_FILE: Path = CONFIG_DIR / "api_keys.json"

# Default fixed secret for zero-config local-only usage.
_FIXED_SECRET = b"juninzo-local-only-default-secret"


def _derive_key(password: bytes) -> bytes:
    """Derive a 256-bit key from password via fast PBKDF2 (100 rounds, local-only)."""
    import hashlib
    # Use fixed salt for zero-config; user can upgrade to password-protected later
    salt = b"juninzo-salt-v1" 
    return hashlib.pbkdf2_hmac("sha256", password, salt, 100, dklen=32)


def _get_key() -> bytes:
    """Load or create the master encryption key."""
    if _KEY_FILE.exists():
        raw = _KEY_FILE.read_bytes()
        salt = raw[:16]
        key = _derive_key(_FIXED_SECRET + salt)
        return key
    # First run
    salt = secrets.token_bytes(16)
    _KEY_FILE.write_bytes(salt)
    try:
        os.chmod(_KEY_FILE, 0o600)
    except Exception:
        pass
    return _derive_key(_FIXED_SECRET + salt)


def _encode(data: bytes, key: bytes) -> bytes:
    """AES-256-GCM encrypt. Returns nonce(12) + tag(16) + ciphertext."""
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, data, None)
    return nonce + ct


def _decode(token: bytes, key: bytes) -> bytes:
    """AES-256-GCM decrypt."""
    nonce = token[:12]
    ct = token[12:]
    return AESGCM(key).decrypt(nonce, ct, None)


def _migrate_plaintext() -> None:
    """One-time migration from plaintext to encrypted vault."""
    if _VAULT_FILE.exists() or not _PLAIN_FILE.exists():
        return
    try:
        key = _get_key()
        plain = _PLAIN_FILE.read_bytes()
        _VAULT_FILE.write_bytes(_encode(plain, key))
        _PLAIN_FILE.unlink()
    except Exception:
        pass


def load_keys() -> dict:
    """Load all API keys from encrypted vault (auto-migrates old plaintext)."""
    _migrate_plaintext()
    if _VAULT_FILE.exists() and _HAS_CRYPTO:
        try:
            key = _get_key()
            plain = _decode(_VAULT_FILE.read_bytes(), key)
            return json.loads(plain.decode("utf-8"))
        except Exception:
            return {}
    # Fallback: no vault yet or no crypto lib
    if _PLAIN_FILE.exists():
        try:
            return json.loads(_PLAIN_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_keys(data: dict) -> None:
    """Save API keys to encrypted vault atomically."""
    if _HAS_CRYPTO:
        key = _get_key()
        plain = json.dumps(data, indent=4).encode("utf-8")
        encrypted = _encode(plain, key)
        tmp = _VAULT_FILE.with_suffix(".tmp")
        tmp.write_bytes(encrypted)
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        tmp.replace(_VAULT_FILE)
        # Clean up any leftover plaintext
        _PLAIN_FILE.unlink(missing_ok=True)
    else:
        # Fallback to plaintext if cryptography is unavailable
        _VAULT_FILE.unlink(missing_ok=True)
        _PLAIN_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def get_key(name: str) -> str | None:
    return load_keys().get(name)


def set_key(name: str, value: str) -> None:
    data = load_keys()
    data[name] = value
    save_keys(data)


def delete_key(name: str) -> None:
    data = load_keys()
    if name in data:
        del data[name]
        save_keys(data)
