"""Apify Actor: public tenders in Spain (licitaciones) from the PLACSP open data feeds."""
from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from apify import Actor

from . import placsp

MADRID = ZoneInfo("Europe/Madrid")
USER_AGENT = "spain-public-tenders/1.0 (Apify Actor; open data reuse, Ley 37/2007)"
MAX_DAYS = 7
DEFAULT_MAX_PAGES = 40  # 500 entries per page
POLITE_DELAY_S = 0.3
STATE_STORE = "spain-public-tenders-state"

FetchBytes = Callable[[str], Awaitable[bytes | None]]
Emit = Callable[[dict], Awaitable[bool]]


def _norm(text: str | None) -> str:
    return placsp._plain(text or "").lower()


def _passes_filters(item: dict, inp: dict, now: datetime) -> bool:
    statuses = set(inp.get("statuses") or [])
    if statuses and item["status"] not in statuses:
        return False
    if inp.get("skipExpired", True) and item["status"] == "PUB" and item["submissionDeadline"]:
        try:
            if datetime.fromisoformat(item["submissionDeadline"]).date() < now.astimezone(MADRID).date():
                return False
        except ValueError:
            pass
    types = set(inp.get("contractTypes") or [])
    if types and item["contractType"] not in types:
        return False
    prefixes = [p.strip() for p in inp.get("cpvPrefixes") or [] if p.strip()]
    if prefixes and not any(c.startswith(p) for c in item["cpvCodes"] or [] for p in prefixes):
        return False
    places = [_norm(p) for p in inp.get("locations") or [] if p.strip()]
    if places:
        hay = _norm(" ".join(filter(None, [item["province"], item["region"], item["placeOfPerformance"], item["authorityCity"]])))
        if not any(p in hay for p in places):
            return False
    keywords = [_norm(k) for k in inp.get("keywords") or [] if k.strip()]
    if keywords:
        hay = _norm(f"{item['title']} {item['contractingAuthority']} {' '.join(item['authorityHierarchy'] or [])}")
        if not any(k in hay for k in keywords):
            return False
    amount = item["budgetWithoutTaxEur"] or item["estimatedValueEur"] or item["awardedAmountWithoutTaxEur"]
    lo, hi = inp.get("minBudget"), inp.get("maxBudget")
    if lo and (amount is None or amount < float(lo)):
        return False
    if hi and amount is not None and amount > float(hi):
        return False
    return True


OLD_HOST, NEW_HOST = "contrataciondelestado.es", "contrataciondelsectorpublico.gob.es"
STALE_AFTER = timedelta(hours=36)


def _parse_page(data: bytes, source: str, n: int, log):
    try:
        entries, nxt = placsp.parse_feed(data)
    except Exception as e:  # noqa: BLE001
        log(f"[{source}] page {n} is not a valid feed ({e}). It starts with: {data[:200]!r}")
        return None
    stamps = [u for u in (placsp.entry_updated(e) for e in entries) if u is not None]
    return entries, nxt, stamps


async def _freshest_head(source: str, fetch: FetchBytes, log):
    """The platform serves the feed on its current and its previous domain; use the more up-to-date copy."""
    best = None
    for url in (placsp.FEEDS[source], placsp.FEEDS[source].replace(NEW_HOST, OLD_HOST)):
        data = await fetch(url)
        page = _parse_page(data, source, 1, log) if data else None
        if not page or not page[2]:
            continue
        newest = max(page[2])
        log(f"[{source}] {url.split('/')[2]}: newest update {newest.astimezone(MADRID):%Y-%m-%d %H:%M} (Madrid)")
        if best is None or newest > best[0]:
            best = (newest, page)
    return best


async def read_source(source: str, fetch: FetchBytes, window, max_pages: int, now: datetime, log=print):
    """({entry id: (updated, latest version)}, newest update in the feed).

    `window(newest)` returns the (since, until) range of update times to keep, given the newest
    update the platform has published, so a feed that runs days late is still read correctly."""
    head = await _freshest_head(source, fetch, log)
    if head is None:
        log(f"[{source}] the feed could not be read")
        return {}, None
    newest, page = head
    if now - newest > STALE_AFTER:
        log(f"[{source}] note: the platform has not published updates since "
            f"{newest.astimezone(MADRID):%Y-%m-%d %H:%M}. Newer tenders will arrive when it catches up.")
    since, until = window(newest)
    latest, errors, pages = {}, 0, 1
    while True:
        entries, nxt, stamps = page
        if pages <= 3 or pages % 10 == 0:
            span = f"{min(stamps):%Y-%m-%d %H:%M} to {max(stamps):%Y-%m-%d %H:%M}" if stamps else "no dates"
            log(f"[{source}] page {pages}: {len(entries)} entries, updated {span}")
        for e in entries:
            upd = placsp.entry_updated(e)
            if upd is None or upd <= since or upd > until:
                continue
            try:
                item = placsp.parse_entry(e, source)
            except Exception as ex:  # noqa: BLE001
                errors += 1
                if errors <= 3:
                    log(f"[{source}] skipped an entry that could not be read: {ex!r}")
                continue
            if not item or not item["id"]:
                continue
            prev = latest.get(item["id"])
            if prev is None or upd > prev[0]:
                latest[item["id"]] = (upd, item)
        if stamps and max(stamps) <= since:
            break  # this page is entirely older than the window: so is every next one
        if not nxt or pages >= max_pages:
            if nxt:
                log(f"[{source}] stopped at the page limit ({max_pages}); raise 'maxPages' to go further back")
            break
        data = await fetch(nxt)
        page = _parse_page(data, source, pages + 1, log) if data else None
        if page is None:
            log(f"[{source}] could not read {nxt}")
            break
        pages += 1
    log(f"[{source}] {pages} pages read, {len(latest)} tenders in the period")
    return latest, newest


async def collect(inp: dict, fetch: FetchBytes, emit: Emit, now: datetime, log=print, state: dict | None = None) -> dict:
    """Returns stats; stats["state"] holds the new per-source cursors for 'new since my previous run'."""
    days = min(max(1, int(inp.get("lastDays") or 1)), MAX_DAYS)
    mode = inp.get("mode") or "new"
    state = dict(state or {})
    sources = [s for s in inp.get("sources") or list(placsp.FEEDS) if s in placsp.FEEDS]
    max_pages = int(inp.get("maxPages") or DEFAULT_MAX_PAGES)
    max_items = int(inp.get("maxItems") or 0)
    tenders: dict[str, tuple] = {}
    for src in sources:
        cursor = datetime.fromisoformat(state[src]) if mode == "new" and state.get(src) else None

        def window(newest, cursor=cursor):
            if cursor is not None:
                log(f"[{src}] new since the previous run: updates after {cursor.astimezone(MADRID):%Y-%m-%d %H:%M}")
                return cursor, newest
            log(f"[{src}] reading the last {days} day(s) of updates up to {newest.astimezone(MADRID):%Y-%m-%d %H:%M}")
            return newest - timedelta(days=days), newest

        found, newest = await read_source(src, fetch, window, max_pages, now, log)
        tenders.update(found)
        if newest is not None and (cursor is None or newest > cursor):
            state[src] = newest.isoformat()
    stats = {"tenders": len(tenders), "emitted": 0, "state": state}
    by_status: dict[str, int] = {}
    for _, item in tenders.values():
        by_status[item["status"] or "?"] = by_status.get(item["status"] or "?", 0) + 1
    log(f"Tenders in the period by status: {by_status}")
    for _, item in sorted(tenders.values(), key=lambda x: x[0], reverse=True):
        if not _passes_filters(item, inp, now):
            continue
        if not await emit(item):
            break
        stats["emitted"] += 1
        if max_items and stats["emitted"] >= max_items:
            break
    return stats


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        async with httpx.AsyncClient(timeout=90, follow_redirects=True, headers={"User-Agent": USER_AGENT, "Accept": "application/atom+xml,application/xml;q=0.9,*/*;q=0.8"}) as client:

            async def fetch(url: str) -> bytes | None:
                for attempt in range(4):
                    try:
                        r = await client.get(url)
                        await asyncio.sleep(POLITE_DELAY_S)
                        if r.status_code != 200:
                            Actor.log.warning(f"{url}: HTTP {r.status_code}, {r.headers.get('content-type', '')}, "
                                              f"starts with {r.content[:150]!r}")
                        if r.status_code in (403, 404):
                            return None
                        if r.status_code >= 500 or r.status_code == 429:
                            raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
                        r.raise_for_status()
                        return r.content
                    except httpx.HTTPError as e:
                        wait = 4 * (attempt + 1)
                        Actor.log.warning(f"{url} failed ({e}); retrying in {wait}s")
                        await asyncio.sleep(wait)
                if "contrataciondelsectorpublico.gob.es" in url:  # the platform's previous domain still serves the feeds
                    return await fetch(url.replace("contrataciondelsectorpublico.gob.es", "contrataciondelestado.es"))
                Actor.log.error(f"Giving up on {url}")
                return None

            async def emit(item: dict) -> bool:
                result = await Actor.push_data(item)
                if result is not None and getattr(result, "event_charge_limit_reached", False):
                    Actor.log.info("Reached the spending limit set for this run. Stopping.")
                    return False
                return True

            await Actor.set_status_message("Reading the public procurement platform…")
            store = await Actor.open_key_value_store(name=STATE_STORE)
            key = "cursor-" + (re.sub(r"[^A-Za-z0-9_-]", "-", str(inp.get("stateKey") or "default"))[:60] or "default")
            state = await store.get_value(key) or {}
            stats = await collect(inp, fetch, emit, datetime.now(timezone.utc), Actor.log.info, state)
            if (inp.get("mode") or "new") == "new":
                await store.set_value(key, stats["state"])
            msg = f"Done: {stats['emitted']} tenders match your filters ({stats['tenders']} updated in the period)."
            Actor.log.info(msg)
            await Actor.set_status_message(msg, is_terminal=True)
