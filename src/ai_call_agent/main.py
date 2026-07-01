import asyncio
import os
import base64
import json
import time
import uuid
import logging

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ai_call_agent.classifier import classify, Classification
from ai_call_agent.observability import (
    log_classification, check_alert_thresholds,
    record_ttfa, record_tat
)
from contextlib import asynccontextmanager
from ai_call_agent.sheets import ensure_header_row, write_call_row

# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------
load_dotenv()

TELNYX_API_KEY = os.environ["TELNYX_API_KEY"]
QUESTION1_URL = os.environ["QUESTION1_URL"]
QUESTION2_URL = os.environ["QUESTION2_URL"]
TRANSFER_DESTINATION = os.environ["TRANSFER_DESTINATION"]
GOOGLE_SHEETS_CREDENTIALS = os.environ["GOOGLE_SHEETS_CREDENTIALS"]
GOOGLE_SHEET_ID = os.environ["GOOGLE_SHEET_ID"]

TELNYX_BASE = "https://api.telnyx.com/v2"
RECORD_DURATION = 5  # seconds per answer recording

# Tracks which (call_control_id, stage) pairs have received a transcript
_transcript_received: dict[str, set[str]] = {}
# Maps recording_id → Q1/Q2 label (set when call.recording.saved fires)
_recording_label: dict[str, str] = {}
# Maps call_control_id → {"Q1": Classification, "Q2": Classification}
_call_results: dict[str, dict[str, Classification]] = {}
# Maps call_control_id → {"Q1": float_ms, "Q2": float_ms}
_processing_ms: dict[str, dict[str, float]] = {}
# Maps leg_b_ccid → leg_a_ccid (populated when transfer is dispatched)
_leg_b_calls: dict[str, str] = {}
# Maps call_control_id → {"Q1": raw_transcript, "Q2": raw_transcript}
_original_transcripts: dict[str, dict[str, str]] = {}
# Maps call_control_id → {"from": str, "to": str}
_call_meta: dict[str, dict[str, str]] = {}
# Maps recording_id → time.perf_counter() for TAT tracking
_recording_times: dict[str, float] = {}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app):
    await ensure_header_row()
    yield


app = FastAPI(lifespan=lifespan)

@app.middleware("http")
async def webhook_latency_middleware(request: Request, call_next):
    start_time = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start_time) * 1000

    if request.url.path == "/webhook" and request.method == "POST":
        if duration_ms > 1500:
            logger.error(f"sla_breach_critical: webhook processed in {duration_ms:.2f}ms")
        elif duration_ms > 200:
            logger.warning(f"latency_warning: webhook processed in {duration_ms:.2f}ms")
    
    return response


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------

def encode_state(stage: str) -> str:
    """Encode {"stage": stage} as base64-encoded JSON."""
    return base64.b64encode(json.dumps({"stage": stage}).encode()).decode()


def decode_state(client_state_b64: str | None) -> dict:
    """Decode a base64-encoded JSON state string. Never raises."""
    if not client_state_b64:
        return {}
    try:
        return json.loads(base64.b64decode(client_state_b64).decode())
    except Exception as exc:
        logger.warning(f"Failed to decode client_state: {exc}")
        return {}


# ---------------------------------------------------------------------------
# Telnyx REST helpers (direct httpx — SDK 4.88.1 does not expose action methods)
# ---------------------------------------------------------------------------

def _telnyx_post(ccid: str, action: str, body: dict) -> httpx.Response:
    url = f"{TELNYX_BASE}/calls/{ccid}/actions/{action}"
    headers = {
        "Authorization": f"Bearer {TELNYX_API_KEY}",
        "Content-Type": "application/json",
    }
    return httpx.post(url, json=body, headers=headers, timeout=10)


def _safe_hangup(ccid: str) -> None:
    try:
        resp = _telnyx_post(ccid, "hangup", {"command_id": str(uuid.uuid4())})
        if resp.status_code not in (200, 201):
            logger.error(f"Hangup error {resp.status_code}: {resp.text}")
    except Exception as exc:
        logger.error(f"Hangup error: {exc}")


def _safe_transfer(ccid: str, destination: str) -> None:
    try:
        body = {
            "to": destination,
            "timeout_secs": 30,
            "command_id": str(uuid.uuid4()),
        }
        resp = _telnyx_post(ccid, "transfer", body)
        if resp.status_code == 422:
            err = resp.text
            if "90018" in err or "already ended" in err:
                logger.info("transfer skipped — call already ended")
            elif "90034" in err:
                logger.warning("transfer skipped — call not yet answered")
            elif "10016" in err:
                logger.error(f"transfer 422 — invalid destination format: {err}")
            else:
                logger.error(f"transfer 422: {err}")
        elif resp.status_code == 404:
            logger.warning("transfer 404 — call not found")
        elif resp.status_code not in (200, 201):
            logger.error(f"transfer error {resp.status_code}: {resp.text}")
        else:
            logger.info(f"transfer OK → destination={destination}")
            try:
                leg_b_ccid = resp.json().get("data", {}).get("call_control_id")
                if leg_b_ccid:
                    _leg_b_calls[leg_b_ccid] = ccid
                    logger.info(f"leg_b registered leg_b_ccid={leg_b_ccid}")
            except Exception:
                pass
    except Exception as exc:
        logger.error(f"transfer error: {exc}")


async def _do_transfer(ccid: str, destination: str) -> None:
    _safe_transfer(ccid, destination)


def _safe_playback_start(ccid: str, audio_url: str, next_stage: str) -> None:
    try:
        body = {
            "audio_url": audio_url,
            "client_state": encode_state(next_stage),
            "command_id": str(uuid.uuid4()),
        }
        resp = _telnyx_post(ccid, "playback_start", body)
        if resp.status_code == 404:
            logger.warning("playback_start 404 — call already ended")
        elif resp.status_code == 422:
            if "90018" in resp.text or "already ended" in resp.text:
                logger.info("playback_start skipped — call already ended (post-hangup event)")
            else:
                logger.error(f"playback_start 422: {resp.text}")
                _safe_hangup(ccid)
        elif resp.status_code not in (200, 201):
            logger.error(f"playback_start error {resp.status_code}: {resp.text}")
        else:
            logger.info(f"playback_start OK → stage={next_stage}")
    except Exception as exc:
        logger.error(f"playback_start error: {exc}")


def _safe_record_start(ccid: str, next_stage: str) -> None:
    try:
        body = {
            "format": "mp3",
            "channels": "single",
            "transcription": True,
            "transcription_engine": "deepgram/nova-3",
            "transcription_language": "en-US",
            "filler_words": True,
            "client_state": encode_state(next_stage),
            "command_id": str(uuid.uuid4()),
        }
        resp = _telnyx_post(ccid, "record_start", body)
        if resp.status_code == 404:
            logger.warning("record_start 404 — call already ended")
        elif resp.status_code == 422:
            logger.error(f"record_start 422: {resp.text}")
            _safe_hangup(ccid)
        elif resp.status_code not in (200, 201):
            logger.error(f"record_start error {resp.status_code}: {resp.text}")
        else:
            logger.info(f"record_start OK → stage={next_stage}")
    except Exception as exc:
        logger.error(f"record_start error: {exc}")


async def _delayed_hangup(ccid: str) -> None:
    """Wait after Q2 recording saved so post-call transcription webhook
    can be delivered before the call is torn down."""
    await asyncio.sleep(5)
    _safe_hangup(ccid)


async def _delayed_record_stop(ccid: str) -> None:
    """Wait RECORD_DURATION seconds then explicitly stop recording so
    call.recording.saved fires mid-call and the flow continues."""
    await asyncio.sleep(RECORD_DURATION)
    try:
        resp = _telnyx_post(ccid, "record_stop", {"command_id": str(uuid.uuid4())})
        if resp.status_code == 404:
            logger.info("record_stop 404 — call already ended, skipping")
        elif resp.status_code not in (200, 201):
            logger.error(f"record_stop error {resp.status_code}: {resp.text}")
        else:
            logger.info("record_stop OK — waiting for call.recording.saved")
    except Exception as exc:
        logger.error(f"record_stop error: {exc}")


# ---------------------------------------------------------------------------
# Webhook endpoint
# ---------------------------------------------------------------------------

@app.post("/webhook")
async def webhook(request: Request):
    body = await request.json()
    event_type = body.get("data", {}).get("event_type", "")
    payload = body.get("data", {}).get("payload", {})
    ccid = payload.get("call_control_id")
    state = decode_state(payload.get("client_state"))
    stage = state.get("stage", "")

    if event_type == "call.initiated":
        from_number = (payload.get("from") or {}).get("phone_number", "") if isinstance(payload.get("from"), dict) else payload.get("from", "")
        to_number = payload.get("to", "")
        _call_meta[ccid] = {"from": from_number or "", "to": to_number or ""}
        logger.info(f"call.initiated from={from_number} to={to_number}")

    elif event_type == "call.answered":
        start_time = time.perf_counter()
        _safe_playback_start(ccid, QUESTION1_URL, "Q1_PLAYING")
        end_time = time.perf_counter()
        record_ttfa(ccid, start_time, end_time)

    elif event_type == "call.playback.ended":
        if stage == "Q1_PLAYING":
            _safe_record_start(ccid, "Q1_RECORDING")
            asyncio.create_task(_delayed_record_stop(ccid))
        elif stage == "Q2_PLAYING":
            _safe_record_start(ccid, "Q2_RECORDING")
            asyncio.create_task(_delayed_record_stop(ccid))
        else:
            logger.info(f"call.playback.ended in unexpected stage: {stage!r}")

    elif event_type == "call.recording.saved":
        recording_id = payload.get("recording_id", "")
        _recording_times[recording_id] = time.perf_counter()
        if stage == "Q1_RECORDING":
            _recording_label[recording_id] = "Q1"
            logger.info(f"Q1 recording saved. recording_id: {recording_id}")
            _safe_playback_start(ccid, QUESTION2_URL, "Q2_PLAYING")
        elif stage == "Q2_RECORDING":
            _recording_label[recording_id] = "Q2"
            logger.info(f"Q2 recording saved. recording_id: {recording_id}")
            asyncio.create_task(_delayed_hangup(ccid))
        else:
            logger.info(f"call.recording.saved in unexpected stage: {stage!r}")

    elif event_type == "call.recording.transcription.saved":
        recording_id = payload.get("recording_id", "")
        if recording_id in _recording_times:
            start_time = _recording_times.pop(recording_id)
            record_tat(recording_id, start_time, time.perf_counter())
        raw_text = payload.get("transcription_text", "")
        # Strip "Channel N: " prefix added by Telnyx for multi-channel recordings
        transcript = raw_text.split(": ", 1)[-1] if raw_text.startswith("Channel") else raw_text
        label = _recording_label.pop(recording_id, None)
        if not label:
            logger.warning(f"call.recording.transcription.saved for unknown recording_id={recording_id}")
            return JSONResponse({"status": "ok"})
        logger.info(f"TRANSCRIPT [{label}] recording_id={recording_id} | {transcript}")
        _t0 = time.perf_counter()
        classification = classify(transcript, label)
        elapsed_ms = (time.perf_counter() - _t0) * 1000
        _call_results.setdefault(ccid, {})[label] = classification
        _processing_ms.setdefault(ccid, {})[label] = elapsed_ms
        _original_transcripts.setdefault(ccid, {})[label] = transcript
        logger.info(
            f"CLASSIFICATION [{label}] result={classification.result} "
            f"confidence={classification.confidence} rule={classification.matched_rule} "
            f"ms={elapsed_ms:.3f}"
        )
        stage_key = "Q1_RECORDING" if label == "Q1" else "Q2_RECORDING"
        _transcript_received.setdefault(ccid, set()).add(stage_key)

        # Dispatch transfer immediately if Q2 just arrived and decision is TRANSFER
        if label == "Q2":
            results_now = _call_results.get(ccid, {})
            q1_now = results_now.get("Q1")
            q2_now = results_now.get("Q2")
            if q1_now is not None and q2_now is not None:
                if q1_now.result == "NO" and q2_now.result == "YES":
                    logger.info(f"TRANSFER dispatch — qualified lead ccid={ccid}")
                    asyncio.create_task(_do_transfer(ccid, TRANSFER_DESTINATION))

    elif event_type == "call.hangup":
        # Check if this is a Leg B (transfer destination) hangup
        if ccid in _leg_b_calls:
            leg_a_ccid = _leg_b_calls.pop(ccid)
            hangup_cause = payload.get("hangup_cause", "unknown")
            if hangup_cause in ("timeout", "user_busy", "call_rejected"):
                logger.warning(
                    f"TRANSFER FAILED leg_b_ccid={ccid} leg_a_ccid={leg_a_ccid} "
                    f"hangup_cause={hangup_cause}"
                )
            else:
                logger.info(
                    f"TRANSFER leg_b hangup leg_b_ccid={ccid} "
                    f"hangup_cause={hangup_cause}"
                )
            return JSONResponse({"status": "ok"})
        logger.info(f"Call ended. hangup_cause={payload.get('hangup_cause')} stage={stage}")
        received = _transcript_received.pop(ccid, set())
        if "Q1_RECORDING" not in received:
            logger.warning(f"TRANSCRIPT MISSING [Q1] ccid={ccid}")
        if "Q2_RECORDING" not in received:
            logger.warning(f"TRANSCRIPT MISSING [Q2] ccid={ccid}")
        results = _call_results.pop(ccid, {})
        ms_map = _processing_ms.pop(ccid, {})
        transcripts = _original_transcripts.pop(ccid, {})
        meta = _call_meta.pop(ccid, {})
        q1 = results.get("Q1")
        q2 = results.get("Q2")

        # Determine action
        if q1 is None or q2 is None:
            action = "SKIPPED"
            logger.warning(f"DECISION SKIPPED — missing classification(s) ccid={ccid}")
        elif q1.result == "UNCLEAR" or q2.result == "UNCLEAR":
            action = "REVIEW_QUEUE"
            logger.info(f"DECISION: REVIEW_QUEUE — unclear answer ccid={ccid}")
        elif q1.confidence == "LOW" and q1.result != "NO":
            action = "REVIEW_QUEUE"
            logger.info(f"DECISION: REVIEW_QUEUE — Q1 low confidence ccid={ccid}")
        elif q1.result == "YES":
            action = "DISCARD"
            logger.info(f"DECISION: DISCARD — caller already insured ccid={ccid}")
        elif q1.result == "NO" and q2.result == "NO":
            action = "DISCARD"
            logger.info(f"DECISION: DISCARD — caller does not own car ccid={ccid}")
        elif q1.result == "NO" and q2.result == "YES":
            action = "TRANSFER"
            if q2.confidence == "LOW":
                action = "TRANSFER"  # still transfer, flag via observability
            logger.info(f"DECISION: {action} — qualified lead ccid={ccid}")
        else:
            action = "REVIEW_QUEUE"
            logger.info(f"DECISION: REVIEW_QUEUE — unhandled state q1={q1.result if q1 else 'N/A'} q2={q2.result if q2 else 'N/A'} ccid={ccid}")

        # Emit structured JSON log for each question that was classified
        if q1 is not None:
            log_classification(
                call_id=ccid,
                question="Q1",
                original_transcript=transcripts.get("Q1", ""),
                normalized_transcript=q1.normalized,
                result=q1.result,
                confidence=q1.confidence,
                matched_rule=q1.matched_rule,
                action=action,
                processing_ms=ms_map.get("Q1", 0.0),
            )
        if q2 is not None:
            log_classification(
                call_id=ccid,
                question="Q2",
                original_transcript=transcripts.get("Q2", ""),
                normalized_transcript=q2.normalized,
                result=q2.result,
                confidence=q2.confidence,
                matched_rule=q2.matched_rule,
                action=action,
                processing_ms=ms_map.get("Q2", 0.0),
            )

        # Check alert thresholds after every call (acceptable in low-volume dev env)
        alerts = check_alert_thresholds()
        for alert in alerts:
            logger.warning(alert)

        # Build 15-column Sheets row and dispatch background write (C2, C3, C18)
        from datetime import datetime, timezone
        from ai_call_agent.observability import compute_flags
        q1_flags_list = compute_flags(
            result=q1.result if q1 else "",
            confidence=q1.confidence if q1 else "",
            matched_rule=q1.matched_rule if q1 else "",
            action=action,
            original_transcript=transcripts.get("Q1", ""),
        ) if q1 else []
        q2_flags_list = compute_flags(
            result=q2.result if q2 else "",
            confidence=q2.confidence if q2 else "",
            matched_rule=q2.matched_rule if q2 else "",
            action=action,
            original_transcript=transcripts.get("Q2", ""),
        ) if q2 else []
        all_flags = list(dict.fromkeys(q1_flags_list + q2_flags_list))
        sheets_row = [
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            ccid,
            meta.get("from", ""),
            meta.get("to", ""),
            transcripts.get("Q1", ""),
            q1.result if q1 else "",
            q1.confidence if q1 else "",
            q1.matched_rule if q1 else "",
            transcripts.get("Q2", ""),
            q2.result if q2 else "",
            q2.confidence if q2 else "",
            q2.matched_rule if q2 else "",
            action,
            payload.get("hangup_cause", ""),
            ",".join(all_flags),
        ]
        asyncio.create_task(write_call_row(sheets_row))

    else:
        logger.info(f"Unhandled event: {event_type}")

    return JSONResponse({"status": "ok"})
