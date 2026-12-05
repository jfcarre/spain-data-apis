"""Public tenders from the open data ATOM feeds of the Plataforma de Contratación del Sector Público (PLACSP).

Each feed page holds up to 500 entries (newest updates first) and links the next, older page with
<link rel="next">. A tender appears once per update, so callers keep only its latest version.

Winners that are natural persons (self-employed people) are never output by name or ID, and the
contracting authority's contact person, phone and e-mail are not output at all.
"""
from __future__ import annotations

import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime
from zoneinfo import ZoneInfo

FEEDS = {
    "national": "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom",
    "regional": "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/PlataformasAgregadasSinMenores.atom",
}

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "cbcx": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
    "cacx": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
}

STATUSES = {
    "PRE": "Prior notice", "PUB": "Open for bids", "EV": "Under evaluation", "ADJ": "Awarded",
    "RES": "Resolved (contract signed)", "ANUL": "Cancelled", "DES": "Void (no valid bids)",
}
CONTRACT_TYPES = {
    "1": "Supplies", "2": "Services", "3": "Works", "21": "Public services management",
    "22": "Services concession", "31": "Public works concession", "32": "Works concession",
    "40": "Public-private partnership", "7": "Special administrative", "8": "Private", "50": "Patrimonial",
    "999": "Other",
}
PROCEDURES = {
    "1": "Open", "2": "Restricted", "3": "Negotiated without publicity", "4": "Negotiated with publicity",
    "5": "Competitive dialogue", "6": "Minor contract", "7": "Based on framework agreement",
    "8": "Design contest", "9": "Simplified open", "10": "Innovation partnership",
    "11": "Based on innovation partnership", "12": "Dynamic purchasing system",
    "13": "Competitive procedure with negotiation", "100": "Internal rules", "999": "Other",
}

# NUTS 2021 -> (region, province). Level-2 codes give the region only.
REGIONS = {
    "ES11": "Galicia", "ES12": "Principado de Asturias", "ES13": "Cantabria", "ES21": "País Vasco",
    "ES22": "Comunidad Foral de Navarra", "ES23": "La Rioja", "ES24": "Aragón", "ES30": "Comunidad de Madrid",
    "ES41": "Castilla y León", "ES42": "Castilla-La Mancha", "ES43": "Extremadura", "ES51": "Cataluña",
    "ES52": "Comunitat Valenciana", "ES53": "Illes Balears", "ES61": "Andalucía", "ES62": "Región de Murcia",
    "ES63": "Ceuta", "ES64": "Melilla", "ES70": "Canarias",
}
PROVINCES = {
    "ES111": "A Coruña", "ES112": "Lugo", "ES113": "Ourense", "ES114": "Pontevedra", "ES120": "Asturias",
    "ES130": "Cantabria", "ES211": "Araba/Álava", "ES212": "Gipuzkoa", "ES213": "Bizkaia", "ES220": "Navarra",
    "ES230": "La Rioja", "ES241": "Huesca", "ES242": "Teruel", "ES243": "Zaragoza", "ES300": "Madrid",
    "ES411": "Ávila", "ES412": "Burgos", "ES413": "León", "ES414": "Palencia", "ES415": "Salamanca",
    "ES416": "Segovia", "ES417": "Soria", "ES418": "Valladolid", "ES419": "Zamora", "ES421": "Albacete",
    "ES422": "Ciudad Real", "ES423": "Cuenca", "ES424": "Guadalajara", "ES425": "Toledo", "ES431": "Badajoz",
    "ES432": "Cáceres", "ES511": "Barcelona", "ES512": "Girona", "ES513": "Lleida", "ES514": "Tarragona",
    "ES521": "Alicante/Alacant", "ES522": "Castellón/Castelló", "ES523": "Valencia/València",
    "ES531": "Illes Balears", "ES532": "Illes Balears", "ES533": "Illes Balears", "ES611": "Almería",
    "ES612": "Cádiz", "ES613": "Córdoba", "ES614": "Granada", "ES615": "Huelva", "ES616": "Jaén",
    "ES617": "Málaga", "ES618": "Sevilla", "ES620": "Murcia", "ES630": "Ceuta", "ES640": "Melilla",
    "ES703": "Santa Cruz de Tenerife", "ES704": "Las Palmas", "ES705": "Las Palmas", "ES706": "Santa Cruz de Tenerife",
    "ES707": "Santa Cruz de Tenerife", "ES708": "Las Palmas", "ES709": "Santa Cruz de Tenerife",
}

COMPANY_ID_RE = re.compile(r"^[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]$")
COMPANY_NAME_RE = re.compile(
    r"\b(S\.?\s?L\.?(?:U|P|L|NE)?|S\.?\s?A\.?U?|S\.?\s?COOP|SOCIEDAD|COOPERATIVA|U\.?T\.?E\.?|UNION TEMPORAL|FUNDACION|"
    r"ASOCIACION|AYUNTAMIENTO|CONSORCIO|LIMITED|LTD|GMBH|INC|S\.?R\.?L|S\.?P\.?A|B\.?V|SAS|SARL|AG|AIE|SAT|"
    r"CB|C\.B\.|S\.?C\.?P?|AGRUPACION|EMPRESA|ENTIDAD|CORPORACION|GRUPO|COMPANY|CORP)\b\.?",
    re.I,
)


def _q(path: str) -> str:
    """'cac:Party/cbc:Name' -> ElementTree path with full namespaces."""
    def one(step: str) -> str:
        if ":" not in step:
            return step
        pre, local = step.split(":", 1)
        return f"{{{NS[pre]}}}{local}"
    return "/".join(one(s) for s in path.split("/"))


def _find(el, path: str):
    return el.find(_q(path)) if el is not None else None


def _text(el, path: str) -> str | None:
    node = _find(el, path)
    if node is None or node.text is None:
        return None
    value = re.sub(r"\s+", " ", html.unescape(node.text).replace("\xa0", " ")).strip()
    return value or None


def _num(el, path: str) -> float | None:
    value = _text(el, path)
    try:
        return round(float(value), 2) if value is not None else None
    except ValueError:
        return None


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text or "") if unicodedata.category(c) != "Mn").upper()


def is_company(party_id: str | None, name: str | None) -> bool:
    pid = (party_id or "").replace("-", "").replace(" ", "").upper()
    if pid.startswith("ES") and len(pid) == 11:
        pid = pid[2:]
    if pid and COMPANY_ID_RE.match(pid):
        return True
    if pid and re.match(r"^[0-9XYZKLM]\d{7}[A-Z]$", pid):
        return False  # DNI / NIE: a natural person
    return bool(name and COMPANY_NAME_RE.search(_plain(name)))


def parse_feed(data: bytes) -> tuple[list[ET.Element], str | None]:
    """(entries, url of the next, older page)."""
    root = ET.fromstring(data)
    entries = root.findall(_q("atom:entry"))
    nxt = None
    for link in root.findall(_q("atom:link")):
        if link.get("rel") == "next" and link.get("href"):
            nxt = link.get("href")
    return entries, nxt


def entry_updated(entry: ET.Element) -> datetime | None:
    value = _text(entry, "atom:updated")
    try:
        dt = datetime.fromisoformat(value) if value else None
    except ValueError:
        return None
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("Europe/Madrid"))
    return dt


def _authority(status: ET.Element) -> dict:
    located = _find(status, "cacx:LocatedContractingParty")
    party = _find(located, "cac:Party")
    nif = code = None
    for pid in party.findall(_q("cac:PartyIdentification/cbc:ID")) if party is not None else []:
        value = (pid.text or "").strip().upper()
        if not value:
            continue
        # Platform IDs are often DIR3 codes ("A01004623"), which look like a company CIF but end in a digit.
        if pid.get("schemeName") == "NIF" or (COMPANY_ID_RE.match(value) and (value[0] in "PQS" or value[-1].isalpha())):
            nif = nif or value
        else:
            code = code or value
    parents = []
    node = _find(located, "cacx:ParentLocatedParty")
    while node is not None:
        name = _text(node, "cac:PartyName/cbc:Name")
        if name and name not in parents:
            parents.append(name)
        node = _find(node, "cacx:ParentLocatedParty")
    return {
        "contractingAuthority": _text(party, "cac:PartyName/cbc:Name"),
        "contractingAuthorityNif": nif,
        "contractingAuthorityCode": code,
        "authorityHierarchy": parents or None,
        "authorityCity": _text(party, "cac:PostalAddress/cbc:CityName"),
        "authorityPostalCode": _text(party, "cac:PostalAddress/cbc:PostalZone"),
        "authorityWebsite": _text(party, "cbc:WebsiteURI"),
    }


def _awards(status: ET.Element) -> dict:
    winners, results, amount_net, amount_gross, award_dates, bids = [], [], 0.0, 0.0, [], []
    any_amount = False
    for res in status.findall(_q("cac:TenderResult")):
        lot = _text(res, "cac:AwardedTenderedProject/cbc:ProcurementProjectLotID")
        net = _num(res, "cac:AwardedTenderedProject/cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount")
        gross = _num(res, "cac:AwardedTenderedProject/cac:LegalMonetaryTotal/cbc:PayableAmount")
        when = _text(res, "cbc:AwardDate") or _text(res, "cac:Contract/cbc:IssueDate")
        n_bids = _text(res, "cbc:ReceivedTenderQuantity")
        for wp in res.findall(_q("cac:WinningParty")) or [None]:
            name = _text(wp, "cac:PartyName/cbc:Name") if wp is not None else None
            pid = _text(wp, "cac:PartyIdentification/cbc:ID") if wp is not None else None
            company = wp is not None and is_company(pid, name)
            results.append({
                "lot": lot,
                "winnerName": name if company else None,
                "winnerNif": (pid.upper() if pid else None) if company else None,
                "winnerIsNaturalPerson": (not company) if wp is not None else None,
                "awardedAmountWithoutTaxEur": net,
                "awardedAmountWithTaxEur": gross,
                "awardDate": when,
                "bidsReceived": int(n_bids) if n_bids and n_bids.isdigit() else None,
                "sme": _text(res, "cbc:SMEAwardedIndicator") == "true" if _text(res, "cbc:SMEAwardedIndicator") else None,
            })
            if company and name and name not in winners:
                winners.append(name)
        if net is not None:
            amount_net += net
            any_amount = True
        if gross is not None:
            amount_gross += gross
        if when:
            award_dates.append(when)
        if n_bids and n_bids.isdigit():
            bids.append(int(n_bids))
    return {
        "winners": winners or None,
        "awardedAmountWithoutTaxEur": round(amount_net, 2) if any_amount else None,
        "awardedAmountWithTaxEur": round(amount_gross, 2) if any_amount and amount_gross else None,
        "awardDate": max(award_dates) if award_dates else None,
        "bidsReceived": max(bids) if bids else None,
        "awards": results or None,
    }


def parse_entry(entry: ET.Element, source: str) -> dict | None:
    status = _find(entry, "cacx:ContractFolderStatus")
    if status is None:
        return None
    project = _find(status, "cac:ProcurementProject")
    process = _find(status, "cac:TenderingProcess")
    status_code = _text(status, "cbcx:ContractFolderStatusCode")
    type_code = _text(project, "cbc:TypeCode")
    proc_code = _text(process, "cbc:ProcedureCode")
    nuts = _text(project, "cac:RealizedLocation/cbc:CountrySubentityCode")
    cpvs = []
    for c in project.findall(_q("cac:RequiredCommodityClassification/cbc:ItemClassificationCode")) if project is not None else []:
        code = (c.text or "").strip()
        if code and code not in cpvs:
            cpvs.append(code)
    deadline_date = _text(process, "cac:TenderSubmissionDeadlinePeriod/cbc:EndDate")
    deadline_time = _text(process, "cac:TenderSubmissionDeadlinePeriod/cbc:EndTime")
    deadline = f"{deadline_date}T{deadline_time}" if deadline_date and deadline_time else deadline_date
    notices = [d.text.strip() for d in status.findall(_q("cacx:ValidNoticeInfo/cacx:AdditionalPublicationStatus/cacx:AdditionalPublicationDocumentReference/cbc:IssueDate")) if d.text]
    funding = [(f.text or "").strip() for f in status.findall(_q("cac:TenderingTerms/cbc:FundingProgramCode"))]
    duration = _find(project, "cac:PlannedPeriod/cbc:DurationMeasure")
    link = entry.find(_q("atom:link"))
    updated = entry_updated(entry)
    return {
        "id": _text(entry, "atom:id"),
        "tenderId": _text(status, "cbc:ContractFolderID"),
        "title": _text(project, "cbc:Name") or _text(entry, "atom:title"),
        "status": status_code,
        "statusLabel": STATUSES.get(status_code or ""),
        "contractType": CONTRACT_TYPES.get(type_code or "", type_code),
        "procedure": PROCEDURES.get(proc_code or "", proc_code),
        **_authority(status),
        "budgetWithoutTaxEur": _num(project, "cac:BudgetAmount/cbc:TaxExclusiveAmount"),
        "budgetWithTaxEur": _num(project, "cac:BudgetAmount/cbc:TotalAmount"),
        "estimatedValueEur": _num(project, "cac:BudgetAmount/cbc:EstimatedOverallContractAmount"),
        "cpvCodes": cpvs or None,
        "nutsCode": nuts,
        "region": REGIONS.get((nuts or "")[:4]),
        "province": PROVINCES.get(nuts or ""),
        "placeOfPerformance": _text(project, "cac:RealizedLocation/cbc:CountrySubentity"),
        "submissionDeadline": deadline,
        "durationValue": float(duration.text) if duration is not None and duration.text and re.match(r"^\d+(\.\d+)?$", duration.text.strip()) else None,
        "durationUnit": duration.get("unitCode") if duration is not None else None,
        "lots": len(status.findall(_q("cac:ProcurementProjectLot"))) or None,
        "euFunded": any(f in ("EU", "PRTR") for f in funding) if funding else None,
        "firstPublished": min(notices) if notices else None,
        **_awards(status),
        "url": link.get("href") if link is not None else None,
        "source": source,
        "updatedAt": updated.isoformat() if updated else None,
    }
