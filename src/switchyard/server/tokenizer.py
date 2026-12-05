"""The fake token counter (PRD 3.6, D-051). Pure. It is NOT a real tokenizer.

``input_tokens`` is the sum, over the messages, of ``ceil(n / 4)``, where ``n`` is the number of Unicode code
points in the content after the cache's own normalization (``cache.normalize_content``). Roles are not
counted. Two requests the cache treats as the same text therefore count the same tokens, so a whitespace-only
difference is still a cache hit over HTTP (WE-25).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from switchyard.cache import normalize_content

TOKENIZER_ID = "fake-4-chars"


def fake_token_count(messages: Sequence[Mapping[str, object]]) -> int:
    """A fake count: four code points of normalized content per token, rounded up, per message."""
    total = 0
    for message in messages:
        content = message.get("content")
        if not isinstance(content, str):
            raise TypeError("message content must be a string")
        n = len(normalize_content(content))
        total += -(-n // 4)
    return total
