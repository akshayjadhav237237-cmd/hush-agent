"""Tests for Quiet mode batching, urgency ranking, and ntfy grouped Yes/No digests."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core.cli import parse_args
from core.notify import Notifier
from core.quiet_mode import (
    URGENCY_BLOCKER,
    URGENCY_DECISION,
    URGENCY_FYI,
    QuietQueue,
    classify_urgency,
    format_digest,
    is_blocker,
    parse_grouped_reply,
)

PRIVATE_TOPIC = "hush-0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize(
    "msg",
    [
        "Please log in to Claude to continue.",
        "2FA verification code required.",
        "CAPTCHA detected on page.",
        "Verify you are human before continuing.",
        "Destructive action: permanently delete build directory? (yes/no)",
        "Kill switch triggered while running.",
        "Budget hard stop reached for this run.",
        "Budget exceeded: token limit reached.",
        "Loop breaker alert: repeated click. How should I proceed?",
        "Model generation failed: timeout. Press Enter to retry.",
        "The agent seems stuck: no progress. How should I proceed?",
    ],
)
def test_classify_urgency_real_blockers(msg: str) -> None:
    assert classify_urgency(msg) == URGENCY_BLOCKER
    assert is_blocker(msg) is True


@pytest.mark.parametrize(
    "msg",
    [
        "Use SQLite for local storage? (yes/no)",
        "Keep the generated README [y/N]",
        "Which layout do you prefer?",
        "Should I add dark mode styles",
    ],
)
def test_classify_urgency_decisions(msg: str) -> None:
    assert classify_urgency(msg) == URGENCY_DECISION
    assert is_blocker(msg) is False


@pytest.mark.parametrize(
    "msg",
    [
        "Build finished.",
        "Saved summary to docs/notes.md",
        "",
    ],
)
def test_classify_urgency_fyi(msg: str) -> None:
    assert classify_urgency(msg) == URGENCY_FYI
    assert is_blocker(msg) is False


def test_queue_ranks_by_urgency_then_fifo() -> None:
    q = QuietQueue()
    fyi = q.enqueue("Step 1 completed.")
    dec = q.enqueue("Use tabs instead of spaces? (yes/no)")
    blk = q.enqueue("CAPTCHA detected on page.")
    dec2 = q.enqueue("Run linter now? (yes/no)")

    ordered = q.drain()
    assert [i.item_id for i in ordered] == [blk.item_id, dec.item_id, dec2.item_id, fyi.item_id]
    assert q.pending_count() == 0


def test_format_digest_terminal_groups_and_omits_empty() -> None:
    q = QuietQueue()
    q.enqueue("Step 1 completed.")
    q.enqueue("Use SQLite? (yes/no)")

    out = format_digest(q.pending(), for_ntfy=False)
    assert out.startswith("Quiet digest (2 items)")
    assert "DECISION (1):" in out
    assert "[YES/NO] Use SQLite? (yes/no)" in out
    assert "FYI (1):" in out
    assert "BLOCKER" not in out


def test_format_digest_ntfy_redacts_and_caps_length() -> None:
    q = QuietQueue()
    q.enqueue("Bearer sk-ant-api03-1234567890abcdef1234567890abcdef " + ("x" * 300))

    out = format_digest(q.pending(), for_ntfy=True, limit=200)
    assert len(out) <= 200
    assert "1234567890abcdef" not in out


def test_parse_grouped_reply_global_and_per_item() -> None:
    q = QuietQueue()
    q.enqueue("Build finished.")  # id 1, not yes/no
    q.enqueue("Use SQLite? (yes/no)")  # id 2
    q.enqueue("Enable cache? (yes/no)")  # id 3
    items = q.pending()

    assert parse_grouped_reply(items, "yes") == {2: "yes", 3: "yes"}
    assert parse_grouped_reply(items, "No") == {2: "no", 3: "no"}
    assert parse_grouped_reply(items, "2:yes, 3:no") == {2: "yes", 3: "no"}
    assert parse_grouped_reply(items, "1=yes 2=no") == {2: "no"}
    assert parse_grouped_reply(items, "maybe later") == {}


def test_notifier_quiet_batches_non_blockers_and_flushes_grouped_yes_no() -> None:
    post = MagicMock()
    audit = MagicMock()
    notifier = Notifier(topic=PRIVATE_TOPIC, post=post, get=MagicMock(), audit=audit, quiet=True)

    r1 = notifier.ask_human("Use SQLite? (yes/no)")
    r2 = notifier.ask_human("Enable cache? (yes/no)")
    assert notifier.push("Step 2 completed.") is True

    assert r1.startswith("DEFERRED:")
    assert r2.startswith("DEFERRED:")
    assert post.call_count == 0
    assert notifier.quiet_queue.pending_count() == 3

    digest = notifier.flush_digest()
    assert "Quiet digest (3 items)" in digest
    assert post.call_count == 1
    assert notifier.quiet_queue.pending_count() == 0

    headers = post.call_args.kwargs["headers"]
    assert headers["Title"] == "Quiet digest (3 items)"
    assert "body=yes" in headers["Actions"]
    assert "body=no" in headers["Actions"]
    audit_events = [call.args[0] for call in audit.log.call_args_list]
    assert "quiet_queued" in audit_events
    assert "quiet_digest" in audit_events


def test_notifier_quiet_never_batches_real_blockers() -> None:
    post = MagicMock()
    notifier = Notifier(
        topic=PRIVATE_TOPIC,
        post=post,
        input_fn=lambda: "done",
        quiet=True,
        prompt_timeout_seconds=5,
        chunk_seconds=0.01,
    )

    reply = notifier.ask_human("CAPTCHA detected on page. Please solve it.")
    assert reply == "Human replied: done"
    assert post.call_count == 1
    assert notifier.quiet_queue.pending_count() == 0


def test_notifier_quiet_public_topic_omits_grouped_actions() -> None:
    post = MagicMock()
    with pytest.warns(UserWarning):
        notifier = Notifier(topic="hush", post=post, quiet=True)

    notifier.ask_human("Use SQLite? (yes/no)")
    notifier.flush_digest()
    assert post.call_count == 1
    assert "Actions" not in post.call_args.kwargs["headers"]


def test_notifier_quiet_flush_accepts_phone_reply() -> None:
    reply_event = SimpleNamespace(
        text=json.dumps({"id": "r1", "event": "message", "time": 4_000_000_000, "message": "yes"})
    )
    notifier = Notifier(
        topic=PRIVATE_TOPIC,
        post=MagicMock(),
        get=MagicMock(return_value=reply_event),
        quiet=True,
        prompt_timeout_seconds=5,
        chunk_seconds=0.01,
    )
    assert notifier.reply_source is not None
    notifier.reply_source.min_interval = 0
    notifier.ask_human("Use SQLite? (yes/no)")
    reply = notifier.flush_digest(prompt_for_reply=True)
    assert reply == "Human replied: yes"
    assert notifier.reply_source._armed_at is None


def test_cli_quiet_flags_parse() -> None:
    args = parse_args(["--quiet", "--quiet-digest", "build a notes app"])
    assert args.quiet is True
    assert args.quiet_digest is True
    assert args.idea == ["build a notes app"]
