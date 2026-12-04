import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError, InvalidHashError

from app.shared.exceptions import ValidationError

USERNAME_REGEX = re.compile(r"^[a-z0-9._-]{3,50}$")

# Bundled small common-password list (lowercased) per spec section 7.2
COMMON_PASSWORDS: frozenset[str] = frozenset({
    "123456789012",
    "1234567890123",
    "password1234",
    "password12345",
    "admin1234567",
    "qwertyuiop12",
    "letmein12345",
    "welcome12345",
    "changeme1234",
    "inventory123",
    "erpadmin1234",
    "iloveyou1234",
    "111111111111",
    "000000000000",
    "aaaaaaaaaaaa",
    "passwordpassword",
})

_hasher = PasswordHasher()
# Precomputed valid argon2id hash used for constant-time dummy verification on unknown users.
_DUMMY_HASH = _hasher.hash("dummy-timing-guard-password-never-matches")


def normalize_and_validate_username(username: str) -> str:
    normalized = (username or "").strip().lower()
    if not USERNAME_REGEX.match(normalized):
        raise ValidationError(
            "Username must be 3-50 characters using lowercase letters, digits, '.', '_', or '-'."
        )
    return normalized


def validate_password_policy(password: str, username: str) -> None:
    if len(password) < 12 or len(password) > 128:
        raise ValidationError("Password must be between 12 and 128 characters.")
    if password.lower() == username.lower():
        raise ValidationError("Password cannot be equal to the username.")
    if password.lower() in COMMON_PASSWORDS:
        raise ValidationError("Password is too common; choose a stronger passphrase.")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_verify(password: str) -> None:
    """Run argon2id verify against a dummy hash so unknown-user timing matches valid users."""
    verify_password(_DUMMY_HASH, password)


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def generate_temp_password() -> str:
    # 16-char readable random temporary password satisfying >= 12 char policy
    return secrets.token_urlsafe(12)
