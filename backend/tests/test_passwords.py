import pytest

from ragbot.passwords import hash_password, password_hash_needs_rehash, verify_password


def test_hash_password_uses_argon2id_and_a_random_salt() -> None:
    first_hash = hash_password("correct horse battery staple")
    second_hash = hash_password("correct horse battery staple")

    assert first_hash.startswith("$argon2id$")
    assert second_hash.startswith("$argon2id$")
    assert first_hash != second_hash
    assert verify_password("correct horse battery staple", first_hash)
    assert not password_hash_needs_rehash(first_hash)


def test_verify_password_rejects_wrong_password_and_malformed_hash() -> None:
    password_hash = hash_password("dashboard password")

    assert not verify_password("wrong password", password_hash)
    assert not verify_password("dashboard password", "not-an-argon2-hash")
    assert password_hash_needs_rehash("not-an-argon2-hash")


def test_hash_password_rejects_empty_password() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        hash_password("")
