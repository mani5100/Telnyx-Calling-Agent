"""
observability.py — structured JSON logging, human review flags, and daily metrics
for the YES/NO classifier pipeline.
"""

import json
import logging
import threading
from collections import defaultdict
from datetime import date
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Daily metrics (in-memory, reset at startup)
# ---------------------------------------------------------------------------
# Counts are keyed by date string (ISO format) then by metric name.
_metrics_lock = threading.Lock()
_daily_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))


def _today() -> str:
    return date.today().isoformat()


def record_metric(name: str, value: int = 1) -> None:
    """Increment a daily counter by value."""
    with _metrics_lock:
        _daily_counts[_today()][name] += value


def get_daily_metrics(day: str | None = None) -> dict[str, int]:
    """Return metrics for a given day (default: today)."""
    key = day or _today()
    with _metrics_lock:
        return dict(_daily_counts.get(key, {}))


# ---------------------------------------------------------------------------
# SLA and KPI tracking
# ---------------------------------------------------------------------------

def record_ttfa(call_id: str, start_time: float, end_time: float) -> None:
    """Log the Time To First Audio (TTFA). SLA < 1.5s."""
    delta_ms = (end_time - start_time) * 1000
    logger.info(f"TTFA call_id={call_id} duration_ms={delta_ms:.2f}")


def record_tat(recording_id: str, start_time: float, end_time: float) -> None:
    """Log the Transcription Turnaround Time (TAT)."""
    delta_ms = (end_time - start_time) * 1000
    logger.info(f"TAT recording_id={recording_id} duration_ms={delta_ms:.2f}")


def record_sheets_attempt() -> None:
    record_metric("sheets_write_attempt")


def record_sheets_failure() -> None:
    record_metric("sheets_write_failure")


# ---------------------------------------------------------------------------
# Human review flag logic
# ---------------------------------------------------------------------------
# Spec §Phase 3 — 4 conditions that emit human_review flag:
#
# 1. result == UNCLEAR (any call)
# 2. matched_rule == "contradiction"
# 3. confidence == LOW AND action == Transfer
# 4. matched_rule == "deflection"
#
# Operational flag (not human_review):
# 5. len(original_transcript.split()) > 80 → "long_transcript"

def compute_flags(
    result: str,
    confidence: str,
    matched_rule: str,
    action: str,
    original_transcript: str,
) -> list[str]:
    """
    Return a list of flag strings for this classification.

    Parameters
    ----------
    result:              "YES" | "NO" | "UNCLEAR"
    confidence:          "HIGH" | "LOW"
    matched_rule:        the matched_rule string from Classification
    action:              "TRANSFER" | "DISCARD" | "REVIEW_QUEUE" | "SKIPPED"
    original_transcript: the raw transcript text (before normalization)
    """
    flags: list[str] = []

    # Condition 1: UNCLEAR → human_review
    if result == "UNCLEAR":
        flags.append("human_review")

    # Condition 2: contradiction → human_review
    if matched_rule == "contradiction" and "human_review" not in flags:
        flags.append("human_review")

    # Condition 3: LOW confidence AND action is Transfer → human_review
    if confidence == "LOW" and action == "TRANSFER" and "human_review" not in flags:
        flags.append("human_review")

    # Condition 4: deflection → human_review
    if "deflection" in matched_rule and "human_review" not in flags:
        flags.append("human_review")

    # Operational flag: long transcript (> 80 whitespace-split words)
    if len(original_transcript.split()) > 80:
        flags.append("long_transcript")

    return flags


# ---------------------------------------------------------------------------
# Structured JSON classification log
# ---------------------------------------------------------------------------

def log_classification(
    call_id: str,
    question: str,
    original_transcript: str,
    normalized_transcript: str,
    result: str,
    confidence: str,
    matched_rule: str,
    action: str,
    processing_ms: float,
) -> None:
    """
    Emit a structured JSON log entry for a single classification.

    Fields match spec §Phase 3:
        timestamp, call_id, question, original_transcript,
        normalized_transcript, result, confidence, matched_rule,
        flags, action, processing_ms
    """
    flags = compute_flags(
        result=result,
        confidence=confidence,
        matched_rule=matched_rule,
        action=action,
        original_transcript=original_transcript,
    )

    entry: dict[str, Any] = {
        "timestamp": _today(),   # ISO date — replace with datetime if needed
        "call_id": call_id,
        "question": question,
        "original_transcript": original_transcript,
        "normalized_transcript": normalized_transcript,
        "result": result,
        "confidence": confidence,
        "matched_rule": matched_rule,
        "flags": flags,
        "action": action,
        "processing_ms": round(processing_ms, 3),
    }

    logger.info("CLASSIFICATION_JSON %s", json.dumps(entry))

    # Update daily metrics
    record_metric("total_calls")
    record_metric(f"result_{result.lower()}")
    if "human_review" in flags:
        record_metric("human_review_flagged")
    if matched_rule == "contradiction":
        record_metric("contradiction")
    if "deflection" in matched_rule:
        record_metric("deflection")


# ---------------------------------------------------------------------------
# Daily metric check — call this once per day or after each call in dev
# ---------------------------------------------------------------------------

def check_alert_thresholds() -> list[str]:
    """
    Evaluate alert thresholds against today's metrics.
    Returns a list of alert strings (empty if all clear).

    Thresholds per spec:
    - unclear_rate > 15%  → pattern coverage regression
    - contradiction_rate > 5% → callers hedging or script changed
    """
    alerts: list[str] = []
    metrics = get_daily_metrics()

    total = metrics.get("total_calls", 0)
    if total == 0:
        return alerts

    unclear = metrics.get("result_unclear", 0)
    contradiction = metrics.get("contradiction", 0)

    unclear_rate = unclear / total
    contradiction_rate = contradiction / total

    if unclear_rate > 0.15:
        alerts.append(
            f"ALERT: unclear_rate={unclear_rate:.1%} > 15% "
            f"({unclear}/{total}) — pattern coverage regression"
        )

    if contradiction_rate > 0.05:
        alerts.append(
            f"ALERT: contradiction_rate={contradiction_rate:.1%} > 5% "
            f"({contradiction}/{total}) — callers hedging or script changed"
        )

    sheets_attempts = metrics.get("sheets_write_attempt", 0)
    sheets_failures = metrics.get("sheets_write_failure", 0)
    if sheets_attempts > 0:
        failure_rate = sheets_failures / sheets_attempts
        if failure_rate > 0.05:
            alerts.append(
                f"ALERT (api_quota_alert): Google Sheets API failure rate={failure_rate:.1%} > 5% "
                f"({sheets_failures}/{sheets_attempts})"
            )

    return alerts
