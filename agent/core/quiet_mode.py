"""Quiet mode: batch non-urgent questions into one digest and rank urgency.

Real blockers (login, CAPTCHA, destructive confirmation, kill switch, budget hard
stop, system gates) are never batched and always interrupt immediately.
"""

from __future__ import annotations

import re
import threading
import time
from collections import Counter
from dataclasses import dataclass

from core.audit import redact
from core.notify import is_system_gate_message, is_yes_no_question

URGENCY_BLOCKER = "blocker"
URGENCY_DECISION = "decision"
URGENCY_FYI = "fyi"

URGENCY_ORDER: dict[str, int] = {
    URGENCY_BLOCKER: 0,
    URGENCY_DECISION: 1,
    URGENCY_FYI: 2,
}

_BLOCKER_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Auth / login
    re.compile(r"\b(log ?in|logged out|sign ?in|auth(?:entication)? required|session expired|2fa|mfa|otp|two[- ]factor|passkey)\b", re.IGNORECASE),
    # CAPTCHA / bot checks
    re.compile(r"\b(captcha|recaptcha|hcaptcha|turnstile|bot check|anti[- ]bot|verify you are human)\b", re.IGNORECASE),
    # Destructive confirmation
    re.compile(r"\b(destructive|irreversible|rm\s+-rf|drop\s+table|force[- ]push|format\s+disk|wipe|delete\s+all|permanently\s+delete)\b", re.IGNORECASE),
    # Kill / failsafe / abort
    re.compile(r"\b(kill ?switch|failsafe|emergency stop|aborted:)\b", re.IGNORECASE),
    # Budget hard stop
    re.compile(r"\b(budget\s+(?:hard\s+stop|exceeded|limit\s+reached)|hard\s+stop|token\s+limit\s+reached|call\s+limit\s+reached|spend\s+limit)\b", re.IGNORECASE),
    # Safety escalation / permission
    re.compile(r"\b(safety escalation|security warning|permission denied)\b", re.IGNORECASE),
)

_DECISION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(should i|would you like|which option|choose|pick|select|prefer|approve|confirm|proceed)\b", re.IGNORECASE),
)

_PER_ITEM_REPLY_RE = re.compile(r"(\d+)\s*[:=]\s*(yes|no)\b", re.IGNORECASE)


def classify_urgency(message: str | None) -> str:
    """Rank a notification or prompt as 'blocker', 'decision', or 'fyi'."""
    if not isinstance(message, str) or not message.strip():
        return URGENCY_FYI

    if is_system_gate_message(message):
        return URGENCY_BLOCKER

    for pattern in _BLOCKER_PATTERNS:
        if pattern.search(message):
            return URGENCY_BLOCKER

    if is_yes_no_question(message):
        return URGENCY_DECISION

    stripped = message.strip()
    if stripped.endswith("?"):
        return URGENCY_DECISION

    for pattern in _DECISION_PATTERNS:
        if pattern.search(stripped):
            return URGENCY_DECISION

    return URGENCY_FYI


def is_blocker(message: str | None) -> bool:
    """Return True only when a message must interrupt immediately."""
    return classify_urgency(message) == URGENCY_BLOCKER


@dataclass(frozen=True)
class QueuedItem:
    """A single notification or question held in the quiet digest queue."""

    item_id: int
    message: str
    urgency: str
    yes_no: bool
    created_at: float
    source: str = ""


def rank_items(items: list[QueuedItem]) -> list[QueuedItem]:
    """Return items ordered by urgency (blocker, decision, fyi), then FIFO."""
    return sorted(items, key=lambda item: (URGENCY_ORDER.get(item.urgency, 99), item.item_id))


def has_yes_no(items: list[QueuedItem]) -> bool:
    """Return True if any queued item can be answered with Yes or No."""
    return any(item.yes_no for item in items)


def urgency_counts(items: list[QueuedItem]) -> dict[str, int]:
    """Count items per urgency level."""
    counts = Counter(item.urgency for item in items)
    return {
        level: counts.get(level, 0)
        for level in (URGENCY_BLOCKER, URGENCY_DECISION, URGENCY_FYI)
        if counts.get(level, 0) > 0
    }


def format_digest(
    items: list[QueuedItem],
    *,
    for_ntfy: bool = False,
    limit: int = 200,
) -> str:
    """Format ranked items for terminal/audit output or compact ntfy push."""
    ranked = rank_items(items)
    if not ranked:
        return "Quiet digest (0 items)"

    if for_ntfy:
        parts = []
        for item in ranked:
            tag = item.urgency.upper()
            yn = " [YES/NO]" if item.yes_no else ""
            compact = " ".join(item.message.split())
            parts.append(f"[{item.item_id}:{tag}{yn}] {compact}")
        body = f"Digest ({len(ranked)}): " + " | ".join(parts)
        return redact(body, limit=limit)

    lines = [f"Quiet digest ({len(ranked)} items)"]
    for level in (URGENCY_BLOCKER, URGENCY_DECISION, URGENCY_FYI):
        group = [item for item in ranked if item.urgency == level]
        if not group:
            continue
        lines.append(f"{level.upper()} ({len(group)}):")
        for item in group:
            yn = " [YES/NO]" if item.yes_no else ""
            lines.append(f"  [{item.item_id}]{yn} {item.message}")
    return "\n".join(lines)


def parse_grouped_reply(items: list[QueuedItem], reply: str | None) -> dict[int, str]:
    """Parse a grouped Yes/No reply for digest items.

    Accepts either:
    - exact 'yes' or 'no' (applies to every yes/no item in items)
    - per-item mappings like '1:yes, 2:no' or '1=yes 2=no'
    """
    if not isinstance(reply, str):
        return {}
    text = reply.strip().lower()
    if not text:
        return {}

    yn_ids = {item.item_id for item in items if item.yes_no}
    if not yn_ids:
        return {}

    if text in {"yes", "no"}:
        return {item_id: text for item_id in sorted(yn_ids)}

    answers: dict[int, str] = {}
    for raw_id, raw_val in _PER_ITEM_REPLY_RE.findall(text):
        ident = int(raw_id)
        if ident in yn_ids:
            answers[ident] = raw_val.lower()
    return answers


class QuietQueue:
    """Thread-safe queue holding non-blocker notifications until digest flush."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: list[QueuedItem] = []
        self._next_id = 1

    def enqueue(
        self,
        message: str,
        *,
        urgency: str | None = None,
        source: str = "",
    ) -> QueuedItem:
        """Add a message to the queue and return the created QueuedItem."""
        resolved_urgency = urgency if urgency in URGENCY_ORDER else classify_urgency(message)
        with self._lock:
            item = QueuedItem(
                item_id=self._next_id,
                message=message,
                urgency=resolved_urgency,
                yes_no=is_yes_no_question(message),
                created_at=time.time(),
                source=source,
            )
            self._next_id += 1
            self._items.append(item)
            return item

    def pending(self) -> list[QueuedItem]:
        """Return queued items sorted by urgency without removing them."""
        with self._lock:
            return rank_items(list(self._items))

    def pending_count(self) -> int:
        """Return the number of queued items."""
        with self._lock:
            return len(self._items)

    def drain(self) -> list[QueuedItem]:
        """Remove and return all queued items sorted by urgency."""
        with self._lock:
            drained = rank_items(self._items)
            self._items = []
            return drained

    def clear(self) -> None:
        """Drop all queued items."""
        with self._lock:
            self._items = []
