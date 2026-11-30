from types import SimpleNamespace

import pytest

from app.services import live_monitor


@pytest.mark.parametrize("model,expected_price", [("gemini-3.5-flash-lite", 115300), ("other", None)])
def test_meter_counts_cached_input_and_thinking_without_recording_prompt(monkeypatch, model, expected_price):
    events = []
    monkeypatch.setattr(live_monitor, "emit", lambda *args, **kw: events.append((args, kw)))
    usage = SimpleNamespace(prompt_token_count=60, cached_content_token_count=10, total_token_count=100)
    response = SimpleNamespace(usage_metadata=usage)
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: response))
    assert live_monitor.generate(client, "Extract skills", model=model, contents="private document") is response
    assert events[0][1] == {"requests": 1}
    counters = events[1][1]
    assert counters["output_tokens"] == 40 and counters["input_tokens"] == 60
    assert counters.get("nano_usd") == expected_price
    assert "private document" not in str(events)
