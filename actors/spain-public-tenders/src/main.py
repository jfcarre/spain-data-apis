"""Apify Actor: public tenders in Spain (licitaciones) from the PLACSP open data feeds."""
from __future__ import annotations

import asyncio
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


async def read_source(source: str, fetch: FetchBytes, since: datetime, until: datetime, max_pages: int, log=print) -> dict[str, tuple]:
    """{entry id: (updated, latest version)} for every tender updated in [since, until)."""
    url, pages, latest, errors = placsp.FEEDS[source], 0, {}, [0]
    while url and pages < max_pages:
        data = await fetch(url)
        if not data:
            log(f"[{source}] could not read {url}")
            break
        try:
            entries, nxt = placsp.parse_feed(data)
        except Exception as e:  # noqa: BLE001
            log(f"[{source}] page {pages + 1} is not a valid feed ({e}). It starts with: {data[:200]!r}")
            break
        pages += 1
        stamps = [u for u in (placsp.entry_updated(e) for e in entries) if u is not None]
        if pages <= 3 or pages % 10 == 0:
            span = f"{min(stamps):%Y-%m-%d %H:%M} to {max(stamps):%Y-%m-%d %H:%M}" if stamps else "no dates"
            log(f"[{source}] page {pages}: {len(entries)} entries, updated {span}")
        newest_on_page = max(stamps) if stamps else None
        for e in entries:
            upd = placsp.entry_updated(e)
            if upd is None or upd < since or upd >= until:
                continue
            try:
                item = placsp.parse_entry(e, source)
            except Exception as ex:  # noqa: BLE001
                errors[0] += 1
                if errors[0] <= 3:
                    log(f"[{source}] skipped an entry that could not be read: {ex!r}")
                continue
            if not item or not item["id"]:
                continue
            prev = latest.get(item["id"])
            if prev is None or upd > prev[0]:
                latest[item["id"]] = (upd, item)
        if newest_on_page is not None and newest_on_page < since:
            break  # this page is entirely older than the window: so is every next one
        url = nxt
    log(f"[{source}] {pages} pages read, {len(latest)} tenders updated in the period")
    if pages >= max_pages and url:
        log(f"[{source}] stopped at the page limit ({max_pages}); raise 'maxPages' to go further back")
    return latest


async def collect(inp: dict, fetch: FetchBytes, emit: Emit, now: datetime, log=print) -> dict:
    days = min(max(1, int(inp.get("lastDays") or 1)), MAX_DAYS)
    midnight = datetime.combine(now.astimezone(MADRID).date(), datetime.min.time(), tzinfo=MADRID)
    since = midnight - timedelta(days=days)
    until = now if inp.get("includeToday") else midnight
    log(f"Tenders updated from {since:%Y-%m-%d %H:%M} to {until.astimezone(MADRID):%Y-%m-%d %H:%M} (Madrid time)")
    sources = [s for s in inp.get("sources") or list(placsp.FEEDS) if s in placsp.FEEDS]
    max_pages = int(inp.get("maxPages") or DEFAULT_MAX_PAGES)
    max_items = int(inp.get("maxItems") or 0)
    tenders: dict[str, tuple] = {}
    for src in sources:
        tenders.update(await read_source(src, fetch, since, until, max_pages, log))
    stats = {"tenders": len(tenders), "emitted": 0}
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
            stats = await collect(inp, fetch, emit, datetime.now(timezone.utc), Actor.log.info)
            msg = f"Done: {stats['emitted']} tenders match your filters ({stats['tenders']} updated in the period)."
            Actor.log.info(msg)
            await Actor.set_status_message(msg, is_terminal=True)
