"""What is asked of a password, and how it is stored."""

from __future__ import annotations

import hashlib
import threading
import time
from typing import Any

import pytest

from campaign_forge.exceptions import CapacityError
from campaign_forge.security.passwords import MIN_PASSWORD, PasswordHasher, password_problem

PASSWORD = "four words that nobody guesses"


def test_the_stored_form_has_the_parameters_of_owasp_and_no_password() -> None:
    hasher = PasswordHasher()
    stored = hasher.hash(PASSWORD)
    assert stored.startswith("scrypt$32768$8$3$") and "words" not in stored
    assert hasher.verify(PASSWORD, stored)
    assert not hasher.verify(f"{PASSWORD}.", stored)
    assert stored != hasher.hash(PASSWORD)  # a salt of its own


def test_a_hash_with_other_parameters_still_works() -> None:
    """A later version can raise them without locking anybody out."""
    stored = PasswordHasher(n=16, r=1, p=1).hash(PASSWORD)
    assert PasswordHasher(n=32, r=2, p=1).verify(PASSWORD, stored)


def test_the_same_letters_from_another_keyboard_are_the_same() -> None:
    hasher = PasswordHasher(n=16, r=1, p=1)
    one, other = "Caf\u00e9 am Rand der Stadt", "Cafe\u0301 am Rand der Stadt"
    assert one != other and hasher.verify(other, hasher.hash(one))


def test_half_of_an_emoji_is_a_wrong_password_and_no_error() -> None:
    hasher = PasswordHasher(n=16, r=1, p=1)
    assert not hasher.verify("\ud83d" * 20, hasher.hash(PASSWORD))


def test_nobody_costs_as_much_as_somebody_and_is_never_right(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The time of the answer would tell otherwise whether an address has an account."""
    calls: list[dict[str, Any]] = []
    real = hashlib.scrypt

    def counting(password: bytes, **options: Any) -> bytes:
        calls.append(options)
        return real(password, **options)

    hasher = PasswordHasher(n=16, r=1, p=1)
    stored = hasher.hash(PASSWORD)
    monkeypatch.setattr(hashlib, "scrypt", counting)
    assert hasher.verify("wrong password here", stored) is False
    assert hasher.verify("wrong password here", None) is False
    one, other = ({k: v for k, v in call.items() if k != "salt"} for call in calls)
    assert one == other and len(calls[0]["salt"]) == len(calls[1]["salt"])


def test_a_crowd_waits_or_is_refused_and_fills_no_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    running, most = 0, 0
    lock, go = threading.Lock(), threading.Event()

    def slow(password: bytes, **options: Any) -> bytes:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        go.wait(10)
        with lock:
            running -= 1
        return b"x" * 32

    hasher = PasswordHasher(at_once=2, waiting=3)
    monkeypatch.setattr(hashlib, "scrypt", slow)
    refused: list[Exception] = []

    def attempt() -> None:
        try:
            hasher.hash(PASSWORD)
        except CapacityError as exc:
            refused.append(exc)

    threads = [threading.Thread(target=attempt) for _ in range(9)]
    for thread in threads:
        thread.start()
    end = time.monotonic() + 10
    while len(refused) < 4 and time.monotonic() < end:
        time.sleep(0.01)
    go.set()
    for thread in threads:
        thread.join(10)
    assert most == 2 and len(refused) == 4
    hasher.hash(PASSWORD)  # the places are free again


@pytest.mark.parametrize(
    ("password", "why"),
    [
        ("short", "at least 15"),
        ("x" * MIN_PASSWORD, "repeats"),
        ("abab" * 10, "repeats"),
        ("ab cd " * 40, "at most"),
        ("Somebody@Example.com", "email"),
    ],
)
def test_a_password_that_is_easy_to_guess_is_refused(password: str, why: str) -> None:
    problem = password_problem(password, email="somebody@example.com")
    assert problem is not None and why in problem


@pytest.mark.parametrize(
    "password", [PASSWORD, "\u4f60\u597d " * 5 + "abcd", "p@ss" + "wOrd12-34567"]
)
def test_no_other_rule_stands_in_the_way(password: str) -> None:
    assert password_problem(password, email="somebody@example.com") is None
