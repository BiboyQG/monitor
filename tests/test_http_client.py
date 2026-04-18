from monitor.http_client import OpenAICompatClient


def _plan_parser(raw: str) -> dict[str, bool]:
    if '"actions": []' in raw:
        return {"ok": True}
    raise ValueError("bad")


def test_complete_json_retries_with_feedback(monkeypatch) -> None:
    client = OpenAICompatClient(
        api_base="http://127.0.0.1:8080/v1",
        model="dummy",
        api_key="dummy",
    )
    replies = iter(
        [
            '{"goal_met": false, "status": "bad", "actions": [1,2,3,4,5,6]}',
            '{"goal_met": false, "status": "ok", "actions": []}',
        ]
    )
    seen_messages: list[list[dict]] = []
    seen_raw_attempts: list[str] = []

    def fake_chat(messages, *, temperature, max_tokens):  # noqa: ANN001
        del temperature, max_tokens
        seen_messages.append(messages)
        return next(replies)

    monkeypatch.setattr(client, "chat", fake_chat)

    result = client.complete_json(
        [{"role": "user", "content": [{"type": "text", "text": "return json"}]}],
        temperature=0.0,
        max_tokens=120,
        parser=_plan_parser,
        on_attempt=seen_raw_attempts.append,
    )

    assert result == {"ok": True}
    assert len(seen_messages) == 2
    assert seen_raw_attempts == [
        '{"goal_met": false, "status": "bad", "actions": [1,2,3,4,5,6]}',
        '{"goal_met": false, "status": "ok", "actions": []}',
    ]
    assert seen_messages[1][-1]["role"] == "user"
    assert "Validation error" in seen_messages[1][-1]["content"][0]["text"]
