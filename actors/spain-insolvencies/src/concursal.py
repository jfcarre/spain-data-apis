"""Insolvency proceedings (concursos de acreedores) from the "Situación concursal" acts of BORME Section A.

Each block looks like:
  Situación concursal. Procedimiento concursal 681/2025. FIRME: SI, Fecha de resolución 12/12/2025.
  Auto de declaración de concurso. Voluntario. Juzgado: num. 0 JUZGADO DE LO MERCANTIL NUMERO 1 DE
  ALBACETE. Juez: <name>. Resoluciones: <free text>. [Administrador Concursal. Fecha ..., NIF/CIF ... <name>.]

Only structured facts about the company are output. The judge, the insolvency administrator, people
named in the court's free text and the free text itself are never output.
"""
from __future__ import annotations

import re
from datetime import date

from . import borme

_ACCENTS = str.maketrans("áéíóúÁÉÍÓÚüÜ", "aeiouAEIOUuU")
BLOCK_RE = re.compile(r"Situacion concursal\.\s*")
END_RE = re.compile(r"Datos registrales\b")
PROC_RE = re.compile(r"Procedimiento concursal\s+([\w/.-]+?)\.?\s+(?=FIRME|Fecha)", re.I)
FIRM_RE = re.compile(r"FIRME:\s*(SI|NO)\b", re.I)
DATE_RE = re.compile(r"Fecha de resolucion\s+(\d{1,2})/(\d{1,2})/(\d{4})\.?\s*")
COURT_START_RE = re.compile(r"Juzgado:\s*(?:num\.\s*(\d+)\s+)?", re.I)
CATEGORY_END_RE = re.compile(r"Juzgado:|Juez:|Resoluciones:|Administrador Concursal|$")
NOT_DEBTOR_RE = re.compile(r"administra|nombra|designa", re.I)
# The court name is upper case; it ends where a Capitalised lower-case word starts a new sentence (Juez, Resoluciones...).
COURT_END_RE = re.compile(r"\.\s+(?=[A-ZÁÉÍÓÚÑ][a-záéíóúñ])|$")
RESOL_RE = re.compile(r"Resoluciones:\s*(.*?)(?=Administrador Concursal|$)", re.S)
CIF_RE = re.compile(r"\b(?:C\.?\s?I\.?\s?F\.?|N\.?\s?I\.?\s?F\.?)(?:\s*n[uú]mero|\s*n\.?\s?º)?[:\s]*([ABCDEFGHJNPQRSUVW])[-\s]?(\d{7})[-\s]?([0-9A-J])\b", re.I)
MONEY = r"(\d{1,3}(?:\.\d{3})*,\d{2})"
LIABILITIES_RE = re.compile(r"pasivo[^.;]{0,120}?" + MONEY + r"\s*(?:euros|eur|€)", re.I)
PLAZA_RE = re.compile(r"\bPLAZA\b[\s.]*(?:N\s*[º°o]?\.?\s*)?\d+\.?", re.I)
SEAT_RE = re.compile(r"\bCON SEDE EN\s+(.+)$", re.I)
CITY_RES = [
    re.compile(r"(?:NUMERO|NUM\.?|N\s*[º°])\s*\.?\s*\d+\s+DE\s+(.+)$", re.I),
    re.compile(r"(?:INSTANCIA|MERCANTIL|INSTRUCCION)\s+DE\s+(.+)$", re.I),
    re.compile(r"^(.+?)\s+(?:MERCANTIL|PRIMERA INSTANCIA|INSTRUCCION)\b", re.I),  # "BADAJOZ MERCANTIL"
]
PARTICLES = {"de", "del", "la", "las", "el", "los", "y", "i", "en"}

# (eventType, words that identify it in the published category). First match wins.
EVENT_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("declaration", ("declaracion de concurso", "declaracion del concurso")),
    ("filing", ("solicitud de declaracion",)),
    ("conclusion", ("conclusion del concurso", "conclusion")),
    ("liquidation_opened", ("fase de liquidacion", "apertura de la liquidacion", "especial de liquidacion")),
    ("creditors_agreement", ("aprobacion del convenio", "aprobacion de convenio")),
    ("agreement_fulfilled", ("cumplimiento de convenio", "cumplimiento del convenio")),
    ("administrator_appointed", ("nombramiento de administrador",)),
    ("administrator_removed", ("revocacion de administrador", "cese de administrador")),
    ("debtor_powers_restored", ("cese de las limitaciones",)),
    ("debtor_powers", ("intervencion o suspension", "facultades de administracion")),
    ("classification", ("calificacion",)),
    ("reopened", ("reapertura",)),
    ("registry_closure", ("cierre provisional",)),
    ("restructuring_plan", ("plan de reestructuracion", "homologacion")),
    ("microenterprise_procedure", ("microempresa",)),
]
EVENT_TYPES = [t for t, _ in EVENT_RULES] + ["other"]


def _fold(text: str) -> str:
    return text.translate(_ACCENTS)


def _eur(value: str | None) -> float | None:
    return float(value.replace(".", "").replace(",", ".")) if value else None


def _title(text: str) -> str:
    words = re.sub(r"\s+", " ", text).strip(" .,").title().split(" ")
    return " ".join(w.lower() if i and w.lower() in PARTICLES else w for i, w in enumerate(words))


def court_parts(court: str) -> tuple[str, str | None]:
    """('JUZGADO DE LO MERCANTIL NUMERO 1 DE VALLADOLID', 'Valladolid')."""
    court = re.sub(r"\s+", " ", court).strip(" .")
    plain = PLAZA_RE.sub(" ", court)
    seat = SEAT_RE.search(plain)
    plain = SEAT_RE.sub("", plain)
    plain = re.sub(r"[\s.]+", " ", plain).strip()
    city = None
    for rx in CITY_RES:
        m = rx.search(plain)
        if m:
            city = m.group(1)
            break
    if seat and not city:
        city = seat.group(1)
    return court, (_title(city) if city else None)


def event_type(category: str) -> str:
    c = _fold(category).lower()
    for etype, words in EVENT_RULES:
        if any(w in c for w in words):
            return etype
    return "other"


def _debtor_cif(resol: str) -> str | None:
    for m in CIF_RE.finditer(resol):
        if not NOT_DEBTOR_RE.search(resol[max(0, m.start() - 120): m.start()]):
            return "".join(m.groups()).upper()
    return None


def parse_block(orig: str, folded: str) -> dict:
    """Structured facts of one 'Situación concursal' block. Regexes run on the accent-folded text
    and slices are taken from the original (same length, same indices)."""
    proc = PROC_RE.search(folded)
    firm = FIRM_RE.search(folded)
    dm = DATE_RE.search(folded)
    category = ""
    if dm:
        stop = CATEGORY_END_RE.search(folded, dm.end())
        category = re.sub(r"\s+", " ", orig[dm.end(): stop.start()]).strip(" .")[:160]
    court = city = None
    cs = COURT_START_RE.search(folded)
    if cs:
        rest = orig[cs.end():]
        court, city = court_parts(rest[: COURT_END_RE.search(rest).start()][:200])
        if cs.group(1) and cs.group(1) != "0":
            court = f"{court} (Nº {cs.group(1)})"
    resol_m = RESOL_RE.search(folded)
    resol = orig[resol_m.start(1): resol_m.end(1)] if resol_m else ""
    low_all = _fold(category + " " + resol).lower()
    kind = next((k for k in ("voluntario", "necesario", "consecutivo") if re.search(rf"\b{k}\b", low_all)), None)
    rl = _fold(resol).lower()
    powers = None
    if "suspen" in rl and "interven" not in rl:
        powers = "suspended"
    elif "interven" in rl and "suspen" not in rl:
        powers = "intervened"
    liab = LIABILITIES_RE.search(resol)
    resolution_date = None
    if dm:
        try:
            resolution_date = date(int(dm.group(3)), int(dm.group(2)), int(dm.group(1))).isoformat()
        except ValueError:
            pass
    return {
        "eventType": event_type(category) if category else "other",
        "resolution": category or None,
        "insolvencyType": kind,
        "noAssets": "sin masa" in low_all,
        "microenterpriseProcedure": "microempresa" in low_all,
        "liabilitiesEur": _eur(liab.group(1)) if liab else None,
        "debtorPowers": powers,
        "cif": _debtor_cif(resol),
        "procedureNumber": proc.group(1).strip(".") if proc else None,
        "final": (firm.group(1).upper() == "SI") if firm else None,
        "resolutionDate": resolution_date,
        "court": court,
        "courtCity": city,
    }


def blocks_in(body: str) -> list[tuple[str, str]]:
    """[(original block, accent-folded block)] for every 'Situación concursal' act of an announcement."""
    orig = re.sub(r"\s+", " ", body)
    folded = _fold(orig)
    end = END_RE.search(folded)
    stop = end.start() if end else len(folded)
    starts = [m.end() for m in BLOCK_RE.finditer(folded, 0, stop)]
    out = []
    for i, s0 in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else stop
        out.append((orig[s0:e], folded[s0:e]))
    return out


def is_company(name: str) -> bool:
    words = re.compile(r"\b(SOCIEDAD|COOPERATIVA|FUNDACION|AGRUPACION|S\.?\s?L\.?|S\.?\s?A\.?|SICAV|AIE|SAT)\b")
    return bool(borme.legal_form(name)) or bool(words.search(borme.strip_accents(name).upper()))


def parse_insolvencies(paragraphs: list[str], doc_id: str, province: str, pub_date: date) -> list[dict]:
    rows = []
    for i in range(len(paragraphs) - 1):
        head = borme.HEADER_RE.match(paragraphs[i])
        if not head:
            continue
        body = paragraphs[i + 1]
        if "concursal" not in body:
            continue
        name = borme.clean_name(head.group(2))
        if not is_company(name):
            continue  # individual entrepreneurs: natural persons are never output
        reg = borme.REGISTRY_RE.search(body)
        sheet = borme.SHEET_RE.search(reg.group(1)) if reg else None
        for n, (orig, folded) in enumerate(blocks_in(body)):
            facts = parse_block(orig, folded)
            rd = facts["resolutionDate"]
            if rd and not ("1980-01-01" <= rd <= pub_date.isoformat()):
                facts["resolutionDate"] = None  # typo in the source, e.g. "03/10/7202"
            rows.append({
                "id": f"{doc_id}#{head.group(1)}#c{n}",
                "companyName": name,
                "cif": facts.pop("cif"),
                "legalForm": borme.legal_form(name),
                "province": province,
                **facts,
                "registrySheet": re.sub(r"\s+", " ", sheet.group(1)) if sheet else None,
                "registrationDate": borme._date_from_parts(*reg.groups()[1:]) if reg else None,
                "bormePublicationDate": pub_date.isoformat(),
                "bormeAnnouncementNumber": int(head.group(1)),
                "bormeDocumentId": doc_id,
                "bormePdfUrl": borme.PDF_URL.format(d=pub_date, doc=doc_id),
            })
    return rows
