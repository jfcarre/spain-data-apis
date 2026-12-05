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


# CNAE-2025 / NACE Rev. 2.1 sections by division, as the BDNS codes new calls (J publishing, K programming and IT...).
_SECTIONS = [("A", 1, 3), ("B", 5, 9), ("C", 10, 33), ("D", 35, 35), ("E", 36, 39), ("F", 41, 43), ("G", 45, 47),
             ("H", 49, 53), ("I", 55, 56), ("J", 58, 60), ("K", 61, 63), ("L", 64, 66), ("M", 68, 68), ("N", 69, 75),
             ("O", 77, 82), ("P", 84, 84), ("Q", 85, 85), ("R", 86, 88), ("S", 90, 93), ("T", 94, 96), ("U", 97, 98),
             ("V", 99, 99)]
_MOJIBAKE = {"Â«": "«", "Â»": "»", "Â·": "·", "Â\xa0": " ", "Â ": " "}


def section_of(code: str | None) -> str | None:
    """'K' -> 'K'; '62' or '62.01' -> 'K'."""
    c = (code or "").strip().upper()
    if re.fullmatch(r"[A-V]", c):
        return c
    m = re.match(r"(\d{1,2})", c)
    if m:
        div = int(m.group(1))
        return next((letter for letter, lo, hi in _SECTIONS if lo <= div <= hi), None)
    return None


def clean(text):
    if not isinstance(text, str):
        return text
    for bad, good in _MOJIBAKE.items():
        text = text.replace(bad, good)
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def url(value) -> str | None:
    """Published links are free text: fix the common slips, drop what is not a link."""
    v = (value or "").strip() if isinstance(value, str) else ""
    if not v:
        return None
    if re.match(r"^https?://", v, re.I):
        return v
    m = re.match(r"^(https?):/*(.+)$", v, re.I)
    if m:
        return f"{m.group(1).lower()}://{m.group(2)}"
    if re.match(r"^www\.", v, re.I) or re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", v):
        return "https://" + v
    return None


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
        d = clean(str((it.get("descripcion") if isinstance(it, dict) else it) or "")) or ""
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
        name = clean(next((d[k] for k in ("descripcion", "nombreFic", "nombre", "titulo") if d.get(k)), None))
        when = next((d[k] for k in ("datPublicacion", "fechaPublicacion", "datMod", "fecha") if d.get(k)), None)
        out.append({"name": name, "fileName": clean(d.get("nombreFic")), "published": when,
                    "url": DOC_URL.format(d["id"]) if d.get("id") is not None else None})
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
    codes = [s.get("codigo") for s in sectors if s.get("codigo")]
    sections = []
    for c in codes:
        sec = section_of(c)
        if sec and sec not in sections:
            sections.append(sec)
    return {
        "bdnsCode": code,
        "title": clean(d.get("descripcion")),
        "titleCoOfficial": clean(d.get("descripcionLeng")),
        "administration": administration(organo.get("nivel1")),
        "administrationLevel": organo.get("nivel1"),
        "grantingAdministration": clean(organo.get("nivel2")),
        "grantingBody": clean(organo.get("nivel3")) or clean(organo.get("nivel2")),
        "registeredOn": d.get("fechaRecepcion"),
        "callType": clean(d.get("tipoConvocatoria")),
        "instruments": _descs(d.get("instrumentos")) or None,
        "budgetEur": d.get("presupuestoTotal"),
        "purpose": clean(d.get("descripcionFinalidad")),
        "regulatoryBases": clean(d.get("descripcionBasesReguladoras")),
        "regulatoryBasesUrl": url(d.get("urlBasesReguladoras")),
        "applicationsOpen": d.get("abierto"),
        "applicationStart": d.get("fechaInicioSolicitud"),
        "applicationEnd": d.get("fechaFinSolicitud"),
        "applicationStartText": clean(d.get("textInicio")),
        "applicationEndText": clean(d.get("textFin")),
        "beneficiaryTypes": types or None,
        "beneficiaryCategories": beneficiary_categories(types) or None,
        "sectorCodes": codes or None,
        "sectorSections": sections or None,
        "sectors": [clean(s.get("descripcion")) for s in sectors if s.get("descripcion")] or None,
        "regions": _descs(d.get("regiones")) or None,
        "nextGenerationEU": d.get("mrr"),
        "stateAid": d.get("ayudaEstado"),
        "stateAidUrl": url(d.get("urlAyudaEstado")),
        "euFunds": _descs(d.get("fondos")) or None,
        "objectives": _descs(d.get("objetivos")) or None,
        "regulation": clean(reg.get("descripcion") if isinstance(reg, dict) else reg),
        "publishedInOfficialJournal": d.get("sePublicaDiarioOficial"),
        "officialJournalUrls": _links(d.get("anuncios")),
        "documents": _documents(d.get("documentos")),
        "electronicOffice": url(d.get("sedeElectronica")),
        "url": PAGE_URL.format(code) if code else None,
        "pdfUrl": PDF_URL.format(d["id"]) if d.get("id") is not None else None,
        "dataSource": DATA_SOURCE,
    }
