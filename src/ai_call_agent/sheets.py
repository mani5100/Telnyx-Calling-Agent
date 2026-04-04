"""Google Sheets integration — client singleton and header initialization."""

from __future__ import annotations

import json
import logging
import os

import gspread_asyncio
from google.oauth2.service_account import Credentials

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
    """Load service account credentials from GOOGLE_SHEETS_CREDENTIALS env var."""
    creds_dict = json.loads(os.environ["GOOGLE_SHEETS_CREDENTIALS"])
    return Credentials.from_service_account_info(creds_dict, scopes=SCOPES)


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
