import asyncio
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import concursal  # noqa: E402
from src.main import collect  # noqa: E402

DAY = date(2026, 12, 4)
PEOPLE = ["EVA MARTINEZ CUENCA", "ANDRES SANCHEZ MAGRO", "PODADERA", "76878385B", "ADRIAN DOMINGUEZ",
          "FRANCISCO CABRERA", "COLLARES", "JUAN PEREZ", "Francisco Gil", "MARIA BROCE"]

ALBACETE = ("Situación concursal. Procedimiento concursal 681/2025. FIRME: SI, Fecha de resolución 12/12/2025. Auto de "
            "declaración de concurso. Voluntario. Juzgado: num. 0 JUZGADO DE LO MERCANTIL NUMERO 1 DE ALBACETE. Juez: EVA "
            "MARTINEZ CUENCA. Resoluciones: 1.- Declarar en estado de CONCURSO SIN MASA a la entidad TRANSPORTESGALOALBA SL, "
            "con CIF B02169795, y con domicilio en Calle Gabriel Piqueras n. 8 de La Gineta.(Albacete). 2.- El pasivo que "
            "resulta de la documentación presentada por la deudora es el siguiente: 246.228,20 euros.3.- Procédase a. "
            "Situación concursal. Procedimiento concursal 681/2025. FIRME: SI, Fecha de resolución 11/02/2026. Auto de "
            "conclusión del concurso. Insuficiencia de la masa activa. Juzgado: num. 0 JUZGADO DE LO MERCANTIL NUMERO 1 DE "
            "ALBACETE. Juez: EVA MARTINEZ CUENCA. Extinción. Datos registrales. T 1234 , F 56, S 8, H AB 12345, I/A 4 (27.11.26).")
MADRID = ("Ceses/Dimisiones. Adm. Unico: ADRIAN DOMINGUEZ CALVENTE. Situación concursal. Procedimiento concursal 26/2026. "
          "Fecha de resolución 12/01/2026. Nombramiento de administradores. Juzgado: num. 0 SECCION DE LO MERCANTIL DEL "
          "TRIBUNAL DE INSTANCIA DE MADRID. PLAZA Nº 2. Juez: ANDRES SANCHEZ MAGRO. Administrador Concursal. Fecha "
          "12/01/2026, NIF/CIF 76878385B. PODADERA TEJADA ENCARNACION. Situación concursal. Procedimiento concursal 26/2026. "
          "FIRME: No, Fecha de resolución 19/01/2026. Auto de apertura de la fase de liquidación. Juzgado: num. 0 SECCION DE "
          "LO MERCANTIL DEL TRIBUNAL DE INSTANCIA DE MADRID. PLAZA Nº 2. Juez: ANDRES SANCHEZ MAGRO. Resoluciones: Se acuerda "
          "la suspensión de las facultades de administración y disposición. Datos registrales. S 8 , H M 123456, I/A 9 (27.11.26).")
ELCHE = ("Situación concursal. Procedimiento concursal 13/2026. FIRME: No, Fecha de resolución 20/01/2026. Auto de "
         "declaración de concurso. Necesario. Juzgado: num. 0 SECCION DE LO MERCANTIL DEL TRIBUNAL DE INSTANCIA DE "
         "ALACANT/ALICANTE. PLAZA Nº 3 CON SEDE EN ELX/ELCHE. Juez: FRANCISCO CABRERA TOMAS. Resoluciones: Se nombra "
         "administración concursal a CONCURSAL ASESORES SLP, con CIF B87654321. Datos registrales. H A 99999 (27.11.26).")
MURCIA = ("Situación concursal. Procedimiento concursal 360/2013. Fecha de resolución 22/10/2013. Sentencia de calificación "
          "del concurso. Culpable. Juzgado: num. 2 JUZGADO DE LO MERCANTIL DE MURCIA. Juez: MARIA BROCE. Resoluciones: Se "
          "declaran como personas afectadas por la calificación a Francisco Gil. Datos registrales. H MU 1 (27.11.26).")
ALMERIA = ("Situación concursal. Procedimiento concursal 99/2026. FIRME: NO, Fecha de resolución 17/11/2026. Auto de "
           "declaración de concurso. Voluntario. Juzgado: num. 0 SECCION DE LO MERCANTIL DEL TRIBUNAL DE INSTANCIA PLAZA Nº 2 "
           "DE ALMERIA. Juez: JUAN PEREZ. Resoluciones: 1.- Se declara en concurso de acreedores sin masa2.- Carácter "
           "voluntario. 3.- Cifra del pasivo: 40.453,16 Euros4.- La resolución no afecta a las facultades. Datos registrales. "
           "H AL 5 (27.11.26).")
PERSON = ("Situación concursal. Procedimiento concursal 5/2026. Fecha de resolución 01/11/2026. Auto de declaración de "
          "concurso. Consecutivo. Juzgado: num. 0 JUZGADO DE LO MERCANTIL NUMERO 1 DE SEVILLA. Juez: X. Datos registrales. "
          "H SE 1 (27.11.26).")

PARAGRAPHS = ["549001 - TRANSPORTESGALOALBA SL.", ALBACETE, "549002 - HABITUALDATA SOCIEDAD LIMITADA EN LIQUIDACION.", MADRID,
              "549003 - CALZADOS DEL VINALOPO SA.", ELCHE, "549004 - CONSTRUCCIONES SEGURA SL.", MURCIA,
              "549005 - WOW POPS SOCIEDAD LIMITADA.", ALMERIA, "549006 - JUAN PEREZ GOMEZ.", PERSON,
              "549007 - OTRA EMPRESA SL.", "Ampliación de capital. Capital: 3.000,00 Euros. Datos registrales. H AB 2 (27.11.26)."]


def rows():
    return concursal.parse_insolvencies(PARAGRAPHS, "BORME-A-2026-233-02", "ALBACETE", DAY)


def test_declaration_and_conclusion():
    r = [x for x in rows() if x["companyName"] == "TRANSPORTESGALOALBA SL"]
    assert len(r) == 2
    d, c = r
    assert d["eventType"] == "declaration" and d["insolvencyType"] == "voluntario" and d["noAssets"] is True
    assert d["cif"] == "B02169795" and d["liabilitiesEur"] == 246228.20 and d["final"] is True
    assert d["procedureNumber"] == "681/2025" and d["resolutionDate"] == "2025-12-12"
    assert d["court"] == "JUZGADO DE LO MERCANTIL NUMERO 1 DE ALBACETE" and d["courtCity"] == "Albacete"
    assert d["resolution"] == "Auto de declaración de concurso. Voluntario"
    assert d["registrySheet"] == "AB 12345" and d["legalForm"] == "SL"
    assert c["eventType"] == "conclusion" and c["resolution"] == "Auto de conclusión del concurso. Insuficiencia de la masa activa"
    assert c["resolutionDate"] == "2026-02-11"


def test_tribunal_de_instancia_formats():
    by = {}
    for x in rows():
        by.setdefault(x["companyName"], []).append(x)
    a, l = by["HABITUALDATA SOCIEDAD LIMITADA EN LIQUIDACION"]
    assert a["eventType"] == "administrator_appointed" and a["courtCity"] == "Madrid" and a["final"] is None
    assert a["court"] == "SECCION DE LO MERCANTIL DEL TRIBUNAL DE INSTANCIA DE MADRID. PLAZA Nº 2"
    assert l["eventType"] == "liquidation_opened" and l["debtorPowers"] == "suspended" and l["final"] is False
    assert a["legalForm"] == "SL"
    (e,) = by["CALZADOS DEL VINALOPO SA"]
    assert e["courtCity"] == "Alacant/Alicante" and e["insolvencyType"] == "necesario"
    assert e["cif"] is None  # the CIF in the text belongs to the insolvency administrator
    (m,) = by["CONSTRUCCIONES SEGURA SL"]
    assert m["eventType"] == "classification" and m["courtCity"] == "Murcia" and m["court"].endswith("(Nº 2)")
    (w,) = by["WOW POPS SOCIEDAD LIMITADA"]
    assert w["courtCity"] == "Almeria" and w["liabilitiesEur"] == 40453.16 and w["noAssets"] is True


def test_people_never_output():
    out = rows()
    assert "JUAN PEREZ GOMEZ" not in {x["companyName"] for x in out}
    assert "OTRA EMPRESA SL" not in {x["companyName"] for x in out}
    dumped = json.dumps(out, ensure_ascii=False)
    for p in PEOPLE:
        assert p not in dumped, p
    assert "CONCURSAL ASESORES" not in dumped and "B87654321" not in dumped
    assert len(out) == 7


SUMARIO = json.dumps({"data": {"sumario": {"diario": [{"seccion": [{"codigo": "A", "item": [
    {"identificador": "BORME-A-2026-233-02", "titulo": "ALBACETE"}]}]}]}}})


def test_collect_filters():
    html = "<div id='textoxslt'>" + "".join(f"<p>{p}</p>" for p in PARAGRAPHS) + "</div>"

    async def fetch_text(url, accept_json):
        if "sumario/20261204" in url:
            return SUMARIO
        if "sumario/" in url:
            return None
        return html

    async def fetch_bytes(url):
        return None

    def run(inp):
        out = []

        async def emit(item):
            out.append(item)
            return True

        asyncio.run(collect(inp, fetch_text, fetch_bytes, emit, date(2026, 12, 5), log=lambda *a: None))
        return out

    assert len(run({"lastBulletins": 1})) == 7
    assert [x["companyName"] for x in run({"eventTypes": ["declaration"], "maxResolutionAgeDays": 60})] == ["WOW POPS SOCIEDAD LIMITADA"]
    assert {x["courtCity"] for x in run({"courtCities": ["madrid"]})} == {"Madrid"}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
