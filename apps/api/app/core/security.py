import hashlib
import secrets

from cryptography.fernet import Fernet


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_virtual_api_key(prefix: str = "pllm_live_") -> tuple[str, str, str]:
    """Generate a virtual API key. Returns (raw_key, key_prefix, key_hash)."""
    token = secrets.token_urlsafe(32)
    raw_key = f"{prefix}{token}"
    key_prefix = raw_key[: len(prefix) + 6]
    return raw_key, key_prefix, hash_api_key(raw_key)


def _get_fernet(master_key: str) -> Fernet:
    if not master_key:
        raise ValueError("MASTER_ENCRYPTION_KEY is not configured")
    return Fernet(master_key.encode("utf-8"))


def encrypt_secret(plaintext: str, master_key: str) -> str:
    return _get_fernet(master_key).encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, master_key: str) -> str:
    return _get_fernet(master_key).decrypt(ciphertext.encode("utf-8")).decode("utf-8")
