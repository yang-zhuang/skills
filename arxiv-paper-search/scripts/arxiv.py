"""arXiv API query building and Atom parsing.

Deterministic logic only: no network calls, no CLI. Both search_arxiv.py
and tests import from here. feedparser is used when available; a small
xml.etree fallback keeps the scripts runnable without installing it.
"""

from __future__ import annotations

import calendar
import html
import re
from datetime import datetime, timedelta, timezone

from _config import API_ENDPOINT, MAX_SLICE

_ARXIV_ID_RE = re.compile(r"^(.*?)(v\d+)?$")
_FIELD_RE = re.compile(r"^(ti|au|abs|co|jr|cat|rn|id|all):", re.IGNORECASE)

VALID_FIELDS = ("ti", "au", "abs", "co", "jr", "cat", "rn", "id", "all")
VALID_SORT_BY = ("relevance", "lastUpdatedDate", "submittedDate")
VALID_SORT_ORDER = ("ascending", "descending")


class RateLimiter:
    """Simple monotonic-clock delay between outgoing requests."""

    def __init__(self, delay: float = 3.0):
        self.delay = max(0.0, float(delay))
        self._last = 0.0

    def wait(self) -> None:
        if self.delay <= 0:
            return
        now = datetime.now().timestamp()
        gap = self.delay - (now - self._last)
        if gap > 0:
            import time

            time.sleep(gap)
        self._last = datetime.now().timestamp()


def split_list(value) -> list[str]:
    """Accept 'a,b,c', a list, or None; return a clean list of strings."""
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def keyword_variants(term: str) -> list[str]:
    """Expand a hyphenated term into hyphen and space spellings.

    arXiv papers write the same phrase both ways, e.g. 'self-improvement'
    and 'self improvement'. Searching only one spelling misses the other.
    """
    term = str(term).strip()
    if not term:
        return []
    variants = [term]
    if "-" in term:
        spaced = re.sub(r"\s*-\s*", " ", term)
        spaced = re.sub(r"\s+", " ", spaced).strip()
        if spaced and spaced not in variants:
            variants.append(spaced)
    return variants


def normalize_arxiv_id(raw: str) -> str:
    """Drop a trailing version suffix so v1/v2 of one paper dedupe together."""
    if not raw:
        return ""
    return re.sub(r"v\d+$", "", str(raw).strip())


def _quote_term(term: str) -> str:
    """Quote multi-word terms as an exact phrase; leave single words bare."""
    term = str(term).strip()
    if not term:
        return ""
    if any(ch.isspace() for ch in term):
        return '"{}"'.format(term.replace('"', ""))
    return term.replace('"', "")


def _field_term(field: str, term: str) -> str:
    field = field.lower()
    if field not in VALID_FIELDS:
        raise ValueError("unknown arXiv field prefix: {}".format(field))
    quoted = _quote_term(term)
    if not quoted:
        raise ValueError("empty search term for field {}".format(field))
    return "{}:{}".format(field, quoted)


def parse_date_range(value: str) -> tuple[str, str]:
    """Return 12-digit arXiv bounds for 2025 / 2024-2025 / 2025-03 / 2025-03-2025-06."""
    text = str(value).strip()
    match = re.fullmatch(r"(\d{4})(?:-(\d{2}))?(?:-(\d{4})(?:-(\d{2}))?)?", text)
    if not match:
        raise ValueError(
            "date must be 2025 / 2024-2025 / 2025-03 / 2025-03-2025-06, got: {}".format(text)
        )
    y1, m1, y2, m2 = match.group(1), match.group(2), match.group(3), match.group(4)
    start_y, start_m = int(y1), int(m1 or 1)
    end_y, end_m = int(y2 or y1), int(m2 or m1 or 12)
    if not (1 <= start_m <= 12 and 1 <= end_m <= 12):
        raise ValueError("month out of range: {}".format(text))
    last_day = calendar.monthrange(end_y, end_m)[1]
    return (
        "{}{:02d}010000".format(start_y, start_m),
        "{}{:02d}{:02d}2359".format(end_y, end_m, last_day),
    )


def parse_days(days: int) -> tuple[str, str]:
    """Return bounds covering the last N days, in UTC, 12-digit format."""
    days = int(days)
    if days <= 0:
        raise ValueError("--days must be a positive integer")
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    end = now + timedelta(days=1)
    return start.strftime("%Y%m%d%H%M"), end.strftime("%Y%m%d%H%M")


def build_search_query(
    categories=None,
    keywords=None,
    any_keywords=None,
    title=None,
    authors=None,
    exclude=None,
    date=None,
    days=None,
) -> str:
    """Build a query string following the official arXiv search syntax."""
    parts: list[str] = []

    cats = split_list(categories)
    if cats:
        parts.append("(" + " OR ".join(_field_term("cat", c) for c in cats) + ")")

    if date:
        start, end = parse_date_range(date)
        parts.append("submittedDate:[{} TO {}]".format(start, end))
    elif days is not None:
        start, end = parse_days(days)
        parts.append("submittedDate:[{} TO {}]".format(start, end))

    def term_clause(term: str) -> str:
        """One term in ti/abs, OR-ing all spelling variants of that term."""
        return "(" + " OR ".join(
            "({} OR {})".format(_field_term("ti", v), _field_term("abs", v))
            for v in keyword_variants(term)
        ) + ")"

    all_keywords = split_list(keywords)
    if all_keywords:
        kw_parts = [term_clause(kw) for kw in all_keywords]
        parts.append("(" + " AND ".join(kw_parts) + ")")

    any_kw = split_list(any_keywords)
    if any_kw:
        parts.append("(" + " OR ".join(term_clause(kw) for kw in any_kw) + ")")

    if title:
        parts.append(_field_term("ti", title))

    au_list = split_list(authors)
    if au_list:
        parts.append("(" + " OR ".join(_field_term("au", a) for a in au_list) + ")")

    if not parts:
        raise ValueError("at least one search condition is required")

    query = " AND ".join("({})".format(part) for part in parts)

    excludes = split_list(exclude)
    if excludes:
        query += " ANDNOT ({})".format(
            " OR ".join(_field_term("all", item) for item in excludes)
        )
    return query


def build_params(
    query: str,
    start: int,
    max_results: int,
    sort_by: str = "submittedDate",
    sort_order: str = "descending",
    id_list: str = "",
) -> dict:
    """Build API params. Do NOT pre-encode: requests encodes once."""
    if sort_by not in VALID_SORT_BY:
        raise ValueError("sortBy must be one of {}".format(VALID_SORT_BY))
    if sort_order not in VALID_SORT_ORDER:
        raise ValueError("sortOrder must be one of {}".format(VALID_SORT_ORDER))
    if max_results < 1 or max_results > MAX_SLICE:
        raise ValueError("max_results must be between 1 and {}".format(MAX_SLICE))
    params = {
        "start": int(start),
        "max_results": int(max_results),
        "sortBy": sort_by,
        "sortOrder": sort_order,
    }
    if query:
        params["search_query"] = query
    if id_list:
        params["id_list"] = id_list
    return params


def _published_from_raw(raw: str, parsed=None) -> tuple[str, int]:
    if parsed is not None:
        year = int(getattr(parsed, "tm_year", 0) or 0)
        return (raw or "", year)
    if not raw:
        return ("", 0)
    try:
        from dateutil import parser as date_parser

        dt = date_parser.parse(raw)
        return (dt.isoformat(), dt.year)
    except Exception:
        return (raw, 0)


def _parse_with_feedparser(content: bytes) -> list[dict]:
    import feedparser

    feed = feedparser.parse(content)
    papers = []
    for entry in feed.entries:
        raw_id = str(entry.get("id", "")).rsplit("/", 1)[-1]
        if not raw_id or "/abs/" not in str(entry.get("id", "")):
            continue
        pdf_url = ""
        for link in entry.get("links", []):
            if link.get("type") == "application/pdf":
                pdf_url = link.get("href", "")
                break
        if not pdf_url:
            pdf_url = "https://arxiv.org/pdf/{}.pdf".format(raw_id)
        published, year = _published_from_raw(
            str(entry.get("published", "")), entry.get("published_parsed")
        )
        papers.append(
            {
                "arxiv_id": normalize_arxiv_id(raw_id),
                "arxiv_id_raw": raw_id,
                "title": re.sub(r"\s+", " ", html.unescape(entry.get("title", ""))).strip(),
                "abstract": re.sub(r"\s+", " ", html.unescape(entry.get("summary", ""))).strip(),
                "authors": [
                    a.get("name", "").strip()
                    for a in entry.get("authors", [])
                    if a.get("name", "").strip()
                ],
                "category": str(entry.get("category", "") or ""),
                "published": published,
                "year": year,
                "pdf_url": pdf_url,
            }
        )
    return papers


def _parse_with_elementtree(content: bytes) -> list[dict]:
    from xml.etree import ElementTree as ET

    ns = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(content)
    papers = []
    for entry in root.findall("a:entry", ns):
        id_text = (entry.findtext("a:id", "", ns) or "").strip()
        if "/abs/" not in id_text:
            continue
        raw_id = id_text.rsplit("/", 1)[-1]
        pdf_url = ""
        for link in entry.findall("a:link", ns):
            if link.get("type") == "application/pdf":
                pdf_url = link.get("href", "")
                break
        if not pdf_url:
            pdf_url = "https://arxiv.org/pdf/{}.pdf".format(raw_id)
        published, year = _published_from_raw(entry.findtext("a:published", "", ns) or "")
        category_node = entry.find("a:category", ns)
        category = category_node.get("term", "") if category_node is not None else ""
        papers.append(
            {
                "arxiv_id": normalize_arxiv_id(raw_id),
                "arxiv_id_raw": raw_id,
                "title": re.sub(r"\s+", " ", html.unescape(entry.findtext("a:title", "", ns) or "")).strip(),
                "abstract": re.sub(r"\s+", " ", html.unescape(entry.findtext("a:summary", "", ns) or "")).strip(),
                "authors": [
                    (author.findtext("a:name", "", ns) or "").strip()
                    for author in entry.findall("a:author", ns)
                    if (author.findtext("a:name", "", ns) or "").strip()
                ],
                "category": category,
                "published": published,
                "year": year,
                "pdf_url": pdf_url,
            }
        )
    return papers


def parse_feed(content: bytes) -> list[dict]:
    """Parse an Atom feed; prefer feedparser, fall back to stdlib XML."""
    try:
        return _parse_with_feedparser(content)
    except ImportError:
        return _parse_with_elementtree(content)
