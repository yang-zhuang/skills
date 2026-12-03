"""Shared constants. No machine-specific absolute paths live here."""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent

API_ENDPOINT = "https://export.arxiv.org/api/query"
USER_AGENT = "arxiv-paper-search/1.0 (local research tool)"

DEFAULT_OUTPUT_DIR = PACKAGE_ROOT / "output"
DEFAULT_LEDGER_NAME = "ledger.csv"
DEFAULT_PAGE_SIZE = 100
DEFAULT_RATE_LIMIT_SECONDS = 3.0
DEFAULT_TIMEOUT_SECONDS = 60

# Official manual: one request may return at most 30000, but must be
# sliced into chunks of at most 2000. We stay well below that on purpose.
MAX_SLICE = 2000
