"""Apify Actor: insolvency proceedings (concursos de acreedores) of Spanish companies, from the BORME (Sección A)."""
from __future__ import annotations

import asyncio
import io
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from apify import Actor

from . import borme, concursal

MADRID = ZoneInfo("Europe/Madrid")
USER_AGENT = "spain-insolvencies/1.1 (Apify Actor; open data reuse, Ley 37/2007)"
MAX_RANGE_DAYS = 366
CONCURRENCY = 4
POLITE_DELAY_S = 0.25

PROVINCE_ALIASES = {
    "alava": "araba", "vitoria": "araba", "baleares": "illes balears", "islas baleares": "illes balears",
    "mallorca": "illes balears", "la coruna": "a coruna", "coruna": "a coruna", "vizcaya": "bizkaia",
    "bilbao": "bizkaia", "guipuzcoa": "gipuzkoa", "gerona": "girona", "lerida": "lleida",
    "orense": "ourense", "las palmas de gran canaria": "las palmas", "tenerife": "santa cruz de tenerife",
    "la rioja": "rioja", "navarra": "navarra",
}

FetchText = Callable[[str, bool], Awaitable[str | None]]
FetchBytes = Callable[[str], Awaitable[bytes | None]]
Emit = Callable[[dict], Awaitable[bool]]


# ---------------------------------------------------------------- input helpers

def _parse_day(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])


def _province_matchers(values: list[str] | None) -> list[str]:
    out = []
    for v in values or []:
        n = borme.norm(v)
        if n:
            out.append(PROVINCE_ALIASES.get(n, n))
    return out


def _province_selected(title: str, matchers: list[str]) -> bool:
    if not matchers:
        return True
    t = borme.norm(title)
    return any(m in t for m in matchers)


def _passes_filters(item: dict, inp: dict) -> bool:
    types = set(inp.get("eventTypes") or [])
    if types and item["eventType"] not in types:
        return False
    keywords = [borme.norm(k) for k in inp.get("keywords") or [] if k.strip()]
    if keywords and not any(k in borme.norm(item["companyName"]) for k in keywords):
        return False
    cities = [borme.norm(c) for c in inp.get("courtCities") or [] if c.strip()]
    if cities and not any(c in borme.norm(item["courtCity"] or "") for c in cities):
        return False
    max_age = int(inp.get("maxResolutionAgeDays") or 0)
    if max_age and item["resolutionDate"]:
        published = date.fromisoformat(item["bormePublicationDate"])
        if (published - date.fromisoformat(item["resolutionDate"])).days > max_age:
            return False
    return True


# ---------------------------------------------------------------- core (platform independent)

async def days_to_process(inp: dict, fetch_text: FetchText, today: date) -> list[tuple[date, list[tuple[str, str]]]]:
    """Return [(publication day, [(doc id, province)])] for the requested period."""
    start, end = _parse_day(inp.get("dateFrom")), _parse_day(inp.get("dateTo"))
    out: list[tuple[date, list[tuple[str, str]]]] = []
    if start:
        end = min(end or today, today)
        if (end - start).days > MAX_RANGE_DAYS:
            raise ValueError(f"The date range is limited to {MAX_RANGE_DAYS} days.")
        day = start
        while day <= end:
            if day.weekday() < 5:  # the BORME is not published at weekends
                docs = borme.parse_sumario(await fetch_text(borme.SUMARIO_URL.format(day), True) or "")
                if docs:
                    out.append((day, docs))
            day += timedelta(days=1)
        return out

    wanted = max(1, int(inp.get("lastBulletins") or 1))
    day, looked = today, 0
    while len(out) < wanted and looked < wanted * 3 + 14:
        if day.weekday() < 5:
            docs = borme.parse_sumario(await fetch_text(borme.SUMARIO_URL.format(day), True) or "")
            if docs:
                out.append((day, docs))
        day -= timedelta(days=1)
        looked += 1
    return sorted(out)


async def companies_in_document(doc: str, province: str, day: date, fetch_text: FetchText, fetch_bytes: FetchBytes) -> list[dict]:
    page = await fetch_text(borme.TXT_URL.format(doc), False)
    paragraphs = borme.paragraphs_from_html(page) if page else []
    if not any(borme.HEADER_RE.match(p) for p in paragraphs):
        pdf = await fetch_bytes(borme.PDF_URL.format(d=day, doc=doc))
        if not pdf:
            return []
        from pypdf import PdfReader
        text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)
        paragraphs = borme.paragraphs_from_pdf_text(text)
    return concursal.parse_insolvencies(paragraphs, doc, province, day)


async def collect(inp: dict, fetch_text: FetchText, fetch_bytes: FetchBytes, emit: Emit, today: date, log=print) -> dict:
    days = await days_to_process(inp, fetch_text, today)
    matchers = _province_matchers(inp.get("provinces"))
    max_items = int(inp.get("maxItems") or 0)
    stats = {"bulletins": len(days), "documents": 0, "found": 0, "emitted": 0}
    if not days:
        log("No BORME was published in the requested period.")
        return stats

    sem = asyncio.Semaphore(CONCURRENCY)
    seen: set[str] = set()
    stop = False

    async def work(doc: str, prov: str, day: date) -> list[dict]:
        async with sem:
            return await companies_in_document(doc, prov, day, fetch_text, fetch_bytes)

    for day, docs in days:
        if stop:
            break
        selected = [(d, p) for d, p in docs if _province_selected(p, matchers)]
        log(f"{day}: {len(selected)} provincial documents to read")
        results = await asyncio.gather(*(work(d, p, day) for d, p in selected))
        stats["documents"] += len(selected)
        for items in results:
            for item in items:
                if item["id"] in seen or not _passes_filters(item, inp):
                    continue
                seen.add(item["id"])
                stats["found"] += 1
                if not await emit(item):
                    stop = True
                    break
                stats["emitted"] += 1
                if max_items and stats["emitted"] >= max_items:
                    stop = True
                    break
            if stop:
                break
    return stats


# ---------------------------------------------------------------- Apify glue

async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        async with httpx.AsyncClient(timeout=40, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:

            async def get(url: str, accept_json: bool = False) -> httpx.Response | None:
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
                        return r
                    except httpx.HTTPError as e:
                        wait = 3 * (attempt + 1)
                        Actor.log.warning(f"{url} failed ({e}); retrying in {wait}s")
                        await asyncio.sleep(wait)
                Actor.log.error(f"Giving up on {url}")
                return None

            async def fetch_text(url: str, accept_json: bool) -> str | None:
                r = await get(url, accept_json)
                return r.text if r is not None else None

            async def fetch_bytes(url: str) -> bytes | None:
                r = await get(url)
                return r.content if r is not None else None

            async def emit(item: dict) -> bool:
                result = await Actor.push_data(item)
                if result is not None and getattr(result, "event_charge_limit_reached", False):
                    Actor.log.info("Reached the spending limit set for this run. Stopping.")
                    return False
                return True

            await Actor.set_status_message("Reading the BORME…")
            stats = await collect(inp, fetch_text, fetch_bytes, emit, datetime.now(MADRID).date(), Actor.log.info)
            msg = (f"Done: {stats['emitted']} insolvency resolutions from {stats['documents']} documents "
                   f"in {stats['bulletins']} bulletins.")
            Actor.log.info(msg)
            await Actor.set_status_message(msg, is_terminal=True)
