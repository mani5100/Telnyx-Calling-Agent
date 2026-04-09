# Telnyx Calling Agent

An intelligent outbound call automation system that qualifies insurance leads using AI-driven speech recognition and classification. The agent dials prospects, asks two qualification questions, transcribes responses in real time using Deepgram, classifies answers with a 9-layer NLP pipeline, and logs structured results to Google Sheets — all without human intervention.

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Call Flow](#call-flow)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Running the Agent](#running-the-agent)
- [Making a Call](#making-a-call)
- [Classifier](#classifier)
- [Decision Logic](#decision-logic)
- [Google Sheets Output](#google-sheets-output)
- [Observability](#observability)
- [Testing](#testing)

---

## Overview

The Telnyx Calling Agent automates outbound lead qualification calls for insurance campaigns. It:

1. Dials a phone number via the **Telnyx Call Control API**
2. Plays two pre-recorded audio questions to the caller
3. Records and transcribes each response using **Deepgram Nova-3**
4. Classifies each transcript as **YES / NO / UNCLEAR** via a multi-layer regex pipeline
5. Applies business logic to determine the call action: **TRANSFER**, **DISCARD**, or **REVIEW_QUEUE**
6. Appends a structured 15-column row to **Google Sheets**
7. Flags calls needing human review based on confidence and ambiguity signals

**Target Use Case:** Identify uninsured callers who own their own vehicle — qualifying them as warm transfer leads.

---

## Architecture

```
┌─────────────────┐
│  Dialer Script  │  python -m ai_call_agent.dialer +1XXXXXXXXXX
└────────┬────────┘
         │  Telnyx REST API (initiate call)
         ▼
┌────────────────────────────┐
│  Telnyx Call Control API   │  Dials, plays audio, records, transcribes
└────────┬───────────────────┘
         │  Webhook events (HTTP POST)
         ▼
┌────────────────────────────────────────┐
│  FastAPI Webhook Server  (main.py)     │
│  - State machine (6 stages per call)  │
│  - Issues Telnyx commands             │
│  - Invokes classifier on transcripts  │
│  - Triggers Sheets writes and logging │
└──────────┬─────────────────┬──────────┘
           │                 │
           ▼                 ▼
┌──────────────────┐  ┌─────────────────────┐
│  Google Sheets   │  │  Structured Logger  │
│  (append row)    │  │  (JSON, stderr)     │
└──────────────────┘  └─────────────────────┘
```

---

## Call Flow

The webhook handler drives a deterministic 6-stage state machine. State is encoded in Telnyx's `client_state` field (base64) and passed with every command.

| Stage | Trigger | Action |
|---|---|---|
| `Q1_PENDING` | Call initiated | Wait for answer |
| `Q1_PLAYING` | `call.answered` | Play Question 1 audio |
| `Q1_RECORDING` | `call.playback.ended` (Q1) | Start 5-second recording |
| `Q2_PLAYING` | `call.recording.saved` (Q1) | Play Question 2 audio |
| `Q2_RECORDING` | `call.playback.ended` (Q2) | Start 5-second recording |
| `CALL_ENDED` | `call.hangup` | Classify both transcripts, compute action, write to Sheets |

Transcription arrives asynchronously via `call.recording.transcription.saved` events, which may fire before or after `call.hangup`.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.13+ |
| Web Framework | FastAPI + Uvicorn |
| Voice API | Telnyx Call Control API v2 |
| Transcription | Deepgram Nova-3 (via Telnyx) |
| HTTP Client | httpx (async) |
| Sheets | gspread 6.x + gspread-asyncio |
| Auth | Google OAuth2 (via google-auth-oauthlib) |
| Package Manager | uv |
| Testing | pytest |
| Local Tunneling | ngrok |

> **Note:** Telnyx SDK version is pinned to `4.88.1`. Versions `4.87.1` and `4.87.2` were flagged as compromised and must not be used.

---

## Project Structure

```
ai-call-agent/
├── src/ai_call_agent/
│   ├── __init__.py          # Package entry point (uvicorn launcher)
│   ├── main.py              # FastAPI app + webhook handler + state machine
│   ├── classifier.py        # 9-layer YES/NO/UNCLEAR classification pipeline
│   ├── dialer.py            # Outbound call initiator script
│   ├── sheets.py            # Google Sheets client + deduplication
│   ├── observability.py     # Structured logging, metrics, alert thresholds
│   └── tests/
│       └── test_classifier.py   # 39 pytest cases (spec + edge cases)
├── DOCS/                    # Research & specification documents
├── SDD/                     # Software Design Documents
├── pyproject.toml           # Package metadata and dependencies
├── uv.lock                  # Locked dependency tree
├── .env.example             # Configuration template
└── README.md
```

---

## Prerequisites

Before running the agent, ensure you have:

- **Python 3.13+** installed
- **uv** package manager (`pip install uv` or see [uv docs](https://docs.astral.sh/uv/))
- A **Telnyx account** with:
  - An API key (Mission Control → Auth → API Keys)
  - A Call Control Application created and configured
  - An Outbound Voice Profile linked to the Call Control App
  - A DID (phone number) assigned to the app
  - Webhook API version set to **v2** (critical — v1 events will not work)
- Two **MP3 audio files** hosted at public HTTPS URLs (mono, 8–16 kHz, 64–128 kbps, ≤20 MB each)
- A **Google Sheet** with its ID (from the spreadsheet URL)
- **Google OAuth2 credentials** (generated via `gspread.oauth()` — see [Configuration](#configuration))
- **ngrok** for local webhook exposure during development

---

## Installation

```bash
# Clone the repository
git clone <repo-url>
cd "AI Call Agent"

# Create and activate a virtual environment
uv venv
source .venv/bin/activate       # Linux/macOS
# or
.venv\Scripts\activate          # Windows

# Install dependencies
uv sync

# Copy environment template
cp .env.example .env
```

---

## Configuration

Edit `.env` with your credentials:

```bash
# ── Telnyx ────────────────────────────────────────────────────────────────────
TELNYX_API_KEY=KEY016...                   # Telnyx API key (starts with KEY0)
TELNYX_CONNECTION_ID=2012345678901234567   # Call Control Application ID
TELNYX_FROM_NUMBER=+1XXXXXXXXXX           # Your Telnyx DID in E.164 format

# ── Audio Files (publicly accessible HTTPS, Content-Type: audio/mpeg) ─────────
QUESTION1_URL=https://your-host.com/q1.mp3
QUESTION2_URL=https://your-host.com/q2.mp3

# ── Webhook (use ngrok URL for local dev) ─────────────────────────────────────
WEBHOOK_URL=https://xxxx-xxxx.ngrok-free.app/webhook

# ── Transfer Destination ──────────────────────────────────────────────────────
TRANSFER_DESTINATION=+1XXXXXXXXXX         # Number to transfer qualified leads to

# ── Google Sheets ─────────────────────────────────────────────────────────────
# Generate credentials by running once locally:
#   python -c "import gspread; gspread.oauth()"
# Then copy contents of ~/.config/gspread/authorized_user.json here:
GOOGLE_SHEETS_CREDENTIALS={"token":"ya29...","refresh_token":"1//...","client_id":"....apps.googleusercontent.com","client_secret":"GOCSPX-...","token_uri":"https://oauth2.googleapis.com/token","scopes":["https://www.googleapis.com/auth/spreadsheets"]}

# Google Sheet ID (the long ID in the spreadsheet URL)
GOOGLE_SHEET_ID=1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms
```

### Setting up Google Sheets Credentials

Run the following **once** on your local machine to authorize access:

```bash
python -c "import gspread; gspread.oauth()"
```

This opens a browser OAuth2 flow. After authorization, copy the contents of `~/.config/gspread/authorized_user.json` and paste the JSON as the value of `GOOGLE_SHEETS_CREDENTIALS` in your `.env`.

---

## Running the Agent

### 1. Expose your local server with ngrok

```bash
ngrok http 8000
```

Copy the forwarding URL (e.g., `https://4891-xxxx.ngrok-free.app`) and set `WEBHOOK_URL=https://4891-xxxx.ngrok-free.app/webhook` in your `.env`.

### 2. Start the webhook server

```bash
# Using uv
uv run uvicorn ai_call_agent.main:app --host 0.0.0.0 --port 8000 --reload

# Or via the package entry point
python -m ai_call_agent
```

The server starts at `http://0.0.0.0:8000`. Telnyx will POST all call events to `/webhook`.

---

## Making a Call

Use the dialer script to initiate an outbound call:

```bash
python -m ai_call_agent.dialer +16306341604
```

The number must be in **E.164 format** (country code + number, no spaces or dashes).

---

## Classifier

The classifier ([classifier.py](src/ai_call_agent/classifier.py)) processes raw ASR transcripts through a **9-layer pipeline** to produce a structured classification result.

**Output fields:**

| Field | Values |
|---|---|
| `result` | `YES`, `NO`, `UNCLEAR` |
| `confidence` | `HIGH`, `LOW` |
| `matched_rule` | Rule name (e.g., `q1_yes_domain_2`, `negation_override_5`) |

### Pipeline Layers

1. **Null/empty guard** — returns UNCLEAR if transcript is empty
2. **Raw UNCLEAR patterns** — detects hesitation, deflection, confusion before normalization
3. **Normalization** — 6-step pipeline:
   - Channel prefix strip (e.g., `"SPEAKER 1:"`)
   - Lowercase
   - Contraction expansion (`"I'm"` → `"I am"`, `"don't"` → `"do not"`)
   - Punctuation removal (preserves apostrophe-s for possessives)
   - Whitespace collapse
   - Filler word removal (`"uh"`, `"um"`, `"like"`, `"you know"`)
4. **ASR variant expansion** — corrects Deepgram misrecognitions:
   - `"uh-huh"` / `"mm-hmm"` → `"yes"`
   - `"uh-uh"` → `"no"`
   - Leading `"know"` → `"no"` (homophone correction)
5. **"I don't know" guard** — prevents homophone `"know"→"no"` misfires
6. **Double-negative handling** — `"not uninsured"` → YES; general double negatives → UNCLEAR
7. **Signal aggregation** — counts YES/NO hits across pattern categories:
   - Negation patterns (8 patterns)
   - Multi-word phrases (`"no problem"` → YES, `"absolutely not"` → NO)
   - Domain-specific patterns (Q1: insurance terms, carriers; Q2: car ownership language)
   - Primary YES/NO patterns
8. **Conflict resolution** — 11 priority rules (temporal negation, hypothetical framing, leading signal)
9. **No-match tiebreaker** — first 3 tokens used as leading signal; default UNCLEAR

### Domain Patterns

**Q1 (Insurance Status):** "insured", "coverage", "State Farm", "policy", "premium", "lapsed", "expired", "can't afford"

**Q2 (Car Ownership):** "my car", "registered in my name", "husband's car", "company car", "just borrow it", "primary driver", "we share it"

---

## Decision Logic

After both questions are classified, the system determines the call outcome:

| Q1 | Q2 | Action | Reason |
|---|---|---|---|
| YES | any | DISCARD | Caller is already insured |
| NO | NO | DISCARD | Caller does not own a car |
| NO | YES | TRANSFER | Qualified lead — uninsured and owns car |
| NO | YES (LOW confidence) | TRANSFER | Transferred but flagged for human review |
| UNCLEAR | any | REVIEW_QUEUE | Ambiguous Q1 response |
| any | UNCLEAR | REVIEW_QUEUE | Ambiguous Q2 response |
| any | any (other) | REVIEW_QUEUE | Unhandled state |

A **TRANSFER** issues a live call transfer to `TRANSFER_DESTINATION` via the Telnyx API before hanging up.

---

## Google Sheets Output

Each call appends one row with 15 columns:

| Column | Description |
|---|---|
| `timestamp` | ISO 8601 call end time |
| `call_id` | Telnyx call control ID |
| `from` | Caller's number |
| `to` | Recipient's number |
| `q1_transcript` | Raw ASR output for Question 1 |
| `q1_result` | YES / NO / UNCLEAR |
| `q1_confidence` | HIGH / LOW |
| `q1_matched_rule` | Classifier rule that fired |
| `q2_transcript` | Raw ASR output for Question 2 |
| `q2_result` | YES / NO / UNCLEAR |
| `q2_confidence` | HIGH / LOW |
| `q2_matched_rule` | Classifier rule that fired |
| `action` | TRANSFER / DISCARD / REVIEW_QUEUE / SKIPPED |
| `hangup_cause` | Telnyx reason (e.g., `timeout`, `user_busy`) |
| `flags` | Comma-separated review flags (e.g., `human_review`, `long_transcript`) |

Writes are async, append-only, and deduplicated per session by `call_id`.

---

## Observability

### Structured JSON Logging

Every classification emits a JSON log line containing:

```json
{
  "timestamp": "2026-04-09T14:32:01Z",
  "call_id": "v2:abc123...",
  "question": "q1",
  "transcript": "no I let it lapse last year",
  "result": "NO",
  "confidence": "HIGH",
  "matched_rule": "q1_no_domain_3",
  "flags": [],
  "action": "DISCARD",
  "processing_ms": 4
}
```

### Human Review Flags

Calls are flagged for human review under these conditions:

| Flag | Condition |
|---|---|
| `human_review` | `result == UNCLEAR` |
| `human_review` | `matched_rule == "contradiction"` |
| `human_review` | `confidence == LOW` and `action == TRANSFER` |
| `human_review` | `"deflection"` in `matched_rule` |
| `long_transcript` | Transcript word count > 80 |

### Alert Thresholds (per session)

| Metric | Threshold | Alert Message |
|---|---|---|
| Unclear rate | > 15% | Pattern coverage regression |
| Contradiction rate | > 5% | Callers hedging or script changed |

---

## Testing

The test suite covers 39 cases across two sections.

```bash
python -m pytest src/ai_call_agent/tests/test_classifier.py -v
```

**Section 1 — Specification Compliance (24 cases):**
- YES examples: `"yeah I'm covered"`, `"just renewed"`, `"uh-huh"`, `"yep"`
- NO examples: `"no I let it lapse"`, `"can't afford it"`, `"it expired"`, `"I just borrow it"`
- UNCLEAR examples: `"I think so but I'm not sure"`, empty string, ASR limitation scenarios

**Section 2 — Edge Cases (15 cases):**
- Normalization: channel prefix stripping, contraction expansion
- ASR variants: `"uh-huh"` → YES, `"uh-uh"` → NO, leading `"know"` → NO
- Multi-word phrases: `"no problem"` → YES, `"absolutely not"` → NO
- Q2 ambiguity: `"primary driver"` → YES LOW confidence
- Temporal negation: `"had but lapsed"` → UNCLEAR
- Hypothetical framing: `"if I had"` → UNCLEAR
- Double negation: `"not uninsured"` → YES
- `"I don't know"` guard → UNCLEAR