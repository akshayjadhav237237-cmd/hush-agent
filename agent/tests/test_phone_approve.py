"""Yes/No buttons on the phone notification and the poll that reads the tapped answer."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from core.notify import Notifier, NtfyReplySource, phone_approve_allowed

TOPIC = "hush-0123456789abcdef0123456789abcdef"


def _events(*items: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(text="\n".join(json.dumps(i) for i in items))


def test_buttons_only_on_a_private_topic() -> None:
    assert phone_approve_allowed(TOPIC, {})
    assert not phone_approve_allowed("hush", {})  # well-known default
    assert not phone_approve_allowed("short-topic", {})  # guessable
    assert not phone_approve_allowed(None, {})
    assert not phone_approve_allowed(TOPIC, {"HUSH_PHONE_APPROVE": "0"})


def test_push_adds_yes_no_buttons_only_for_yes_no_questions() -> None:
    post = MagicMock()
    notifier = Notifier(topic=TOPIC, post=post, get=MagicMock())
    assert notifier.reply_source is not None
    notifier.push("Delete the old build folder? (yes/no)")
    actions = post.call_args.kwargs["headers"]["Actions"]
    assert "body=yes" in actions and "body=no" in actions
    assert notifier.reply_source.url in actions and notifier.reply_source.reply_topic.startswith(TOPIC + "-reply-")
    notifier.push("Claude finished the plan")
    assert "Actions" not in post.call_args.kwargs["headers"]


def test_no_buttons_or_reply_topic_for_a_public_topic() -> None:
    post = MagicMock()
    with pytest.warns(UserWarning):
        notifier = Notifier(topic="hush", post=post)
    assert notifier.reply_source is None
    notifier.push("Go on? (yes/no)")
    assert "Actions" not in post.call_args.kwargs["headers"]


def test_each_run_gets_its_own_reply_topic() -> None:
    a = Notifier(topic=TOPIC, post=MagicMock())
    b = Notifier(topic=TOPIC, post=MagicMock())
    assert a.reply_source and b.reply_source and a.reply_source.reply_topic != b.reply_source.reply_topic


def test_source_reads_a_tapped_answer_after_the_question_opened() -> None:
    now = [1000.0]
    get = MagicMock(
        return_value=_events(
            {"id": "old", "event": "message", "time": 990, "message": "yes"},
            {"id": "a", "event": "message", "time": 1001, "message": "No "},
        )
    )
    source = NtfyReplySource("t-reply", get=get, clock=lambda: now[0], auth_token="tk")
    assert source() is None and get.call_count == 0  # not armed: no network
    source.arm()
    now[0] = 1002.0
    assert source() == "no"
    assert get.call_args.kwargs["params"]["since"] == "1000"
    assert get.call_args.kwargs["headers"] == {"Authorization": "Bearer tk"}


def test_source_accepts_only_exact_yes_or_no() -> None:
    now = [1000.0]
    junk = _events(
        {"id": "1", "event": "message", "time": 1001, "message": "yes please delete everything"},
        {"id": "2", "event": "open", "time": 1001},
        {"id": "3", "event": "message", "time": 1001, "message": "maybe"},
    )
    source = NtfyReplySource("t-reply", get=MagicMock(return_value=junk), clock=lambda: now[0])
    source.arm()
    now[0] = 1005.0
    assert source() is None


def test_source_throttles_and_survives_network_errors() -> None:
    now = [1000.0]
    get = MagicMock(side_effect=OSError("offline"))
    source = NtfyReplySource("t-reply", get=get, clock=lambda: now[0], min_interval=2.0)
    source.arm()
    assert source() is None
    now[0] = 1000.5
    assert source() is None
    assert get.call_count == 1
    now[0] = 1003.0
    source()
    assert get.call_count == 2


def test_a_message_is_not_answered_twice() -> None:
    now = [1000.0]
    reply = _events({"id": "a", "event": "message", "time": 1001, "message": "yes"})
    source = NtfyReplySource("t-reply", get=MagicMock(return_value=reply), clock=lambda: now[0], min_interval=0)
    source.arm()
    now[0] = 1002.0
    assert source() == "yes"
    assert source() is None


def test_ask_human_takes_the_phone_answer() -> None:
    get = MagicMock(return_value=_events({"id": "a", "event": "message", "time": 4_000_000_000, "message": "yes"}))
    notifier = Notifier(topic=TOPIC, post=MagicMock(), get=get, prompt_timeout_seconds=5, chunk_seconds=0.01)
    assert notifier.reply_source is not None
    notifier.reply_source.min_interval = 0
    notifier._reader_thread = None
    reply = notifier.ask_human("Install the update? (yes/no)")
    assert reply == "Human replied: yes"
    assert notifier.reply_source._armed_at is None  # closed again once answered
