"""X18 (part): the fake tokenizer follows PHASE-2-PLAN.md 5.2. It is not a real tokenizer."""

from __future__ import annotations

import pytest

from switchyard.server import tokenizer as tokenizer_module
from switchyard.server.tokenizer import TOKENIZER_ID, fake_token_count


def _one(content: str) -> int:
    return fake_token_count([{"role": "user", "content": content}])


@pytest.mark.parametrize(
    ("content", "tokens"),
    [("", 0), ("a", 1), ("ab", 1), ("abc", 1), ("abcd", 1), ("abcde", 2), ("abcdefgh", 2), ("abcdefghi", 3)],
)
def test_four_code_points_per_token_rounded_up(content: str, tokens: int) -> None:
    assert _one(content) == tokens


def test_messages_sum_and_roles_do_not_count() -> None:
    messages = [
        {"role": "system", "content": "abcde"},
        {"role": "a-very-long-role-name", "content": "abc"},
    ]
    assert fake_token_count(messages) == 2 + 1


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("line one\r\nline two", "line one\nline two"),
        ("line one\rline two", "line one\nline two"),
        ("café au lait", "café au lait"),  # NFD against NFC
        ("  padded text \t\n", "padded text"),
        ("Illustrative note text  ", "Illustrative note text"),  # WE-25's two trailing spaces
    ],
)
def test_normalized_twins_count_the_same(a: str, b: str) -> None:
    assert a != b
    assert _one(a) == _one(b)


def test_inner_whitespace_and_case_can_change_the_count() -> None:
    assert _one("abcd") != _one("ab   cd")
    assert _one("ABCD") == _one("abcd")  # case does not change length here...
    assert _one("ß" * 4) != _one("SS" * 4)  # ...but it is not folded: ß is one code point, SS two


def test_code_points_not_bytes() -> None:
    assert _one("éééé") == 1  # four code points, eight UTF-8 bytes
    assert _one("\U0001f600" * 5) == 2


def test_named_as_a_fake() -> None:
    assert TOKENIZER_ID == "fake-4-chars"
    assert "NOT a real tokenizer" in (tokenizer_module.__doc__ or "")
    assert "fake" in (fake_token_count.__doc__ or "").lower()


def test_non_string_content_is_a_type_error() -> None:
    with pytest.raises(TypeError):
        fake_token_count([{"role": "user", "content": 1}])
