"""Insolvency proceedings (concursos de acreedores) of Spanish companies, from BOE Section IV edicts.

Only legal entities are returned: an edict is kept for a debtor only when it carries a company tax id
(CIF of a legal entity) or a company name with a legal form. Court clerks, insolvency administrators and
debtors who are natural persons are never output.
"""
from __future__ import annotations

import json
import re
from datetime import date

from .common import clean_name, legal_form, norm, paragraphs_from_html

SUMARIO_URL = "https://www.boe.es/datosabiertos/api/boe/sumario/{:%Y%m%d}"
TXT_URL = "https://www.boe.es/diario_boe/txt.php?id={}"
BOE_ID_RE = re.compile(r"BOE-B-\d{4}-\d+")

# Tax id of a legal entity: first letter A-H, J, N, P, Q, R, S, U, V, W (natural persons start with a digit or X/Y/Z/K/L/M).
CIF_RE = re.compile(r"\b([ABCDEFGHJNPQRSUVW])[\s.-]?(\d{2})[\s.]?(\d{3})[\s.]?(\d{2})[\s.-]?([0-9A-J])\b")
FORM_TAIL = (r"(?:S\.?\s?L\.?\s?(?:U|P|L|NE)?\.?|S\.?\s?A\.?\s?U?\.?|SOCIEDAD LIMITADA(?: UNIPERSONAL| PROFESIONAL| LABORAL)?"
             r"|SOCIEDAD AN[OÓ]NIMA(?: UNIPERSONAL)?|S\.?\s?COOP\.?(?:\s?[A-Z]+\.?)?|SOCIEDAD COOPERATIVA(?: [A-ZÁÉÍÓÚ]+)?)")
NAME_BEFORE_CIF_RE = re.compile(
    r"([A-ZÁÉÍÓÚÑÜ0-9][A-ZÁÉÍÓÚÑÜ0-9 .,&'´`\-ºª/]{1,120}?\b" + FORM_TAIL + r")[\s,]*(?:\(|,)?\s*(?:con\s+)?"
    r"(?:C\.?\s?I\.?\s?F\.?|N\.?\s?I\.?\s?F\.?)\s*(?:n[uú]mero|n\.?\s?º|nº|n\.)?\s*:?\s*$")
NAME_ONLY_RE = re.compile(
    r"(?:deudora?|concursad[ao]|mercantil|entidad|sociedad)\s*,?\s*(?:la\s+)?(?:mercantil\s+)?[\"“«]?"
    r"([A-ZÁÉÍÓÚÑÜ0-9][A-ZÁÉÍÓÚÑÜ0-9 .,&'´`\-ºª/]{1,120}?\b" + FORM_TAIL + r")")
COURT_RE = re.compile(
    r"((?:Juzgado de lo Mercantil|Juzgado de Primera Instancia(?: e Instrucci[oó]n)?|Tribunal de Instancia)"
    r"(?:[^.;:]|\.(?=\s?[º°ª\d])){0,120}?\bde\s+([A-ZÁÉÍÓÚÑ][\wáéíóúñü'\- ]{1,40}?)(?=[,.;:]|\s+(?:Secci[oó]n|Plaza|hago|por|en el|que|anuncia)))")
PROCEDURE_RE = re.compile(r"(?:procedimiento|concurso|autos|secci[oó]n)[^0-9]{0,60}?(\d{1,5}\s?/\s?\d{4})", re.I)
DATE_NUM_RE = re.compile(r"(?:auto|sentencia|resoluci[oó]n|decreto)[^0-9]{0,40}?(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", re.I)
DATE_TXT_RE = re.compile(r"(?:auto|sentencia|resoluci[oó]n|decreto)[^0-9]{0,40}?(\d{1,2})\s+de\s+([a-z]+)\s+de\s+(\d{4})", re.I)
ADMIN_RE = re.compile(r"administraci[oó]n concursal|administrador(?:a)? concursal|nombrad[oa]\s|designad[oa]\s", re.I)
MONTHS = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                      "septiembre", "octubre", "noviembre", "diciembre"], start=1)}
MONTHS["setiembre"] = 9


def parse_sumario(text: str) -> list[dict]:
    """[{id, title, department, sectionIV}] for every BOE-B item of the daily sumario."""
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return [{"id": m, "title": "", "department": "", "sectionIV": False} for m in dict.fromkeys(BOE_ID_RE.findall(text))]
    out: list[dict] = []

    def walk(node, dept: str, in_iv: bool):
        if isinstance(node, list):
            for n in node:
                walk(n, dept, in_iv)
            return
        if not isinstance(node, dict):
            return
        ident = str(node.get("identificador", ""))
        if BOE_ID_RE.fullmatch(ident):
            out.append({"id": ident, "title": str(node.get("titulo", "")).strip(), "department": dept, "sectionIV": in_iv})
            return
        code = str(node.get("codigo", "")).strip().upper()
        name = str(node.get("nombre", "")).strip()
        upper = name.upper()
        here_iv = in_iv or code in ("4", "IV") or ("ADMINISTRACI" in upper and "JUSTICIA" in upper)
        here_dept = name or dept
        for value in node.values():
            if isinstance(value, (list, dict)):
                walk(value, here_dept, here_iv)

    root = (data.get("data") or {}).get("sumario") if isinstance(data, dict) and isinstance(data.get("data"), dict) else data
    walk(root, "", False)
    seen, unique = set(), []
    for it in out:
        if it["id"] not in seen:
            seen.add(it["id"])
            unique.append(it)
    return unique


def candidate_items(items: list[dict]) -> list[dict]:
    """Section IV items; if the section could not be told apart, items whose department looks judicial."""
    iv = [it for it in items if it["sectionIV"]]
    return iv or [it for it in items if looks_insolvency_related(it)]


def looks_insolvency_related(item: dict) -> bool:
    t = norm(f"{item['department']} {item['title']}")
    return any(k in t for k in ("mercantil", "concurs", "tribunal de instancia", "tribunales de instancia", "juzgado"))


def edict_text(page: str) -> str:
    return " ".join(paragraphs_from_html(page))


def classify(text: str) -> tuple[str, str | None]:
    t = norm(text)
    kind = None
    for k in ("sin masa", "consecutivo", "voluntario", "necesario"):
        if f"concurso {k}" in t or f"concurso de acreedores {k}" in t or (k == "sin masa" and "sin masa" in t):
            kind = k.replace(" ", "_")
            break
    if "conclusion del concurso" in t or "concluido el concurso" in t or "conclusion de concurso" in t:
        return "conclusion", kind
    if "fase de liquidacion" in t and ("apertura" in t or "abrir" in t or "abierto" in t or "se abre" in t):
        return "liquidation_opened", kind
    if "plan de reestructuracion" in t:
        return "restructuring_plan", kind
    if "convenio" in t and ("aprobacion" in t or "aprobado" in t or "propuesta" in t):
        return "creditors_agreement", kind
    if "apertura de negociaciones" in t or "comunicacion de negociaciones" in t:
        return "pre_insolvency_negotiations", kind
    if "declarado en concurso" in t or "declaracion de concurso" in t or "declarar en concurso" in t \
            or "declarado el concurso" in t or "declara el concurso" in t or "declarar el concurso" in t \
            or "declaracion del concurso" in t:
        return "declaration", kind
    return "other", kind


def _resolution_date(text: str) -> str | None:
    m = DATE_NUM_RE.search(text)
    try:
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        m = DATE_TXT_RE.search(text)
        if m and m.group(2).lower() in MONTHS:
            return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
    except ValueError:
        return None
    return None


def debtors(text: str) -> list[tuple[str, str | None]]:
    """[(company name, CIF or None)] of legal-entity debtors named in the edict."""
    found: list[tuple[str, str | None]] = []
    for m in CIF_RE.finditer(text):
        cif = "".join(m.groups())
        before = text[max(0, m.start() - 200): m.start()]
        if ADMIN_RE.search(before[-140:]):
            continue  # the insolvency administrator's firm, not the debtor
        nm = NAME_BEFORE_CIF_RE.search(before)
        name = clean_name(re.sub(r"\s+", " ", nm.group(1))).strip(" ,\"“”«»") if nm else ""
        name = re.sub(r"^(?:la\s+|el\s+)?(?:mercantil|entidad|sociedad|deudora?|concursad[ao])\s+", "", name, flags=re.I)
        found.append((name, cif))
    if not found:
        for m in NAME_ONLY_RE.finditer(text):
            name = clean_name(re.sub(r"\s+", " ", m.group(1))).strip(" ,\"“”«»")
            if legal_form(name):
                found.append((name, None))
    unique, seen = [], set()
    for name, cif in found:
        key = cif or name
        if key and key not in seen:
            seen.add(key)
            unique.append((name, cif))
    return unique


def parse_edict(text: str, boe_id: str, pub_date: date, title: str = "") -> list[dict]:
    if "concurs" not in norm(text) and "reestructuracion" not in norm(text):
        return []
    event, kind = classify(text)
    court = COURT_RE.search(text)
    proc = PROCEDURE_RE.search(text)
    rows = []
    for i, (name, cif) in enumerate(debtors(text)):
        rows.append({
            "id": f"{boe_id}#{i}",
            "companyName": name or None,
            "cif": cif,
            "legalForm": legal_form(name) if name else "",
            "eventType": event,
            "insolvencyType": kind,
            "court": re.sub(r"\s+", " ", court.group(1)).strip() if court else None,
            "courtCity": court.group(2).strip() if court else None,
            "procedureNumber": re.sub(r"\s", "", proc.group(1)) if proc else None,
            "resolutionDate": _resolution_date(text),
            "debtorPowers": ("suspended" if ("suspend" in norm(text) or "suspens" in norm(text)) and "facultades" in norm(text)
                             else "intervened" if "interven" in norm(text) and "facultades" in norm(text) else None),
            "boeTitle": title or None,
            "boePublicationDate": pub_date.isoformat(),
            "boeId": boe_id,
            "boeUrl": TXT_URL.format(boe_id),
        })
    return rows
