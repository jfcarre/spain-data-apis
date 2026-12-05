"""Calls for grants (convocatorias) from the Base de Datos Nacional de Subvenciones (BDNS / SNPSAP).

Only calls are read. Grants awarded (concesiones) name their beneficiaries, many of them natural
persons, so they are left out entirely.
Origen de los datos: Intervención General de la Administración del Estado (IGAE).
"""
from __future__ import annotations

import re
import unicodedata

API = "https://www.infosubvenciones.es/bdnstrans/api"
SEARCH_URL = API + "/convocatorias/busqueda"
DETAIL_URL = API + "/convocatorias"
DOC_URL = API + "/convocatorias/documentos?idDocumento={}"
PDF_URL = API + "/convocatorias/pdf?id={}&vpd=GE"
PAGE_URL = "https://www.infosubvenciones.es/bdnstrans/GE/es/convocatoria/{}"
DATA_SOURCE = "Origen de los datos: Intervención General de la Administración del Estado (BDNS, infosubvenciones.es)"

ADMINISTRATIONS = {"ESTADO": "state", "AUTONOMICA": "regional", "LOCAL": "local"}
# Normalised beneficiary categories, matched on the published descriptions.
BENEFICIARY_RULES = [
    ("sme", ("pyme",)),
    ("large_company", ("gran empresa",)),
    ("self_employed", ("personas fisicas que desarrollan actividad",)),
    ("company", ("personas juridicas que desarrollan actividad",)),
    ("non_profit", ("personas juridicas que no desarrollan actividad",)),
    ("individual", ("personas fisicas que no desarrollan actividad",)),
]
BENEFICIARY_CATEGORIES = [c for c, _ in BENEFICIARY_RULES] + ["other"]


def plain(text: str | None) -> str:
    t = unicodedata.normalize("NFD", text or "")
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip().lower()


def search_params(page: int, page_size: int, date_from: str | None, date_to: str | None) -> dict:
    """date_* as YYYY-MM-DD; the API wants dd/mm/yyyy."""
    p = {"vpd": "GE", "page": page, "pageSize": page_size, "order": "fechaRecepcion", "direccion": "desc"}
    if date_from:
        p["fechaDesde"] = "/".join(reversed(date_from.split("-")))
    if date_to:
        p["fechaHasta"] = "/".join(reversed(date_to.split("-")))
    return p


def administration(level1: str | None) -> str:
    return ADMINISTRATIONS.get(plain(level1).upper(), "other")


def _descs(items) -> list[str]:
    out = []
    for it in items or []:
        d = (it.get("descripcion") if isinstance(it, dict) else it) or ""
        d = re.sub(r"\s+", " ", str(d)).strip()
        if d and d not in out:
            out.append(d)
    return out


def beneficiary_categories(types: list[str]) -> list[str]:
    cats = []
    for t in types:
        p = plain(t)
        hit = [c for c, words in BENEFICIARY_RULES if any(w in p for w in words)]
        for c in hit or ["other"]:
            if c not in cats:
                cats.append(c)
    return cats


def _documents(docs) -> list[dict] | None:
    out = []
    for d in docs or []:
        if not isinstance(d, dict):
            continue
        name = next((d[k] for k in ("descripcion", "nombreFic", "nombre", "titulo") if d.get(k)), None)
        when = next((d[k] for k in ("datPublicacion", "fechaPublicacion", "datMod", "fecha") if d.get(k)), None)
        out.append({"name": name, "published": when, "url": DOC_URL.format(d["id"]) if d.get("id") is not None else None})
    return out or None


def _links(items) -> list[str] | None:
    urls = []
    for it in items or []:
        if isinstance(it, dict):
            for v in it.values():
                if isinstance(v, str) and v.startswith("http") and v not in urls:
                    urls.append(v)
    return urls or None


def parse_detail(d: dict) -> dict:
    organo = d.get("organo") or {}
    sectors = [s for s in d.get("sectores") or [] if isinstance(s, dict)]
    types = _descs(d.get("tiposBeneficiarios"))
    code = str(d.get("codigoBDNS") or "")
    reg = d.get("reglamento")
    return {
        "bdnsCode": code,
        "title": d.get("descripcion"),
        "titleCoOfficial": d.get("descripcionLeng"),
        "administration": administration(organo.get("nivel1")),
        "administrationLevel": organo.get("nivel1"),
        "region": organo.get("nivel2"),
        "grantingBody": organo.get("nivel3"),
        "registeredOn": d.get("fechaRecepcion"),
        "callType": d.get("tipoConvocatoria"),
        "instruments": _descs(d.get("instrumentos")) or None,
        "budgetEur": d.get("presupuestoTotal"),
        "purpose": d.get("descripcionFinalidad"),
        "regulatoryBases": d.get("descripcionBasesReguladoras"),
        "regulatoryBasesUrl": d.get("urlBasesReguladoras"),
        "applicationsOpen": d.get("abierto"),
        "applicationStart": d.get("fechaInicioSolicitud"),
        "applicationEnd": d.get("fechaFinSolicitud"),
        "applicationStartText": d.get("textInicio"),
        "applicationEndText": d.get("textFin"),
        "beneficiaryTypes": types or None,
        "beneficiaryCategories": beneficiary_categories(types) or None,
        "sectorCodes": [s.get("codigo") for s in sectors if s.get("codigo")] or None,
        "sectors": [s.get("descripcion") for s in sectors if s.get("descripcion")] or None,
        "regions": _descs(d.get("regiones")) or None,
        "nextGenerationEU": d.get("mrr"),
        "stateAid": d.get("ayudaEstado"),
        "stateAidUrl": d.get("urlAyudaEstado"),
        "euFunds": _descs(d.get("fondos")) or None,
        "objectives": _descs(d.get("objetivos")) or None,
        "regulation": (reg.get("descripcion") if isinstance(reg, dict) else reg) or None,
        "publishedInOfficialJournal": d.get("sePublicaDiarioOficial"),
        "officialJournalUrls": _links(d.get("anuncios")),
        "documents": _documents(d.get("documentos")),
        "electronicOffice": d.get("sedeElectronica"),
        "url": PAGE_URL.format(code) if code else None,
        "pdfUrl": PDF_URL.format(d["id"]) if d.get("id") is not None else None,
        "dataSource": DATA_SOURCE,
    }
