# Specification Report: Call Transfer Module

---

## Part 1: Reference Analysis

### Key Sources
| Source | Type | Confidence |
|--------|------|------------|
| Telnyx Transfer Call API (developers.telnyx.com) | Official API reference | High — primary authoritative source |
| Telnyx API Error Codes (developers.telnyx.com) | Official error reference | High |
| Telnyx Call Webhooks documentation | Official webhook event reference | High |
| Telnyx SIP Refer API | Official API reference | High |
| How External Call Transfers Work — Telnyx Help Center | Official support article | High |
| RFC 5589 — SIP Call Control Transfer | Standards document | High |
| FastAPI Background Tasks documentation | Official framework docs | High |
| Existing codebase (`main.py`, `dialer.py`) | First-party code analysis | High |

### Well-Established Findings
- The Telnyx Call Control transfer endpoint is `POST /v2/calls/{call_control_id}/actions/transfer`. Only `to` is required.
- The existing codebase routes all Telnyx API calls through a single `httpx`-based helper. No new dependencies are required to add transfer.
- Transfer must be issued while the call is active. Issuing it after `call.hangup` returns HTTP 422 / error code `90018`.
- For PSTN destinations, `transfer` is the correct mechanism. SIP Refer requires RFC 3515 support at the destination; Bridge requires two pre-existing Telnyx-controlled legs.
- Blind transfer is appropriate for this use case. The AI bot has no further role once classification is complete.
- Leg A remains active if Leg B fails — `call.hangup` fires on Leg B only. This enables retry or fallback behavior.
- The webhook handler must return HTTP 200 immediately. Blocking on downstream API calls causes Telnyx to retry, producing duplicate event processing.
- Every Telnyx command accepts a `command_id` UUID for idempotency. Re-sending the same `command_id` on the same call causes Telnyx to ignore the duplicate.
- SIP `X-*` headers are stripped by PSTN carriers. Context cannot be passed to a PSTN destination via SIP headers.

### Uncertain / Needs Validation
- `timeout_secs` value of 30 (the Telnyx default) is assumed appropriate. **[CONSTRAINT NEEDED: What ring timeout is acceptable before declaring the transfer failed?]**
- Fallback behavior when Leg B is busy or times out is identified (play message, then hangup), but no audio asset URL is specified. **[CONSTRAINT NEEDED: Does a "agents unavailable" audio file exist, and at what URL?]**
- Context delivery mechanism to the receiving agent is unresolved. Research identifies four options but does not specify which to use. **[CONSTRAINT NEEDED: How should classification context (Q1, Q2, action) be delivered to the receiving agent — out-of-band API, audio briefing, or none?]**
- The `TRANSFER_DESTINATION` phone number is a placeholder. **[CONSTRAINT NEEDED: What is the E.164 destination number for qualified lead transfers?]**
- No retry count or retry policy for Leg B failure is specified beyond "retry with alternate number." **[CONSTRAINT NEEDED: How many retry attempts are acceptable? Is there an alternate destination number?]**

---

## Part 2: Current State

### What Is Already in Place
- A FastAPI webhook handler at `POST /webhook` (`main.py`) receives all Telnyx call events.
- All call control commands (hangup, playback_start, record_start, record_stop) are issued via a shared `_telnyx_post(ccid, action, body)` helper using `httpx` with Bearer auth and a 10-second timeout.
- The classification pipeline produces Q1 and Q2 results during the active call, stored per `call_control_id` in in-memory dicts.
- At `call.hangup`, the decision logic evaluates Q1+Q2 results and determines one of four actions: `TRANSFER`, `DISCARD`, `REVIEW_QUEUE`, `SKIPPED`.
- The determined action is written to structured JSON logs (`CLASSIFICATION_JSON`). No Telnyx API call is made based on the action value.
- `asyncio.create_task` is already used for delayed operations, establishing the correct async pattern for non-blocking call control.

### Gaps and Pain Points

**Gap 1 — Transfer is never executed.**
The `TRANSFER` action is classified and logged but no Telnyx transfer command is issued. Qualified leads are identified but not routed.

**Gap 2 — Action is evaluated too late.**
Classification currently happens at `call.hangup`. A transfer command issued at this point fails immediately (Telnyx error 90018 — call already ended). The transfer must be triggered while the call is still active: after `call.recording.transcription.saved` fires for Q2 and both Q1 and Q2 classifications are complete.

**Gap 3 — No transfer destination is configured.**
No environment variable or configuration value exists for the destination phone number. The transfer cannot be issued without it.

**Gap 4 — No failure handling for Leg B events.**
The webhook handler does not distinguish Leg B `call.hangup` events from Leg A events. When Leg B fails (busy, timeout, rejected), the system has no mechanism to detect this and take corrective action on Leg A.

**Gap 5 — No context delivery to receiving agent.**
When a call is transferred, the receiving agent has no information about why the call was transferred or what the caller's classification results were.

---

## Part 3: Implementation Plan

### Phase 1 — Prerequisites
**Dependency:** All subsequent phases depend on Phase 1 completion.

1. Confirm and configure the `TRANSFER_DESTINATION` value — the E.164 phone number of the agent or queue that receives qualified leads.
2. Confirm the acceptable ring timeout (`timeout_secs`) for transfer attempts.
3. Decide on context delivery mechanism for the receiving agent (out-of-band, audio briefing, or deferred).

### Phase 2 — Transfer Capability
**Dependency:** Phase 1 complete.

1. The system must gain the ability to issue a blind transfer command to a configured PSTN destination via the existing `_telnyx_post` helper.
2. The transfer capability must handle all documented failure modes gracefully:
   - Call already ended (422/90018): silent log, no further action
   - Call not yet answered (422/90034): silent log, no further action
   - Invalid destination format (422/10016): error log
   - Call not found (404): warning log
   - Destination timeout (Leg B `call.hangup`, `hangup_cause=timeout`): detected and handled
   - Destination busy (Leg B `call.hangup`, `hangup_cause=user_busy`): detected and handled
3. Each transfer command must include a unique idempotency key.

### Phase 3 — Trigger Point Relocation
**Dependency:** Phase 2 complete.

1. The point at which the `TRANSFER` action is acted upon must move from `call.hangup` to `call.recording.transcription.saved` for Q2 — the earliest point at which both Q1 and Q2 are available and the call is still live.
2. The transfer command must be dispatched asynchronously so the webhook handler returns HTTP 200 before the transfer API call completes.
3. The `call.hangup` handler retains its current role: logging the final action and emitting observability events. It must not attempt any Telnyx API calls.

### Phase 4 — Leg B Event Handling
**Dependency:** Phase 2 complete.

1. The webhook handler must distinguish Leg B events from Leg A events using `call_control_id` tracking.
2. When Leg B `call.hangup` fires with `hangup_cause=timeout` or `hangup_cause=user_busy`, the system must take a defined fallback action on Leg A.
3. Fallback behavior: [CONSTRAINT NEEDED — play "agents unavailable" audio then hangup, or hangup immediately?]

### Phase 5 — Context Delivery (Deferred)
**Dependency:** Phases 1–4 complete. Decision on delivery mechanism required.

1. Classification results (call_id, Q1 result, Q2 result, action) must be made available to the receiving agent at or before bridge completion.
2. Delivery mechanism TBD — see constraint in Part 1.

---

## Part 4: Checklist

### Phase 1 — Prerequisites
- [ ] Obtain and confirm the E.164 destination phone number for TRANSFER routing
- [ ] Define acceptable `timeout_secs` value for transfer ring timeout
- [ ] Decide on context delivery mechanism (out-of-band, audio briefing, or none for now)
- [ ] Add `TRANSFER_DESTINATION` to `.env.example`

### Phase 2 — Transfer Capability
- [ ] Transfer command can be issued to a PSTN destination using the existing HTTP helper
- [ ] Transfer command includes a unique UUID idempotency key on every invocation
- [ ] HTTP 422/90018 (call ended) is caught, logged at INFO level, and does not propagate
- [ ] HTTP 422/90034 (not answered) is caught, logged at WARNING level, and does not propagate
- [ ] HTTP 422/10016 (bad number format) is caught and logged at ERROR level
- [ ] HTTP 404 is caught and logged at WARNING level
- [ ] Unrecognised non-2xx responses are logged at ERROR level
- [ ] Network exceptions are caught and logged at ERROR level without retry

### Phase 3 — Trigger Point
- [ ] Transfer is triggered from `call.recording.transcription.saved` for Q2, not from `call.hangup`
- [ ] Transfer is only triggered when both Q1 and Q2 results are available and action is `TRANSFER`
- [ ] Transfer dispatch does not block the webhook 200 response
- [ ] `call.hangup` handler makes no Telnyx API calls (log only)
- [ ] Transfer is not triggered for `DISCARD`, `REVIEW_QUEUE`, or `SKIPPED` actions

### Phase 4 — Leg B Event Handling
- [ ] Webhook handler identifies whether an incoming `call.hangup` belongs to Leg A or Leg B
- [ ] Leg B `call.hangup` with `hangup_cause=timeout` triggers defined fallback on Leg A
- [ ] Leg B `call.hangup` with `hangup_cause=user_busy` triggers defined fallback on Leg A
- [ ] Leg B `call.hangup` with `hangup_cause=call_rejected` triggers defined fallback on Leg A
- [ ] Leg B events do not trigger classification logging (only Leg A events log `CLASSIFICATION_JSON`)

### Phase 5 — Context Delivery
- [ ] [DEFERRED — pending constraint resolution on delivery mechanism]

---

## Constraints

| Constraint | Value | Source |
|------------|-------|--------|
| Transfer mechanism | Blind (cold) transfer only | Research §4 |
| Transport protocol | Telnyx Call Control `transfer` action (PSTN) | Research §3 |
| HTTP client | Existing `httpx` synchronous client, 10-second timeout | Research §1 |
| Authentication | Bearer token via `TELNYX_API_KEY` environment variable | Research §2 |
| Destination format | E.164 string only (e.g. `+18005550100`) | Research §11, error 10016 |
| Webhook response latency | Must return HTTP 200 before executing transfer API call | Research §9 |
| Transfer trigger | Must occur while call is active — before `call.hangup` | Research §6 |
| SDK usage | Telnyx Python SDK v4.88.1 does not expose action methods — use `httpx` directly | Research §1 |
| SIP headers | Cannot be used for PSTN context delivery — stripped by carriers | Research §8 |
| Idempotency | Every transfer command must include a unique `command_id` UUID | Research §2 |
| Retry on network error | Must NOT retry — call state after network error is unknown | Research §7 |
| Ring timeout | 5–600 seconds (Telnyx bounds); recommended 30 seconds | Research §2 |
| New dependencies | None permitted — no new packages beyond existing stack | Research §1 |

---

## Success Criteria

| Criterion | Measurable Outcome |
|-----------|-------------------|
| Transfer executes on qualified leads | Every call where Q1=NO and Q2=YES results in a Telnyx transfer command being issued while the call is active |
| No transfer on disqualified calls | Calls where Q1=YES or (Q1=NO and Q2=NO) produce no transfer command |
| No 90018 errors under normal flow | Zero occurrences of Telnyx error 90018 during standard call completion (caller stays on line through Q2) |
| Webhook response unblocked | Webhook handler returns HTTP 200 within the existing response time — transfer dispatch does not add latency to the 200 response |
| Transfer failures are observable | Every transfer failure (422, 404, network error, Leg B hangup) produces a structured log entry at the correct severity level |
| Leg B failure does not strand Leg A | When Leg B hangs up with `hangup_cause=timeout` or `user_busy`, Leg A receives a defined follow-up action within `timeout_secs` of the transfer attempt |
| Idempotency enforced | No call receives two transfer commands for the same classification event |
| `call.hangup` handler unchanged | `CLASSIFICATION_JSON` log entries continue to emit correctly and no regression in alert threshold logic |
