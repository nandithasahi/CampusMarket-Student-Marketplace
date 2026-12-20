import jwt
import pytest

from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)


def test_argon2_password_hash_and_verify() -> None:
    raw = "S3cureCampusPass!"
    hashed = hash_password(raw)
    assert hashed != raw
    assert hashed.startswith("$argon2")
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False


def test_jwt_access_token_roundtrip_and_tamper_rejection() -> None:
    token = create_access_token(subject="user-123", role="student")
    payload = decode_access_token(token)
    assert payload["sub"] == "user-123"
    assert payload["role"] == "student"
    assert payload["type"] == "access"

    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token + "tampered")


def test_opaque_token_and_sha256_digest() -> None:
    t1 = generate_opaque_token()
    t2 = generate_opaque_token()
    assert t1 != t2
    assert len(hash_token(t1)) == 64
    assert hash_token(t1) == hash_token(t1)
