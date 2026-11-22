"""Synthetische Schutztests; kein Modellbenchmark."""

from types import SimpleNamespace

import pytest

from ldi.adapters.mlx_server import checked_chunks
from ldi.adapters.paddle_mlx import PaddleMLXAdapter
from ldi.jobs import NeedsReview


def chunk(text, count=1):
    return SimpleNamespace(text=text, generation_tokens=count)


def test_mlx_preserves_text():
    assert checked_chunks([chunk("10,00"), chunk(" EUR", 2)], 10) == "10,00 EUR"


def test_mlx_rejects_token_limit_and_repetition():
    with pytest.raises(ValueError, match="output_truncated"):
        checked_chunks([chunk("Text", 10)], 10)
    with pytest.raises(ValueError, match="repetition_loop"):
        checked_chunks([chunk("Deutsche Rechnung Beispiel " * 12)], 100)


def test_mlx_timeout():
    with pytest.raises(ValueError, match="block_timeout"):
        checked_chunks([chunk("Text")], 10, seconds=-1)


def test_cancel_is_explicit(env):
    adapter = PaddleMLXAdapter(env[0])
    adapter.cancel_event.set()
    with pytest.raises(NeedsReview, match="cancelled"):
        adapter.check_cancel()


def test_regular_eos_at_limit_is_not_truncated():
    end = SimpleNamespace(text="", generation_tokens=10, token=2)
    assert checked_chunks([chunk("10,00 EUR", 9), end], 10, eos_token_ids=(2,)) == "10,00 EUR"
    with pytest.raises(ValueError, match="output_truncated"):
        checked_chunks([end], 10, eos_token_ids=(3,))


def test_invisible_token_loop_is_caught_before_token_limit():
    chunks = [
        SimpleNamespace(text="", generation_tokens=n + 1, token=(10613, 23, 23)[n % 3])
        for n in range(100)
    ]
    with pytest.raises(ValueError, match="repetition_loop"):
        checked_chunks(chunks, 8192)


def test_buffered_nonrepeating_tokens_are_allowed():
    chunks = [SimpleNamespace(text="", generation_tokens=n + 1, token=n) for n in range(100)]
    chunks.append(SimpleNamespace(text="Text", generation_tokens=101, token=2))
    assert checked_chunks(chunks, 8192) == "Text"
