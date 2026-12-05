import asyncio
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import concursos  # noqa: E402
from src.main import collect  # noqa: E402

PEOPLE = ["María López", "Pedro Ruiz", "Juan Martín", "Luis Fernández", "LOPEZ", "Gómez"]

E1 = ("Edicto. Doña María López Pérez, Letrada de la Administración de Justicia del Juzgado de lo Mercantil n.º 1 de Madrid, "
      "por el presente, hago saber: 1.º Que en el procedimiento número 1234/2026, con NIG 28079-47-1-2026-0012345, por auto de "
      "fecha 10/11/2026 se ha declarado en concurso voluntario al deudor ACME LOGISTICA, S.L., con CIF B12345678, cuyo centro de "
      "principales intereses lo tiene en Madrid. 2.º Que el deudor conserva las facultades de administración y de disposición de "
      "su patrimonio, pero sometidas éstas a la intervención de la administración concursal. 3.º Que ha sido nombrada "
      "administración concursal la sociedad CONCURSAL ASESORES SLP, con CIF B87654321, representada por Don Pedro Ruiz Gómez.")
E2 = ("Edicto. Don Juan Martín, Letrado de la Administración de Justicia del Tribunal de Instancia de Valencia, Sección de lo "
      "Mercantil, Plaza n.º 2, anuncia: Que en el concurso de acreedores 567/2026 se ha dictado auto de 3 de noviembre de 2026 por "
      "el que se declara el concurso sin masa de la mercantil CONSTRUCCIONES LEVANTE SOCIEDAD LIMITADA, con C.I.F. B-98765432.")
E3 = ("Edicto. Juzgado de Primera Instancia n.º 4 de Toledo. Se ha declarado en concurso consecutivo a Don Luis Fernández Soto, "
      "con DNI 12345678Z, con domicilio en Toledo.")
E4 = ("Juzgado de lo Mercantil número 3 de Barcelona. En el concurso 89/2025 de TEXTILES DEL VALLES SA, con NIF A08123456, se ha "
      "dictado auto de fecha 20-11-2026 por el que se acuerda la conclusión del concurso por insuficiencia de masa activa.")
E5 = ("Juzgado de lo Mercantil n.º 2 de Bilbao. Por auto de 25/11/2026 se ha declarado en concurso necesario a las mercantiles "
      "GRUPO NORTE SL, CIF B11111111, y NORTE SERVICIOS SLU, CIF B22222222, con suspensión de las facultades de administración y "
      "disposición de su patrimonio.")
E6 = ("Juzgado de lo Mercantil n.º 1 de Sevilla. En el concurso 12/2026 de OLIVAR DEL SUR SL, NIF B41000000, se ha acordado la "
      "apertura de la fase de liquidación.")


def html(text):
    return f'<html><body><div id="textoxslt"><p>{text}</p></div><!-- #textoxslt --></body></html>'


def test_declaration_and_admin_firm_skipped():
    rows = concursos.parse_edict(E1, "BOE-B-2026-1", date(2026, 12, 1), "MADRID")
    assert len(rows) == 1
    r = rows[0]
    assert r["companyName"] == "ACME LOGISTICA, S.L" and r["cif"] == "B12345678" and r["legalForm"] == "SL"
    assert r["eventType"] == "declaration" and r["insolvencyType"] == "voluntario"
    assert r["court"].startswith("Juzgado de lo Mercantil") and r["courtCity"] == "Madrid"
    assert r["procedureNumber"] == "1234/2026" and r["resolutionDate"] == "2026-11-10"
    assert r["debtorPowers"] == "intervened"


def test_tribunal_de_instancia_sin_masa():
    (r,) = concursos.parse_edict(E2, "BOE-B-2026-2", date(2026, 12, 1))
    assert r["companyName"] == "CONSTRUCCIONES LEVANTE SOCIEDAD LIMITADA" and r["cif"] == "B98765432"
    assert r["eventType"] == "declaration" and r["insolvencyType"] == "sin_masa"
    assert r["courtCity"] == "Valencia" and r["procedureNumber"] == "567/2026" and r["resolutionDate"] == "2026-11-03"


def test_natural_person_skipped():
    assert concursos.parse_edict(E3, "BOE-B-2026-3", date(2026, 12, 1)) == []


def test_conclusion_multi_debtor_liquidation():
    (r,) = concursos.parse_edict(E4, "BOE-B-2026-4", date(2026, 12, 1))
    assert r["eventType"] == "conclusion" and r["cif"] == "A08123456" and r["companyName"] == "TEXTILES DEL VALLES SA"
    rows = concursos.parse_edict(E5, "BOE-B-2026-5", date(2026, 12, 1))
    assert [x["companyName"] for x in rows] == ["GRUPO NORTE SL", "NORTE SERVICIOS SLU"]
    assert all(x["insolvencyType"] == "necesario" and x["debtorPowers"] == "suspended" for x in rows)
    (r,) = concursos.parse_edict(E6, "BOE-B-2026-6", date(2026, 12, 1))
    assert r["eventType"] == "liquidation_opened" and r["courtCity"] == "Sevilla"


def test_no_people_anywhere():
    rows = []
    for i, e in enumerate([E1, E2, E3, E4, E5, E6]):
        rows += concursos.parse_edict(e, f"BOE-B-2026-{i}", date(2026, 12, 1))
    dumped = json.dumps(rows, ensure_ascii=False)
    for p in PEOPLE:
        assert p not in dumped, p
    assert "CONCURSAL ASESORES" not in dumped


SUMARIO = json.dumps({"data": {"sumario": {"diario": [{"seccion": [
    {"codigo": "3", "nombre": "III. Otras disposiciones", "departamento": [{"nombre": "MINISTERIO", "item": [{"identificador": "BOE-A-2026-9", "titulo": "x"}]}]},
    {"codigo": "4", "nombre": "IV. Administración de Justicia", "departamento": [
        {"nombre": "JUZGADOS DE LO MERCANTIL", "item": [{"identificador": "BOE-B-2026-1", "titulo": "MADRID"},
                                                      {"identificador": "BOE-B-2026-3", "titulo": "TOLEDO"}]}]},
    {"codigo": "5", "nombre": "V. Anuncios", "departamento": [{"nombre": "OTROS", "item": [{"identificador": "BOE-B-2026-99", "titulo": "y"}]}]},
]}]}}})


def test_sumario_and_collect():
    items = concursos.parse_sumario(SUMARIO)
    cands = concursos.candidate_items(items)
    assert [c["id"] for c in cands] == ["BOE-B-2026-1", "BOE-B-2026-3"]
    assert cands[0]["department"] == "JUZGADOS DE LO MERCANTIL"

    async def fetch_text(url, accept_json):
        if "sumario/20261201" in url:
            return SUMARIO
        if "sumario/" in url:
            return None
        return html({"BOE-B-2026-1": E1, "BOE-B-2026-3": E3}.get(url.split("=")[-1], ""))

    out = []

    async def emit(item):
        out.append(item)
        return True

    stats = asyncio.run(collect({"lastBulletins": 1}, fetch_text, emit, date(2026, 12, 1), log=lambda *a: None))
    assert [o["companyName"] for o in out] == ["ACME LOGISTICA, S.L"]
    assert stats == {"bulletins": 1, "edicts": 2, "insolvencyEdicts": 1, "emitted": 1}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
