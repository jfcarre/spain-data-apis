import asyncio
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import placsp  # noqa: E402
from src.main import collect  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
FEED_HEAD = ('<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom" '
             'xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2" '
             'xmlns:cac="urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2" '
             'xmlns:cbc-place-ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2" '
             'xmlns:cac-place-ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2">'
             '<title>Licitaciones</title>')


def entry(name: str, hours_ago: float | None = None, **subs) -> str:
    s = re.sub(r"<!--.*?-->", "", (FIX / f"entry_{name}_real.xml").read_text(), flags=re.S).strip()
    if hours_ago is not None:
        when = (NOW - timedelta(hours=hours_ago)).astimezone().isoformat()
        s = re.sub(r"<updated>.*?</updated>", f"<updated>{when}</updated>", s)
    for old, new in subs.items():
        s = s.replace(old.replace("__", " "), new)
    return s


def feed(entries: list[str], next_url: str | None = None) -> bytes:
    link = f'<link href="{next_url}" rel="next"/>' if next_url else ""
    return (FEED_HEAD + link + "".join(entries) + "</feed>").encode()


def parse_one(xml: str) -> dict:
    entries, _ = placsp.parse_feed(feed([xml]))
    return placsp.parse_entry(entries[0], "national")


def test_awarded_tender():
    r = parse_one(entry("subcontratacion"))
    assert r["winners"] == ["A. Embarba, S.A."] and r["awards"][0]["winnerNif"] == "A29018637"
    assert r["awardedAmountWithoutTaxEur"] == 19992 and r["awardedAmountWithTaxEur"] == 24190.32
    assert r["bidsReceived"] == 9 and r["province"] == "A Coruña" and r["region"] == "Galicia"
    assert r["budgetWithoutTaxEur"] == 57990.9 and r["estimatedValueEur"] == 115981.8
    assert r["submissionDeadline"] == "2012-10-25T13:00:00"
    dumped = json.dumps(r, ensure_ascii=False)
    assert "981610000" not in dumped and "contratacion@oleiros.org" not in dumped  # no contact data


def test_regional_platform_tender():
    r = parse_one(entry("agregacion"))
    assert r["status"] == "EV" and r["statusLabel"] == "Under evaluation"
    assert r["contractType"] == "Works" and r["procedure"] == "Open" and r["lots"] == 2 and r["euFunded"] is True
    assert r["province"] == "Navarra" and r["contractingAuthorityNif"] == "P3103800C"
    assert r["authorityHierarchy"] == ["Ayuntamiento de Artajona"] and r["firstPublished"] == "2025-12-16"
    assert r["cpvCodes"] == ["45110000", "45233252", "45316000"] and r["budgetWithoutTaxEur"] == 226848.42
    assert r["winners"] is None and r["url"].startswith("https://hacienda.navarra.es/")


def test_natural_person_winner_hidden():
    xml = entry("menor").replace("A35045459", "12345678Z").replace("Diasan S.A.", "JUAN PEREZ LOPEZ")
    r = parse_one(xml)
    assert r["winners"] is None and r["awards"][0]["winnerIsNaturalPerson"] is True
    assert r["awards"][0]["winnerName"] is None and r["awards"][0]["winnerNif"] is None
    dumped = json.dumps(r, ensure_ascii=False)
    assert "JUAN PEREZ" not in dumped and "12345678Z" not in dumped
    assert parse_one(entry("menor"))["winners"] == ["Diasan S.A."]
    assert placsp.is_company("U12345678", "UTE LIMPIEZAS NORTE") and not placsp.is_company(None, "María Gómez")


def run(inp: dict, pages: dict[str, bytes]):
    calls, out = [], []

    async def fetch(url):
        calls.append(url)
        return pages.get(url)

    async def emit(item):
        out.append(item)
        return True

    stats = asyncio.run(collect(inp, fetch, emit, NOW, log=lambda *a: None))
    return out, calls, stats


def pages():
    first = placsp.FEEDS["national"]
    newer = entry("agregacion", 1)
    older_same = entry("agregacion", 5).replace(">EV</cbc-place-ext:ContractFolderStatusCode>", ">PUB</cbc-place-ext:ContractFolderStatusCode>")
    return {
        first: feed([newer, entry("menor", 2), older_same], "https://x/page2.atom"),
        "https://x/page2.atom": feed([entry("garantias", 20), entry("subcontratacion", 40)], "https://x/page3.atom"),
        "https://x/page3.atom": feed([entry("subcontratacion", 50)], "https://x/page4.atom"),
        "https://x/page4.atom": feed([entry("subcontratacion", 60)]),
    }


def test_window_paging_and_dedup():
    out, calls, stats = run({"sources": ["national"], "lastDays": 1, "includeToday": True, "skipExpired": False}, pages())
    assert calls == [placsp.FEEDS["national"], "https://x/page2.atom", "https://x/page3.atom"]
    assert stats["tenders"] == 3  # agregacion (latest only), menor, garantias; subcontratacion is before yesterday
    agg = [o for o in out if "Artajona" in o["title"]]
    assert len(agg) == 1 and agg[0]["status"] == "EV"
    out, _, stats = run({"sources": ["national"], "skipExpired": False}, pages())  # default: yesterday only
    assert stats["tenders"] == 1 and "Moneda" in out[0]["contractingAuthority"]


def test_filters():
    base = {"sources": ["national"], "lastDays": 1, "includeToday": True, "skipExpired": False}
    out, _, _ = run({**base, "statuses": ["EV"]}, pages())
    assert [o["status"] for o in out] == ["EV"]
    out, _, _ = run({**base, "cpvPrefixes": ["4511"], "locations": ["navarra"], "minBudget": 100000}, pages())
    assert len(out) == 1 and out[0]["province"] == "Navarra"
    out, _, _ = run({**base, "keywords": ["moneda"]}, pages())
    assert len(out) == 1 and "Moneda" in out[0]["contractingAuthority"]
    out, _, _ = run({**base, "maxBudget": 10000}, pages())
    assert all((o["budgetWithoutTaxEur"] or 0) <= 10000 for o in out) and out


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
