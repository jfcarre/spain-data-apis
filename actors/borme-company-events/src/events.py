"""Company events from BORME Section A: one row per corporate act (capital changes, moves, mergers...).

Acts that name natural persons (appointments, dismissals, sole shareholders...) are reported only as
an event type, never with their text. Announcements that are not about a company (an individual
entrepreneur, for instance) are skipped entirely.
"""
from __future__ import annotations

import re
from datetime import date

from . import borme

# Spanish label as published -> (event type, keep the act's text?)
ACTS: dict[str, tuple[str, bool]] = {
    "Constitución": ("incorporation", True),
    "Ampliación de capital": ("capital_increase", True),
    "Reducción de capital": ("capital_reduction", True),
    "Cambio de domicilio social": ("address_change", True),
    "Cambio de denominación social": ("name_change", True),
    "Cambio de objeto social": ("purpose_change", True),
    "Ampliación del objeto social": ("purpose_extension", True),
    "Modificaciones estatutarias": ("bylaws_change", True),
    "Disolución": ("dissolution", True),
    "Extinción": ("extinction", True),
    "Fusión por absorción": ("merger", True),
    "Fusión por unión": ("merger", True),
    "Escisión parcial": ("demerger", True),
    "Escisión total": ("demerger", True),
    "Segregación": ("demerger", True),
    "Cesión global de activo y pasivo": ("asset_transfer", True),
    "Transformación de sociedad": ("transformation", True),
    "Reactivación de la sociedad": ("reactivation", True),
    "Reapertura hoja registral": ("registry_reopening", True),
    "Cierre provisional hoja registral": ("registry_closure", True),
    "Cierre provisional de la hoja registral": ("registry_closure", True),
    "Desembolso de dividendos pasivos": ("capital_paid_in", True),
    "Emisión de obligaciones": ("bond_issue", True),
    "Situación concursal": ("insolvency", False),
    "Nombramientos": ("officer_appointment", False),
    "Reelecciones": ("officer_reelection", False),
    "Ceses/Dimisiones": ("officer_removal", False),
    "Revocaciones": ("officer_revocation", False),
    "Cancelaciones de oficio de nombramientos": ("officer_cancellation", False),
    "Modificación de poderes": ("powers_change", False),
    "Declaración de unipersonalidad": ("sole_shareholder_declared", False),
    "Pérdida del caracter de unipersonalidad": ("sole_shareholder_lost", False),
    "Pérdida del carácter de unipersonalidad": ("sole_shareholder_lost", False),
    "Sociedad unipersonal": ("sole_shareholder_declared", False),
    "Otros conceptos": ("other", False),
    "Datos registrales": ("", False),  # end marker
}
EVENT_TYPES = sorted({t for t, _ in ACTS.values() if t})

_ACCENTS = str.maketrans("áéíóúÁÉÍÓÚüÜ", "aeiouAEIOUuU")


def _fold(text: str) -> str:
    """Accent folding that keeps every index in place."""
    return text.translate(_ACCENTS)


# Longest labels first so "Fusión por absorción" wins over shorter prefixes.
_LABELS = sorted(ACTS, key=len, reverse=True)
_ACT_RE = re.compile(r"(?:^|(?<=\.)\s*)(" + "|".join(re.escape(_fold(l)) for l in _LABELS) + r")[^.]{0,80}?\.")
_FOLDED_TO_LABEL = {_fold(l): l for l in _LABELS}
COMPANY_WORDS_RE = re.compile(r"\b(SOCIEDAD|COOPERATIVA|FUNDACION|AGRUPACION|S\.?\s?L\.?|S\.?\s?A\.?|SICAV|AIE|SAT)\b")
REDUCTION_RE = re.compile(r"Importe reducci[oó]n:\s*(\d{1,3}(?:\.\d{3})*,\d{2})\s*Euros")
RESULT_RE = re.compile(r"Resultante Suscrito:\s*(\d{1,3}(?:\.\d{3})*,\d{2})\s*Euros")
INCREASE_RE = re.compile(r"Capital:\s*(\d{1,3}(?:\.\d{3})*,\d{2})\s*Euros")


def _eur(m: re.Match | None) -> float | None:
    return float(m.group(1).replace(".", "").replace(",", ".")) if m else None


def is_company(name: str) -> bool:
    return bool(borme.legal_form(name)) or bool(COMPANY_WORDS_RE.search(borme.strip_accents(name).upper()))


def split_acts(body: str) -> list[tuple[str, str]]:
    """[(label as published, act text)] in order of appearance."""
    folded = _fold(body)
    matches = list(_ACT_RE.finditer(folded))
    out = []
    for i, m in enumerate(matches):
        label = _FOLDED_TO_LABEL[m.group(1)]
        end = matches[i + 1].start(1) if i + 1 < len(matches) else len(body)
        text = re.sub(r"\s+", " ", body[m.end():end]).strip(" .")
        out.append((label, text))
    return out


def parse_events(paragraphs: list[str], doc_id: str, province: str, pub_date: date) -> list[dict]:
    rows = []
    for i in range(len(paragraphs) - 1):
        head = borme.HEADER_RE.match(paragraphs[i])
        if not head:
            continue
        name = borme.clean_name(head.group(2))
        if not is_company(name):
            continue  # individual entrepreneurs and other natural persons
        body = paragraphs[i + 1]
        reg = borme.REGISTRY_RE.search(body)
        sheet = borme.SHEET_RE.search(reg.group(1)) if reg else None
        base = {
            "companyName": name,
            "legalForm": borme.legal_form(name),
            "province": province,
            "registrySheet": re.sub(r"\s+", " ", sheet.group(1)) if sheet else None,
            "registrationDate": borme._date_from_parts(*reg.groups()[1:]) if reg else None,
            "bormePublicationDate": pub_date.isoformat(),
            "bormeAnnouncementNumber": int(head.group(1)),
            "bormeDocumentId": doc_id,
            "bormePdfUrl": borme.PDF_URL.format(d=pub_date, doc=doc_id),
        }
        for n, (label, text) in enumerate(split_acts(body)):
            etype, keep = ACTS[label]
            if not etype:
                break  # "Datos registrales": nothing after it is an act
            row = {
                "id": f"{doc_id}#{head.group(1)}#{n}",
                "eventType": etype,
                "eventLabel": label,
                **base,
                "details": text[:600] if keep and text else None,
                "capitalChangeEur": None,
                "resultingCapitalEur": None,
                "newAddress": None,
                "newMunicipality": None,
                "newName": None,
            }
            if etype == "capital_increase":
                row["capitalChangeEur"] = _eur(INCREASE_RE.search(text))
                row["resultingCapitalEur"] = _eur(RESULT_RE.search(text))
            elif etype == "capital_reduction":
                row["capitalChangeEur"] = _eur(REDUCTION_RE.search(text))
                row["resultingCapitalEur"] = _eur(RESULT_RE.search(text))
            elif etype == "address_change":
                addr = borme.balance_parens(text)
                row["newAddress"] = addr
                row["newMunicipality"] = borme.municipality_from(addr)
            elif etype == "name_change":
                row["newName"] = borme.clean_name(text)
            elif etype == "incorporation":
                row["details"] = None  # the incorporation itself is covered by the New Companies Actor
            rows.append(row)
    return rows
