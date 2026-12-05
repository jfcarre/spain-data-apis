"""Apify Actor: insolvency proceedings (concursos de acreedores) of Spanish companies, from the BOE."""
from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from apify import Actor

from . import concursos
from .common import norm

MADRID = ZoneInfo("Europe/Madrid")
USER_AGENT = "spain-insolvencies/1.0 (Apify Actor; open data reuse, Ley 37/2007)"
MAX_RANGE_DAYS = 366
CONCURRENCY = 4
POLITE_DELAY_S = 0.25

FetchText = Callable[[str, bool], Awaitable[str | None]]
Emit = Callable[[dict], Awaitable[bool]]


def _parse_day(value: str | None) -> date | None:
    return date.fromisoformat(str(value)[:10]) if value else None


def _passes_filters(item: dict, inp: dict) -> bool:
    types = set(inp.get("eventTypes") or [])
    if types and item["eventType"] not in types:
        return False
    cities = [norm(c) for c in inp.get("courtCities") or [] if c.strip()]
    if cities and not any(c in norm(item["courtCity"] or "") for c in cities):
        return False
    keywords = [norm(k) for k in inp.get("keywords") or [] if k.strip()]
    if keywords and not any(k in norm(item["companyName"] or "") for k in keywords):
        return False
    return True


async def days_to_process(inp: dict, fetch_text: FetchText, today: date, log=print) -> list[tuple[date, list[dict]]]:
    start, end = _parse_day(inp.get("dateFrom")), _parse_day(inp.get("dateTo"))
    out: list[tuple[date, list[dict]]] = []

    async def items_for(day: date) -> list[dict]:
        if day.weekday() == 6:  # the BOE is not published on Sundays
            return []
        return concursos.parse_sumario(await fetch_text(concursos.SUMARIO_URL.format(day), True) or "")

    if start:
        end = min(end or today, today)
        if (end - start).days > MAX_RANGE_DAYS:
            raise ValueError(f"The date range is limited to {MAX_RANGE_DAYS} days.")
        day = start
        while day <= end:
            items = await items_for(day)
            if items:
                out.append((day, items))
            day += timedelta(days=1)
        return out
    wanted = max(1, int(inp.get("lastBulletins") or 1))
    day, looked = today, 0
    while len(out) < wanted and looked < wanted * 2 + 10:
        items = await items_for(day)
        if items:
            out.append((day, items))
        day -= timedelta(days=1)
        looked += 1
    return sorted(out, key=lambda x: x[0])


async def collect(inp: dict, fetch_text: FetchText, emit: Emit, today: date, log=print) -> dict:
    days = await days_to_process(inp, fetch_text, today, log)
    max_items = int(inp.get("maxItems") or 0)
    stats = {"bulletins": len(days), "edicts": 0, "insolvencyEdicts": 0, "emitted": 0}
    if not days:
        log("No BOE was published in the requested period.")
        return stats
    sem = asyncio.Semaphore(CONCURRENCY)
    seen: set[str] = set()

    async def work(item: dict, day: date) -> list[dict]:
        async with sem:
            page = await fetch_text(concursos.TXT_URL.format(item["id"]), False)
        if not page:
            return []
        return concursos.parse_edict(concursos.edict_text(page), item["id"], day, item["title"])

    for day, items in days:
        cands = concursos.candidate_items(items)
        log(f"{day}: {len(items)} items in the BOE, {len(cands)} judicial edicts to read")
        if not cands:
            depts = Counter(it["department"] for it in items)
            log(f"No judicial section found. Departments seen: {dict(depts.most_common(12))}")
            continue
        results = await asyncio.gather(*(work(it, day) for it in cands))
        stats["edicts"] += len(cands)
        for rows in results:
            if rows:
                stats["insolvencyEdicts"] += 1
            for row in rows:
                if row["id"] in seen or not _passes_filters(row, inp):
                    continue
                seen.add(row["id"])
                if not await emit(row):
                    return stats
                stats["emitted"] += 1
                if max_items and stats["emitted"] >= max_items:
                    return stats
    return stats


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        async with httpx.AsyncClient(timeout=40, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:

            async def fetch_text(url: str, accept_json: bool) -> str | None:
                headers = {"Accept": "application/json"} if accept_json else {}
                for attempt in range(4):
                    try:
                        r = await client.get(url, headers=headers)
                        await asyncio.sleep(POLITE_DELAY_S)
                        if r.status_code == 404:
                            return None
                        if r.status_code >= 500 or r.status_code == 429:
                            raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
                        r.raise_for_status()
                        return r.text
                    except httpx.HTTPError as e:
                        wait = 3 * (attempt + 1)
                        Actor.log.warning(f"{url} failed ({e}); retrying in {wait}s")
                        await asyncio.sleep(wait)
                Actor.log.error(f"Giving up on {url}")
                return None

            async def emit(item: dict) -> bool:
                result = await Actor.push_data(item)
                if result is not None and getattr(result, "event_charge_limit_reached", False):
                    Actor.log.info("Reached the spending limit set for this run. Stopping.")
                    return False
                return True

            await Actor.set_status_message("Reading the BOE…")
            stats = await collect(inp, fetch_text, emit, datetime.now(MADRID).date(), Actor.log.info)
            msg = (f"Done: {stats['emitted']} companies in insolvency edicts "
                   f"({stats['insolvencyEdicts']} of {stats['edicts']} judicial edicts, {stats['bulletins']} bulletins).")
            Actor.log.info(msg)
            await Actor.set_status_message(msg, is_terminal=True)
