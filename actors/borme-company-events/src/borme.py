"""Parsing of BORME Section A (Actos inscritos) to extract newly incorporated companies.

Only data about the legal entity is returned. Everything that names a natural person
(administrators, sole shareholders, auditors) is dropped before any field is extracted.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import unicodedata
from datetime import date

SUMARIO_URL = "https://www.boe.es/datosabiertos/api/borme/sumario/{:%Y%m%d}"
TXT_URL = "https://www.boe.es/diario_borme/txt.php?id={}"
PDF_URL = "https://www.boe.es/borme/dias/{d:%Y}/{d:%m}/{d:%d}/pdfs/{doc}.pdf"

DOC_ID_RE = re.compile(r"BORME-A-\d{4}-\d+-\d+")
HEADER_RE = re.compile(r"^(\d{4,7}) - (.+?)\.?$")
CONSTITUTION_RE = re.compile(r"^Constituci[oó]n\b")
# Acts after which personal data can appear. Fields are only read from the text before them.
PERSONAL_CUT_RE = re.compile(
    r"\b(?:Nombramientos|Ceses/Dimisiones|Reelecciones|Declaraci[oó]n de unipersonalidad"
    r"|Socio [uú]nico|Datos registrales)\b"
)
LABELS = ["Comienzo de operaciones", "Objeto social", "Domicilio", "Capital"]
MONEY_RE = re.compile(r"(\d{1,3}(?:\.\d{3})*,\d{2})\s*Euros")
REGISTRY_RE = re.compile(r"Datos registrales\.(.*?)\(\s*(\d{1,2})\.(\d{1,2})\.(\d{2})\)", re.S)
SHEET_RE = re.compile(r"\bH\s+([A-Z]{1,3}\s*\d+)")
START_RE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{2})")

PDF_NOISE_RE = re.compile(
    r"^(?:BOLET[IÍ]N OFICIAL DEL REGISTRO MERCANTIL|N[uú]m\. \d+ .*P[aá]g\. \d+|cve: BORME-|"
    r"SECCI[OÓ]N PRIMERA|Empresarios|Actos inscritos|https?://www\.boe\.es|Verificable en)"
)

LEGAL_FORMS = [
    ("SOCIEDAD LIMITADA PROFESIONAL", "SLP"),
    ("SOCIEDAD LIMITADA NUEVA EMPRESA", "SLNE"),
    ("SOCIEDAD LIMITADA LABORAL", "SLL"),
    ("SOCIEDAD LIMITADA UNIPERSONAL", "SLU"),
    ("SOCIEDAD LIMITADA", "SL"),
    ("SOCIEDAD ANONIMA UNIPERSONAL", "SAU"),
    ("SOCIEDAD ANONIMA", "SA"),
    ("SOCIEDAD COOPERATIVA", "COOP"),
    ("S COOP", "COOP"),
    ("SCOOP", "COOP"),
    ("SLNE", "SLNE"),
    ("SLP", "SLP"),
    ("SLL", "SLL"),
    ("SLU", "SLU"),
    ("SAU", "SAU"),
    ("SL", "SL"),
    ("SA", "SA"),
]

# Broad sectors, matched as word prefixes on the accent-free, lower-case corporate purpose
# (so "formacion" does not fire inside "informacion" or "transformacion").
SECTORS: dict[str, list[str]] = {
    "hospitality": ["hosteleria", "restaura", "bares", "cafeter", "hotel", "alojamiento", "catering", "apartamentos turistic", "servicios de bebidas"],
    "construction": ["construccion", "obras", "reforma", "edificios", "edificacion", "albanil", "fontaner", "electricidad", "instalaciones electricas", "instalacion de sistemas", "revestimiento", "mamposteria", "demolicion", "cubiertas"],
    "real_estate": ["inmobiliari", "inmuebles", "arrendamiento de inmuebles", "alquiler de inmuebles", "promocion inmobiliaria"],
    "retail_trade": ["comercio al por menor", "comercio al por mayor", "venta al por", "comercio electronico", "tienda", "supermercado", "importacion", "exportacion", "distribucion de"],
    "technology": ["software", "informatic", "tecnolog", "desarrollo de aplicaciones", "programacion informatica", "programas informaticos", "inteligencia artificial", "plataforma digital", "telecomunicacion", "comercio electronico"],
    "professional_services": ["consultor", "asesor", "gestoria", "abogad", "juridic", "contab", "arquitect", "ingenieria", "auditor"],
    "marketing_media": ["marketing", "publicidad", "relaciones publicas", "agencia de comunicacion", "diseno grafico", "audiovisual", "fotografia", "eventos", "telemarketing", "call center"],
    "transport_logistics": ["transporte", "logistic", "mensajeria", "almacenaje", "mudanza"],
    "health": ["actividades sanitarias", "servicios sanitarios", "centro sanitario", "clinica", "medic", "odontolog", "fisioterap", "farmac", "psicolog", "veterinari", "enfermeria", "ortoped"],
    "education": ["formacion", "ensenanza", "academia", "educacion", "escuela", "cursos", "tutores"],
    "agriculture_food": ["agricol", "agricultura", "agropecuari", "cultivo", "ganader", "explotacion agraria", "alimentacion", "alimentos", "alimenticios", "panader", "pasteler", "carnicos", "pesca", "semillas"],
    "industry": ["fabricacion", "industrial", "manufactura", "taller", "mecanizado", "metalurg", "carpinter", "cerrajer", "madera", "confeccion", "textil"],
    "security": ["seguridad privada", "sistemas de seguridad", "vigilancia", "alarmas"],
    "energy": ["energia", "fotovolta", "renovable", "energia solar", "placas solares", "paneles solares", "eolic"],
    "holding_finance": ["tenencia", "participaciones", "holding", "inversion", "valores mobiliarios", "financier", "seguros"],
    "personal_services": ["peluquer", "barberia", "estetica", "limpieza de edificios", "limpieza general", "servicios de limpieza", "cuidado de personas", "lavanderia", "gimnasio", "actividades deportivas"],
}
_SECTOR_RES = {s: re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")") for s, words in SECTORS.items()}
REGISTRY_SUFFIX_RE = re.compile(r"\s*\(R\.\s*M\.[^)]*\)\s*$", re.I)
MUNICIPALITY_PARTICLES = {"de", "del", "la", "las", "los", "el", "y", "i", "d'", "l'", "dels", "les"}


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text).lower()).strip()


# ---------------------------------------------------------------- sumario

def parse_sumario(text: str) -> list[tuple[str, str]]:
    """Return [(document id, province)] for Section A of a daily sumario (JSON or XML)."""
    if not text:
        return []
    docs: list[tuple[str, str]] = []
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        sumario = (data.get("data") or {}).get("sumario") or {}
        diarios = sumario.get("diario") or []
        for diario in diarios if isinstance(diarios, list) else [diarios]:
            secciones = diario.get("seccion") or []
            for sec in secciones if isinstance(secciones, list) else [secciones]:
                if str(sec.get("codigo", "")).upper() != "A":
                    continue
                items = _collect_items(sec)
                for item in items:
                    doc = str(item.get("identificador", ""))
                    if DOC_ID_RE.fullmatch(doc):
                        docs.append((doc, str(item.get("titulo", "")).strip()))
    if not docs:
        # XML or an unexpected layout: fall back to finding the ids and their titles in the raw text.
        for m in re.finditer(r'(BORME-A-\d{4}-\d+-\d+)"?\s*>?\s*(?:<titulo>([^<]+)</titulo>)?', text):
            docs.append((m.group(1), (m.group(2) or "").strip()))
    seen: set[str] = set()
    unique = []
    for doc, prov in docs:
        if doc not in seen:
            seen.add(doc)
            unique.append((doc, prov))
    return unique


def _collect_items(node) -> list[dict]:
    """Items can sit directly under the section or under 'departamento'/'emisor' levels."""
    out: list[dict] = []
    if isinstance(node, list):
        for n in node:
            out += _collect_items(n)
    elif isinstance(node, dict):
        if "identificador" in node:
            out.append(node)
        else:
            for value in node.values():
                if isinstance(value, (list, dict)):
                    out += _collect_items(value)
    return out


# ---------------------------------------------------------------- documents to paragraphs

def paragraphs_from_html(page: str) -> list[str]:
    body = page
    if 'id="textoxslt"' in body:
        body = body.split('id="textoxslt"', 1)[1]
        body = body.split("<!-- #textoxslt -->", 1)[0]
    out = []
    for chunk in re.findall(r"<(?:h\d|p)[^>]*>(.*?)</(?:h\d|p)>", body, re.S | re.I):
        t = html_lib.unescape(re.sub(r"<[^>]+>", " ", chunk))
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            out.append(t)
    return out


def paragraphs_from_pdf_text(text: str) -> list[str]:
    """Rebuild [header, body, header, body, ...] from the line-wrapped text of a PDF."""
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and not PDF_NOISE_RE.match(ln)]
    out: list[str] = []
    body: list[str] = []
    for ln in lines:
        if HEADER_RE.match(ln) and " - " in ln[:12]:
            if body and out:
                out.append(" ".join(body))
            body = []
            out.append(ln)
        elif out and not body and not out[-1].endswith("."):
            # A long company name wrapped onto a second line.
            out[-1] = out[-1] + " " + ln
        elif out:
            body.append(ln)
    if body and out:
        out.append(" ".join(body))
    return out


# ---------------------------------------------------------------- announcements

def _field(text: str, label: str) -> str:
    others = "|".join(re.escape(x) for x in LABELS if x != label)
    m = re.search(rf"{re.escape(label)}:\s*(.+?)(?=\.?\s*(?:{others}):|$)", text, re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip(" .") if m else ""


def clean_name(name: str) -> str:
    """Drop the registry note some registries append, e.g. 'ACME SOCIEDAD LIMITADA(R.M. MAHON)'."""
    return REGISTRY_SUFFIX_RE.sub("", name).strip(" .")


def balance_parens(text: str) -> str:
    missing = text.count("(") - text.count(")")
    return text + ")" * missing if missing > 0 else text


def municipality_from(address: str) -> str:
    m = re.search(r"\(([^()]+(?:\([^()]*\))?)\)\s*$", address)
    if not m:
        return ""
    out = []
    for i, w in enumerate(m.group(1).strip().lower().split()):
        bare = w.strip("()")
        if i and bare in MUNICIPALITY_PARTICLES and not w.startswith("("):
            out.append(w)
            continue
        apos = re.match(r"^(\(?)([dl])'(.+)$", w)
        if apos:
            lead, letter, rest = apos.groups()
            letter = letter.upper() if (i == 0 or lead) else letter
            out.append(f"{lead}{letter}'" + re.sub(r"(^|-)([a-zñç])", lambda x: x.group(1) + x.group(2).upper(), rest))
            continue
        out.append(re.sub(r"(^|[-(])([a-zñç])", lambda x: x.group(1) + x.group(2).upper(), w))
    return " ".join(out)


def legal_form(name: str) -> str:
    plain = re.sub(r"[.,]", "", strip_accents(name).upper())
    plain = re.sub(r"\s+", " ", plain).strip()
    plain = re.sub(r"\s+EN (?:LIQUIDACION|CONCURSO|DISOLUCION)$", "", plain)
    for long, short in LEGAL_FORMS:
        if plain.endswith(" " + long) or plain == long:
            return short
    return ""


def sectors_for(purpose: str) -> list[str]:
    p = norm(purpose)
    return [s for s, rx in _SECTOR_RES.items() if rx.search(p)]


def _date_from_parts(d: str, m: str, y: str) -> str | None:
    try:
        return date(2000 + int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def parse_constitutions(paragraphs: list[str], doc_id: str, province: str, pub_date: date) -> list[dict]:
    results = []
    for i in range(len(paragraphs) - 1):
        head = HEADER_RE.match(paragraphs[i])
        body = paragraphs[i + 1]
        if not head or not CONSTITUTION_RE.match(body):
            continue
        cut = PERSONAL_CUT_RE.search(body)
        acts = body[: cut.start()] if cut else body

        start = _field(acts, "Comienzo de operaciones")
        sm = START_RE.search(start)
        address = balance_parens(_field(acts, "Domicilio"))
        cap = MONEY_RE.search(_field(acts, "Capital"))
        reg = REGISTRY_RE.search(body)
        sheet = SHEET_RE.search(reg.group(1)) if reg else None
        name = clean_name(head.group(2))
        purpose = _field(acts, "Objeto social")

        results.append({
            "id": f"{doc_id}#{head.group(1)}",
            "companyName": name,
            "legalForm": legal_form(name),
            "province": province,
            "municipality": municipality_from(address),
            "address": address,
            "shareCapitalEur": float(cap.group(1).replace(".", "").replace(",", ".")) if cap else None,
            "corporatePurpose": purpose,
            "sectors": sectors_for(purpose),
            "startOfOperations": _date_from_parts(*sm.groups()) if sm else None,
            "registrationDate": _date_from_parts(*reg.groups()[1:]) if reg else None,
            "registrySheet": re.sub(r"\s+", " ", sheet.group(1)) if sheet else None,
            "bormePublicationDate": pub_date.isoformat(),
            "bormeAnnouncementNumber": int(head.group(1)),
            "bormeDocumentId": doc_id,
            "bormePdfUrl": PDF_URL.format(d=pub_date, doc=doc_id),
        })
    return results
