import asyncio
import copy
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import bdns  # noqa: E402
from src.main import collect  # noqa: E402

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
ADVERTENCIA = "La reutilización de los datos del Sistema Nacional de Publicidad de Subvenciones..."

# Same keys and order as a real detail response (numConv 947098, read on 2026-12-05).
REAL = {
    "id": 1148659,
    "organo": {"nivel1": "AUTONOMICA", "nivel2": "ANDALUCÍA", "nivel3": "AGENCIA EMPRESARIAL PARA LA TRANSFORMACIÓN Y EL DESARROLLO ECONÓMICO"},
    "sedeElectronica": None, "codigoBDNS": "947098", "fechaRecepcion": "2026-12-05",
    "instrumentos": [{"descripcion": "SUBVENCIÓN Y ENTREGA DINERARIA SIN CONTRAPRESTACIÓN "}],
    "tipoConvocatoria": "Concesión directa - instrumental", "presupuestoTotal": 20000, "mrr": False,
    "descripcion": "SUBVENCIÓN NOMINATIVA CAMPUS INTER. 2026 PABLO DE OLAVIDE", "descripcionLeng": None,
    "tiposBeneficiarios": [{"descripcion": "PERSONAS JURÍDICAS QUE NO DESARROLLAN ACTIVIDAD ECONÓMICA"}],
    "sectores": [{"descripcion": "OTROS SERVICIOS", "codigo": "T"}],
    "regiones": [{"descripcion": "ES61 - ANDALUCIA"}],
    "descripcionFinalidad": "Otras Prestaciones económicas",
    "descripcionBasesReguladoras": "Subv. Nom. Campus Internac. 2026 Universidad de Pablo de Olavide",
    "urlBasesReguladoras": "https://juntadeandalucia.es/boja/2025/251/2",
    "sePublicaDiarioOficial": False, "abierto": False, "fechaInicioSolicitud": None, "fechaFinSolicitud": None,
    "textInicio": "SIN PLAZO", "textFin": "SIN PLAZO", "ayudaEstado": None, "urlAyudaEstado": None,
    "fondos": [], "reglamento": None, "objetivos": [], "sectoresProductos": [], "documentos": [], "anuncios": [],
    "advertencia": ADVERTENCIA,
}


def variant(**kw) -> dict:
    d = copy.deepcopy(REAL)
    d.update(kw)
    return d


DIGITAL = variant(
    id=1148700, codigoBDNS="947120", fechaRecepcion="2026-12-04", presupuestoTotal=1500000, mrr=True, abierto=True,
    organo={"nivel1": "ESTADO", "nivel2": "MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL", "nivel3": "RED.ES"},
    tipoConvocatoria="Concurrencia competitiva - canónica",
    descripcion="Ayudas para la adopción de inteligencia artificial en pymes",
    tiposBeneficiarios=[{"descripcion": "PYME Y PERSONAS FÍSICAS QUE DESARROLLAN ACTIVIDAD ECONÓMICA"}],
    sectores=[{"descripcion": "INFORMACIÓN Y COMUNICACIONES", "codigo": "J"}],
    regiones=[{"descripcion": "ES - ESPAÑA"}],
    fechaInicioSolicitud="2026-12-10", fechaFinSolicitud="2027-01-31", textInicio=None, textFin=None,
    fondos=[{"descripcion": "MRR - Mecanismo de Recuperación y Resiliencia"}],
    documentos=[{"id": 555, "descripcion": "Extracto de la convocatoria", "datPublicacion": "2026-12-04"}],
    anuncios=[{"num": 1, "url": "https://www.boe.es/diario_boe/txt.php?id=BOE-B-2026-1"}],
)
LOCAL = variant(
    id=1148600, codigoBDNS="947000", fechaRecepcion="2026-12-04", presupuestoTotal=60000, abierto=True,
    organo={"nivel1": "LOCAL", "nivel2": "VALENCIA", "nivel3": "AYUNTAMIENTO DE GANDIA"},
    descripcion="Subvenciones al comercio local", tiposBeneficiarios=[{"descripcion": "PYME Y PERSONAS FÍSICAS QUE DESARROLLAN ACTIVIDAD ECONÓMICA"}],
    sectores=[{"descripcion": "COMERCIO", "codigo": "G"}], regiones=[{"descripcion": "ES523 - Valencia/València"}],
)
OLD = variant(id=1140000, codigoBDNS="940000", fechaRecepcion="2026-12-01")


def row(d: dict) -> dict:
    o = d["organo"]
    return {"id": d["id"], "numeroConvocatoria": d["codigoBDNS"], "descripcion": d["descripcion"], "descripcionLeng": None,
            "fechaRecepcion": d["fechaRecepcion"], "mrr": d["mrr"], "nivel1": o["nivel1"], "nivel2": o["nivel2"],
            "nivel3": o["nivel3"], "codigoInvente": None}


ALL = {d["codigoBDNS"]: d for d in (REAL, DIGITAL, LOCAL, OLD)}


def run(inp, state=None, details=ALL):
    calls, out, logs = [], [], []

    async def fetch(url, params):
        calls.append((url, dict(params)))
        if url == bdns.SEARCH_URL:
            since = "-".join(reversed(params["fechaDesde"].split("/")))
            rows = sorted((row(d) for d in details.values() if d["fechaRecepcion"] >= since),
                          key=lambda r: r["fechaRecepcion"], reverse=True)
            size, page = params["pageSize"], params["page"]
            chunk = rows[page * size:(page + 1) * size]
            return {"content": chunk, "last": (page + 1) * size >= len(rows), "totalElements": len(rows), "advertencia": ADVERTENCIA}
        return details.get(params["numConv"])

    async def emit(item):
        out.append(item)
        return True

    stats = asyncio.run(collect(inp, fetch, emit, NOW, log=logs.append, state=state))
    return out, calls, stats, logs


def test_parse_real_record():
    r = bdns.parse_detail(REAL)
    assert r["bdnsCode"] == "947098" and r["administration"] == "regional" and r["grantingAdministration"] == "ANDALUCÍA"
    assert r["budgetEur"] == 20000 and r["applicationEndText"] == "SIN PLAZO" and r["applicationsOpen"] is False
    assert r["beneficiaryCategories"] == ["non_profit"] and r["sectorCodes"] == ["T"] and r["regions"] == ["ES61 - ANDALUCIA"]
    assert r["instruments"] == ["SUBVENCIÓN Y ENTREGA DINERARIA SIN CONTRAPRESTACIÓN"]
    assert r["url"] == "https://www.infosubvenciones.es/bdnstrans/GE/es/convocatoria/947098"
    assert r["pdfUrl"].endswith("id=1148659&vpd=GE") and "advertencia" not in r and r["dataSource"].startswith("Origen de los datos")


def test_cleanup_seen_in_the_first_live_run():
    assert bdns.url("www.manresa.cat") == "https://www.manresa.cat" and bdns.url("Pendiente de publicar") is None
    assert bdns.url("https:promocioeconomica.cat") == "https://promocioeconomica.cat"
    assert bdns.url("https://bop.dipcas.es/x?a=1") == "https://bop.dipcas.es/x?a=1" and bdns.url("www.aytonavalmoral.es").startswith("https://")
    assert bdns.clean("modelos de masculinidades      \nigualitarias") == "modelos de masculinidades igualitarias"
    assert bdns.clean("Â«Torneo Nacional TyC Premium 2 AlacantÂ»") == "«Torneo Nacional TyC Premium 2 Alacant»"
    assert [bdns.section_of(c) for c in ("84.2", "93.1", "01.6", "47", "85", "62", "R")] == ["P", "S", "A", "G", "Q", "K", "R"]
    uni = bdns.parse_detail(variant(organo={"nivel1": "OTROS", "nivel2": "UNIVERSIDAD DE CASTILLA-LA MANCHA", "nivel3": None},
                                    sectores=[{"descripcion": "Actividades deportivas", "codigo": "93.1"}],
                                    urlBasesReguladoras="Pendiente de publicar"))
    assert uni["grantingBody"] == "UNIVERSIDAD DE CASTILLA-LA MANCHA" and uni["sectorSections"] == ["S"] and uni["regulatoryBasesUrl"] is None


def test_parse_rich_record():
    r = bdns.parse_detail(DIGITAL)
    assert r["administration"] == "state" and r["nextGenerationEU"] is True
    assert r["beneficiaryCategories"] == ["sme", "self_employed"]
    assert r["applicationStart"] == "2026-12-10" and r["applicationEnd"] == "2027-01-31"
    assert r["documents"] == [{"name": "Extracto de la convocatoria", "fileName": None, "published": "2026-12-04", "url": bdns.DOC_URL.format(555)}]
    assert r["officialJournalUrls"] == ["https://www.boe.es/diario_boe/txt.php?id=BOE-B-2026-1"]
    assert r["euFunds"] == ["MRR - Mecanismo de Recuperación y Resiliencia"]


def test_days_mode():
    out, calls, stats, _ = run({"mode": "days", "lastDays": 1})
    assert calls[0][1]["fechaDesde"] == "04/12/2026" and calls[0][1]["fechaHasta"] == "05/12/2026"
    assert [o["bdnsCode"] for o in out] == ["947098", "947120", "947000"]  # newest first; 2026-12-01 is outside


def test_new_mode_resumes_without_repeats():
    first = run({"lastDays": 1})
    assert [o["bdnsCode"] for o in first[0]] == ["947000", "947120", "947098"]  # oldest first
    assert first[2]["state"] == {"date": "2026-12-05", "ids": ["947098"]}
    again = run({}, state=first[2]["state"])
    assert again[0] == [] and again[1][0][1]["fechaDesde"] == "05/12/2026"
    later = dict(ALL, **{"947200": variant(id=1148800, codigoBDNS="947200", fechaRecepcion="2026-12-05", descripcion="Nueva")})
    out, _, stats, _ = run({}, state=first[2]["state"], details=later)
    assert [o["bdnsCode"] for o in out] == ["947200"] and stats["state"]["ids"] == ["947098", "947200"]


def test_limit_leaves_the_rest_for_next_run():
    out, _, stats, _ = run({"lastDays": 1, "maxItems": 1})
    assert [o["bdnsCode"] for o in out] == ["947000"] and stats["state"] == {"date": "2026-12-04", "ids": ["947000"]}
    out, *_ = run({"maxItems": 5}, state=stats["state"])
    assert [o["bdnsCode"] for o in out] == ["947120", "947098"]


def test_filters():
    base = {"mode": "days", "lastDays": 1}
    assert [o["bdnsCode"] for o in run({**base, "onlyOpen": True})[0]] == ["947120", "947000"]
    assert [o["bdnsCode"] for o in run({**base, "beneficiaryCategories": ["self_employed"]})[0]] == ["947120", "947000"]
    assert [o["bdnsCode"] for o in run({**base, "locations": ["valencia"]})[0]] == ["947120", "947000"]  # + nationwide
    assert [o["bdnsCode"] for o in run({**base, "locations": ["valencia"], "includeNationwide": False})[0]] == ["947000"]
    assert [o["bdnsCode"] for o in run({**base, "keywords": ["inteligencia artificial"]})[0]] == ["947120"]
    assert [o["bdnsCode"] for o in run({**base, "sectorCodes": ["j"], "minBudget": 100000})[0]] == ["947120"]
    assert [o["bdnsCode"] for o in run({**base, "sectorCodes": ["47"]})[0]] == []  # division prefix on raw codes
    assert [o["bdnsCode"] for o in run({**base, "sectorCodes": ["G"]})[0]] == ["947000"]
    out, calls, *_ = run({**base, "administrations": ["local"]})
    assert [o["bdnsCode"] for o in out] == ["947000"] and len(calls) == 2  # one search + one detail only
    assert [o["bdnsCode"] for o in run({**base, "nextGenerationEUOnly": True})[0]] == ["947120"]
    assert [o["bdnsCode"] for o in run({**base, "excludeDirectGrants": True})[0]] == ["947120"]  # the others are concesión directa


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
