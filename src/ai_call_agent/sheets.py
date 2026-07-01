"""Google Sheets integration — client singleton and header initialization."""

from __future__ import annotations

import json
import logging
import os

import gspread_asyncio
from google.oauth2.credentials import Credentials

from ai_call_agent.observability import record_sheets_attempt, record_sheets_failure

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

SHEET_HEADERS = [
    "timestamp",
    "call_id",
    "from",
    "to",
    "q1_transcript",
    "q1_result",
    "q1_confidence",
    "q1_matched_rule",
    "q2_transcript",
    "q2_result",
    "q2_confidence",
    "q2_matched_rule",
    "action",
    "hangup_cause",
    "flags",
]


def _get_credentials() -> Credentials:
    """Load OAuth2 user credentials from GOOGLE_SHEETS_CREDENTIALS env var.

    The env var must contain the authorized user JSON produced by running
    `gspread.oauth()` locally once (see .env.example for format).
    """
    creds_dict = json.loads(os.environ["GOOGLE_SHEETS_CREDENTIALS"])
    return Credentials.from_authorized_user_info(creds_dict, scopes=SCOPES)


# Single AsyncioGspreadClientManager for the entire application lifetime (C12)
agcm = gspread_asyncio.AsyncioGspreadClientManager(_get_credentials)


async def ensure_header_row() -> None:
    """Write SHEET_HEADERS to row 1 if the sheet is empty.

    If row 1 is non-empty and does not match SHEET_HEADERS, log a WARNING
    and continue — do not abort (C21).
    """
    try:
        agc = await agcm.authorize()
        sh = await agc.open_by_key(os.environ["GOOGLE_SHEET_ID"])
        ws = await sh.get_worksheet(0)  # first tab, index 0 (C20)
        existing = await ws.row_values(1)
        if not existing:
            await ws.insert_row(SHEET_HEADERS, index=1)
            logger.info("Google Sheet header row created")
        elif existing != SHEET_HEADERS:
            logger.warning(
                "Google Sheet header mismatch — expected %s, got %s",
                SHEET_HEADERS,
                existing,
            )
        else:
            logger.info("Google Sheet header row OK")
    except Exception as exc:
        logger.error("ensure_header_row failed: %s", exc)


# In-memory deduplication set — keyed by call_id (C14)
_written_call_ids: set[str] = set()


async def write_call_row(row: list) -> None:
    """Append a 15-element row to the first worksheet tab.

    Deduplicates by call_id (row[1]). Suppresses all exceptions and
    falls back to structured ERROR log — never propagates (C15).
    """
    call_id = row[1] if len(row) > 1 else ""
    if call_id in _written_call_ids:
        logger.warning("SHEETS_DUPLICATE suppressed call_id=%s", call_id)
        return

    record_sheets_attempt()

    try:
        agc = await agcm.authorize()
        sh = await agc.open_by_key(os.environ["GOOGLE_SHEET_ID"])
        ws = await sh.get_worksheet(0)
        await ws.append_row(
            row,
            value_input_option="USER_ENTERED",
            insert_data_option="INSERT_ROWS",
        )
        _written_call_ids.add(call_id)
        logger.info("SHEETS_WRITE_OK call_id=%s", call_id)
    except Exception as exc:
        record_sheets_failure()
        # Attempt to extract HTTP status for non-retryable errors
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (400, 401, 403, 404):
            logger.error(
                "SHEETS_WRITE_FAILED non-retryable HTTP %s call_id=%s error=%s",
                status,
                call_id,
                exc,
            )
        else:
            logger.error(
                "SHEETS_WRITE_FAILED row=%s error=%s",
                __import__("json").dumps([str(v) for v in row]),
                exc,
            )
