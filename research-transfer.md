# Research: Call Transfer via Telnyx Call Control API

## 1. How Transfer Works in This Codebase

### Existing Pattern
All Telnyx call control commands use `httpx` directly (the SDK v4.88.1 does not expose action methods).
Every command goes through the same helper in `main.py:65-74`:

```python
def _telnyx_post(ccid: str, action: str, body: dict) -> httpx.Response:
    url = f"{TELNYX_BASE}/calls/{ccid}/actions/{action}"
    headers = {
        "Authorization": f"Bearer {TELNYX_API_KEY}",
        "Content-Type": "application/json",
    }
    return httpx.post(url, json=body, headers=headers, timeout=10)
```

Adding transfer requires only a new `_safe_transfer(ccid, destination)` function following the same pattern — no new dependencies needed.

### Where Transfer Gets Called
The action is determined at `call.hangup` (`main.py:236-259`). Currently the action value is only logged — it does not trigger any Telnyx API call. The transfer command needs to be issued **before** the hangup, at the end of Q2 recording, once classification is complete.

---

## 2. Telnyx Transfer API

### Endpoint
```
POST https://api.telnyx.com/v2/calls/{call_control_id}/actions/transfer
```

### Required Parameter
| Field | Type | Description |
|-------|------|-------------|
| `to` | string | Destination in E.164 (`+18005550100`) or SIP URI (`sip:agent@pbx.example.com`) |

### Key Optional Parameters
| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `timeout_secs` | int (5–600) | 30 | How long to ring before giving up. On timeout, Leg B hangs up; Leg A stays active. |
| `from` | string | original `to` number | Caller ID shown to transfer destination |
| `from_display_name` | string | — | Display name shown to transfer destination |
| `audio_url` | string | — | Audio played to transfer destination before bridging |
| `park_after_unbridge` | string | — | Set `"self"` to keep Leg A alive after Leg B hangs up |
| `client_state` | string | — | Base64 JSON echoed back in Leg A webhooks |
| `target_leg_client_state` | string | — | Base64 JSON echoed back in Leg B webhooks |
| `command_id` | UUID string | — | Idempotency key — prevents double-transfer on retries |
| `custom_headers` | array | — | SIP headers injected into outgoing INVITE (for context passing) |
| `webhook_url` | string | — | Override webhook endpoint for this transfer's events |
| `record` | enum | — | `record-from-answer` to auto-record the transferred call |

### Success Response
```json
{"data": {"result": "ok"}}
```
HTTP 200 or 201.

---

## 3. Three Transfer Mechanisms Compared

| Mechanism | Endpoint | Telnyx in media path? | Cost | Use case |
|-----------|----------|----------------------|------|----------|
| **Transfer** | `/actions/transfer` | Yes | Two legs billed | PSTN destinations, any phone number |
| **Bridge** | `/actions/bridge` | Yes | Two legs billed | Connecting two Telnyx-controlled legs you dialed separately |
| **SIP Refer** | `/actions/refer` | No (exits after handoff) | Lower — no outbound leg charge | SIP-to-SIP only; destination must support RFC 3515 |

**For this project:** Use `transfer` — destination is a phone number (PSTN), not a SIP URI we control.

---

## 4. Transfer Types: Blind vs Warm

| Type | Description | Use here |
|------|-------------|----------|
| **Blind (Cold)** | Send call to destination immediately, original leg drops. One API call. | Yes — AI bot has no further value after classification |
| **Warm (Attended)** | Put caller on hold, dial destination, brief agent, then complete transfer. Requires second outbound leg + bridge. | Not needed for this use case |

**Decision: Blind transfer.** The bot has already classified the call. No need for a warm handoff.

---

## 5. Webhook Events During Transfer

```
[TRANSFER command issued on Leg A]
        ↓
call.initiated          → Leg B created, Telnyx dialing destination
        ↓
  ┌─────────────────────────────────────┐
  │ Leg B answers                       │ Leg B fails (busy/timeout/rejected)
  ↓                                     ↓
call.answered (Leg B)            call.hangup (Leg B only)
  ↓                              hangup_cause: timeout | user_busy |
call.bridged (both legs)                 call_rejected | normal_clearing
  ↓                                     ↓
call.hangup (when either hangs up)    Leg A still active → retry or play message
```

Key field from `call.hangup`: `hangup_cause`
- `normal_clearing` — clean hangup
- `timeout` — destination didn't answer in `timeout_secs`
- `user_busy` — SIP 486, destination busy
- `call_rejected` — SIP 603
- `time_limit` — max duration reached

---

## 6. Race Condition: call.hangup vs Transfer

**The problem:** The classifier runs at `call.hangup`. By then, the call is already ended — you cannot transfer a hung-up call. Issuing transfer on a dead call returns HTTP 422 with error code `90018` ("Call has already ended").

**The solution:** Transfer must be triggered **before** the caller hangs up — during the active call, after Q2 classification is complete, not in the `call.hangup` handler.

**Correct event to trigger transfer from:** After `call.recording.transcription.saved` for Q2, once both Q1 and Q2 results are known and the decision is `TRANSFER`. This is while the call is still live.

**Guard against 422:** Wrap in try/except, check for status code 422 and error code 90018 — means caller already hung up before transfer could execute. Log and drop.

---

## 7. Failure Handling

| Failure | Signal | Handling |
|---------|--------|----------|
| Destination no answer | `call.hangup` Leg B, `hangup_cause=timeout` | Leg A stays active; play "agents unavailable" message, then hangup |
| Destination busy | `call.hangup` Leg B, `hangup_cause=user_busy` | Retry with alternate number, or hangup with message |
| Caller hung up before transfer | HTTP 422, error code `90018` | Catch exception, log, no further action |
| Call not answered yet | HTTP 422, error code `90034` | Do not transfer before `call.answered` |
| Network error | Exception from httpx | Log error, do not retry (call may have ended) |

---

## 8. Passing Context to the Receiving Agent

Options in order of simplicity:

1. **`custom_headers`** (SIP INVITE headers) — inject `X-*` headers into the outgoing SIP INVITE. Only works if destination is SIP-aware (e.g. your own PBX, another Telnyx number with Call Control).

2. **`target_leg_client_state`** — base64-encoded JSON echoed in all Leg B webhooks. Useful if Leg B is also your own system.

3. **Out-of-band API/DB call** — before issuing transfer, POST the classification result (call_id, Q1, Q2, action) to a CRM or internal API. Correlate using the caller's phone number or a shared ID.

4. **Audio briefing** (`audio_url`) — play a pre-recorded or TTS message to the agent before bridging ("Transferring a qualified lead: does not own the vehicle, has existing insurance").

**For PSTN transfers** (standard phone numbers): SIP headers are stripped by carriers. Use out-of-band (option 3) or audio briefing (option 4).

---

## 9. Async Pattern for FastAPI

The existing codebase already uses `asyncio.create_task` for delayed operations (`_delayed_record_stop`, `_delayed_hangup`). Transfer follows the same pattern:

```python
# Return 200 to Telnyx immediately, execute transfer in background
asyncio.create_task(_do_transfer(ccid, destination))
```

Never block the webhook response path with synchronous httpx calls — Telnyx will retry the webhook if no 200 is returned quickly.

---

## 10. Implementation Plan for This Codebase

### New function to add to `main.py`
```python
def _safe_transfer(ccid: str, destination: str) -> None:
    """Blind transfer to destination. Follows same pattern as _safe_hangup."""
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
            else:
                logger.error(f"transfer 422: {err}")
        elif resp.status_code == 404:
            logger.warning("transfer 404 — call not found")
        elif resp.status_code not in (200, 201):
            logger.error(f"transfer error {resp.status_code}: {resp.text}")
        else:
            logger.info(f"transfer OK → destination={destination}")
    except Exception as exc:
        logger.error(f"transfer error: {exc}")
```

### Where to call it
After `call.recording.transcription.saved` for Q2, once both classifications are complete and decision is `TRANSFER` — while the call is still live. Not in `call.hangup`.

### Environment variable needed
```
TRANSFER_DESTINATION=+1XXXXXXXXXX  # the agent/queue number to transfer to
```

---

## 11. Key Error Codes Reference

| HTTP | Telnyx Code | Meaning |
|------|-------------|---------|
| 422 | 90018 | Call already ended — too late to transfer |
| 422 | 90034 | Call not answered yet — too early |
| 422 | 10016 | `to` number not in E.164 format |
| 422 | 10011 | SRTP not supported on PSTN calls |
| 404 | — | Invalid call_control_id |
| 401 | — | Bad API key |

---

## Sources
- [Telnyx Transfer Call API](https://developers.telnyx.com/api/call-control/transfer-call)
- [Telnyx API Error Codes](https://developers.telnyx.com/development/api-fundamentals/api-errors)
- [Telnyx Call Webhooks](https://preview.redoc.ly/telnyx/FILE-557-Storage-Docs-Update/docs/v1/call-control/call-webhooks/)
- [Telnyx SIP Refer](https://developers.telnyx.com/api/call-control/refer-call)
- [How External Call Transfers Work — Telnyx Help](https://support.telnyx.com/en/articles/13117410-how-external-call-transfers-work)
- [FastAPI Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/)
- [RFC 5589 — SIP Call Control Transfer](https://datatracker.ietf.org/doc/html/rfc5589)
