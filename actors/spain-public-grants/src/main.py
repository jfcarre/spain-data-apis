"""Apify Actor: calls for public grants in Spain (subvenciones) from the BDNS."""
from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from apify import Actor

from . import bdns

MADRID = ZoneInfo("Europe/Madrid")
USER_AGENT = "spain-public-grants/1.0 (Apify Actor; open data reuse, Ley 37/2007)"
STATE_STORE = "spain-public-grants-state"
PAGE_SIZE = 50
MAX_DAYS = 31
DEFAULT_MAX_PAGES = 100
CONCURRENCY = 4
BATCH = 20
POLITE_DELAY_S = 0.25

FetchJson = Callable[[str, dict], Awaitable[dict | None]]
Emit = Callable[[dict], Awaitable[bool]]


def _pre_filter(row: dict, inp: dict) -> bool:
    """Checks that only need the search result, to avoid fetching details for nothing."""
    admins = set(inp.get("administrations") or [])
    if admins and bdns.administration(row.get("nivel1")) not in admins:
        return False
    if inp.get("nextGenerationEUOnly") and not row.get("mrr"):
        return False
    return True


def _passes_filters(item: dict, inp: dict) -> bool:
    if inp.get("excludeDirectGrants") and bdns.plain(item["callType"]).startswith("concesion directa"):
        return False  # earmarked for a named beneficiary: nobody else can apply
    if inp.get("onlyOpen") and not item["applicationsOpen"]:
        return False
    cats = set(inp.get("beneficiaryCategories") or [])
    if cats and not cats & set(item["beneficiaryCategories"] or []):
        return False
    places = [bdns.plain(p) for p in inp.get("locations") or [] if p.strip()]
    if places:
        regions = item["regions"] or []
        nationwide = any(re.match(r"^ES\s*-", r) for r in regions) or item["administration"] == "state" and not regions
        hay = bdns.plain(" ".join(regions + [item["grantingAdministration"] or "", item["grantingBody"] or ""]))
        if not (any(p in hay for p in places) or (nationwide and inp.get("includeNationwide", True))):
            return False
    keywords = [bdns.plain(k) for k in inp.get("keywords") or [] if k.strip()]
    if keywords:
        hay = bdns.plain(" ".join(str(item[k] or "") for k in ("title", "titleCoOfficial", "purpose", "regulatoryBases", "grantingBody")))
        if not any(k in hay for k in keywords):
            return False
    wanted = [c.strip().upper() for c in inp.get("sectorCodes") or [] if c.strip()]
    if wanted:
        sections = set(item["sectorSections"] or [])
        raw = [c.upper() for c in item["sectorCodes"] or []]
        if not any((w in sections) if re.fullmatch(r"[A-V]", w) else any(r.startswith(w) for r in raw) for w in wanted):
            return False
    lo = inp.get("minBudget")
    if lo and (item["budgetEur"] is None or item["budgetEur"] < float(lo)):
        return False
    return True


async def search(fetch: FetchJson, date_from: str, date_to: str, max_pages: int, log) -> list[dict]:
    rows, page = [], 0
    while page < max_pages:
        data = await fetch(bdns.SEARCH_URL, bdns.search_params(page, PAGE_SIZE, date_from, date_to))
        if not data:
            log(f"Search page {page} could not be read")
            break
        content = data.get("content") or []
        rows.extend(r for r in content if isinstance(r, dict))
        if page == 0:
            log(f"{data.get('totalElements', len(content))} calls registered from {date_from} to {date_to}")
        if data.get("last", True) or not content:
            break
        page += 1
    if page >= max_pages:
        log(f"Stopped at the page limit ({max_pages} pages of {PAGE_SIZE}); raise 'maxPages' to read more")
    return rows


async def collect(inp: dict, fetch: FetchJson, emit: Emit, now: datetime, log=print, state: dict | None = None) -> dict:
    mode = inp.get("mode") or "new"
    days = min(max(1, int(inp.get("lastDays") or 1)), MAX_DAYS)
    today = now.astimezone(MADRID).date()
    cursor = state if mode == "new" and state and state.get("date") else None
    date_from = cursor["date"] if cursor else (today - timedelta(days=days)).isoformat()
    seen_on_cursor_day = set(map(str, cursor.get("ids", []))) if cursor else set()
    if cursor:
        log(f"New since the previous run: calls registered from {date_from} not yet delivered")
    rows = await search(fetch, date_from, today.isoformat(), int(inp.get("maxPages") or DEFAULT_MAX_PAGES), log)

    unique = {}
    for r in rows:
        key = str(r.get("numeroConvocatoria") or r.get("id"))
        if not key or (cursor and r.get("fechaRecepcion") == cursor["date"] and key in seen_on_cursor_day):
            continue
        if (r.get("fechaRecepcion") or "") < date_from:
            continue
        unique[key] = r
    ordered = sorted(unique.items(), key=lambda kv: (kv[1].get("fechaRecepcion") or "", kv[1].get("id") or 0),
                     reverse=(mode != "new"))  # oldest first for 'new', so a stopped run resumes where it stopped
    max_items = int(inp.get("maxItems") or 0)
    stats = {"calls": len(ordered), "emitted": 0}
    last_date, last_ids = (cursor["date"], set(seen_on_cursor_day)) if cursor else (None, set())
    sem = asyncio.Semaphore(CONCURRENCY)

    async def detail(key: str) -> dict | None:
        async with sem:
            return await fetch(bdns.DETAIL_URL, {"vpd": "GE", "numConv": key})

    stop = False
    for i in range(0, len(ordered), BATCH):
        batch = ordered[i:i + BATCH]
        wanted = [(k, r) for k, r in batch if _pre_filter(r, inp)]
        details = dict(zip([k for k, _ in wanted], await asyncio.gather(*(detail(k) for k, _ in wanted))))
        for key, row in batch:
            d = details.get(key)
            if d:
                item = bdns.parse_detail(d)
                if _passes_filters(item, inp):
                    if not await emit(item):
                        stop = True
                        break
                    stats["emitted"] += 1
            elif key in details:
                log(f"Call {key}: detail could not be read")
            day = row.get("fechaRecepcion")
            if day != last_date:
                last_date, last_ids = day, set()
            last_ids.add(key)
            if max_items and stats["emitted"] >= max_items:
                stop = True
                break
        if stop:
            break
    if mode == "new" and last_date:
        stats["state"] = {"date": last_date, "ids": sorted(last_ids)}
    else:
        stats["state"] = state or {}
    return stats


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        async with httpx.AsyncClient(timeout=60, follow_redirects=True,
                                     headers={"User-Agent": USER_AGENT, "Accept": "application/json"}) as client:

            async def fetch(url: str, params: dict) -> dict | None:
                for attempt in range(4):
                    try:
                        r = await client.get(url, params=params)
                        await asyncio.sleep(POLITE_DELAY_S)
                        if r.status_code == 200:
                            return r.json()
                        Actor.log.warning(f"{url} {params}: HTTP {r.status_code}, starts with {r.content[:150]!r}")
                        if r.status_code in (400, 403, 404):
                            return None
                    except (httpx.HTTPError, ValueError) as e:
                        Actor.log.warning(f"{url} failed ({e!r})")
                    await asyncio.sleep(3 * (attempt + 1))
                return None

            async def emit(item: dict) -> bool:
                result = await Actor.push_data(item)
                if result is not None and getattr(result, "event_charge_limit_reached", False):
                    Actor.log.info("Reached the spending limit set for this run. Stopping.")
                    return False
                return True

            await Actor.set_status_message("Reading the national grants database…")
            store = await Actor.open_key_value_store(name=STATE_STORE)
            key = "cursor-" + (re.sub(r"[^A-Za-z0-9_-]", "-", str(inp.get("stateKey") or "default"))[:60] or "default")
            state = await store.get_value(key) or {}
            stats = await collect(inp, fetch, emit, datetime.now(timezone.utc), Actor.log.info, state)
            if (inp.get("mode") or "new") == "new" and stats.get("state"):
                await store.set_value(key, stats["state"])
            msg = f"Done: {stats['emitted']} calls for grants match your filters ({stats['calls']} read)."
            Actor.log.info(msg)
            await Actor.set_status_message(msg, is_terminal=True)
