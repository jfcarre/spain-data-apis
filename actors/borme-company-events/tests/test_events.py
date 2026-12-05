import asyncio
import io
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import borme, events  # noqa: E402
from src.main import collect  # noqa: E402

PDF = (ROOT / "tests" / "fixtures" / "BORME-A-2015-27-10.pdf").read_bytes()
PERSON_NAMES = ["PANIAGUA SANCHEZ", "LOPEZ COLLAZOS", "SANTIAGO CERVERA", "ZORRIQUETA", "GARCIA URETA",
                "PEREZ GARCIA JUAN", "LOPEZ RUIZ ANA", "MARTIN GOMEZ PEDRO"]

HTML = """<html><body><div id="textoxslt">
<h5>200001 - NORTE SOLAR SL.</h5>
<p>Ceses/Dimisiones. Adm. Unico: PEREZ GARCIA JUAN. Nombramientos. Adm. Unico: LOPEZ RUIZ ANA. Ampliación de capital. Capital: 97.000,00 Euros. Resultante Suscrito: 100.000,00 Euros. Cambio de domicilio social. AV SEVERO OCHOA 45 (HOSPITALET DE LLOBREGAT (L'). Datos registrales. T 1, L 1, F 1, S 8, H B 1, I/A 4 (24.11.26).</p>
<h5>200002 - MARTIN GOMEZ PEDRO.</h5>
<p>Empresario Individual. Datos registrales. T 1, L 1, F 2, S 8, H B 2, I/A 1 (24.11.26).</p>
<h5>200003 - VIEJA FABRICA SA.</h5>
<p>Cambio de denominación social. NUEVA FABRICA SA. Fusión por absorción. Sociedades absorbidas: TALLER SUR SL. Disolución. Voluntaria. Extinción. Declaración de unipersonalidad. Socio único: MARTIN GOMEZ PEDRO. Datos registrales. T 2, L 2, F 3, S 8, H B 3, I/A 9 (25.11.26).</p>
<h5>200004 - CONSTRUCCIONES DEL SUR SOCIEDAD LIMITADA(R.M. MAHON).</h5>
<p>Reducción de capital. Importe reducción: 1.000,00 Euros. Resultante Suscrito: 2.000,00 Euros. Cierre provisional hoja registral por baja en el índice de Entidades Jurídicas. Datos registrales. T 3, L 3, F 4, S 8, H IM 4, I/A 2 (25.11.26).</p>
</div><!-- #textoxslt --></body></html>"""

SUMARIO = json.dumps({"data": {"sumario": {"diario": [{"seccion": [
    {"codigo": "A", "item": [{"identificador": "BORME-A-2026-230-08", "titulo": "BARCELONA"}]}]}]}}})


def parse_html():
    return events.parse_events(borme.paragraphs_from_html(HTML), "BORME-A-2026-230-08", "BARCELONA", date(2026, 12, 1))


def test_sample_pdf_has_no_personal_data():
    from pypdf import PdfReader
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(PDF)).pages)
    rows = events.parse_events(borme.paragraphs_from_pdf_text(text), "BORME-A-2015-27-10", "CÁCERES", date(2015, 2, 10))
    kinds = Counter(r["eventType"] for r in rows)
    assert kinds["capital_increase"] == 3 and kinds["address_change"] == 4 and kinds["name_change"] == 1
    dumped = json.dumps(rows, ensure_ascii=False)
    for name in PERSON_NAMES + ["Adm. ", "Socio"]:
        assert name not in dumped, name
    inc = next(r for r in rows if r["companyName"] == "TORRELUCIA EDIFICACIONES Y URBANIZACIONES SL")
    assert inc["capitalChangeEur"] == 656550.0 and inc["resultingCapitalEur"] == 661550.0


def test_html_events():
    rows = parse_html()
    by = {(r["companyName"], r["eventType"]): r for r in rows}
    assert ("NORTE SOLAR SL", "officer_removal") in by and by[("NORTE SOLAR SL", "officer_removal")]["details"] is None
    assert by[("NORTE SOLAR SL", "capital_increase")]["resultingCapitalEur"] == 100000.0
    assert by[("NORTE SOLAR SL", "address_change")]["newMunicipality"] == "Hospitalet de Llobregat (L')"
    assert by[("VIEJA FABRICA SA", "name_change")]["newName"] == "NUEVA FABRICA SA"
    assert by[("VIEJA FABRICA SA", "merger")]["details"] == "Sociedades absorbidas: TALLER SUR SL"
    assert by[("VIEJA FABRICA SA", "dissolution")]["details"] == "Voluntaria"
    assert ("VIEJA FABRICA SA", "extinction") in by
    red = by[("CONSTRUCCIONES DEL SUR SOCIEDAD LIMITADA", "capital_reduction")]
    assert red["capitalChangeEur"] == 1000.0 and red["legalForm"] == "SL"
    assert ("CONSTRUCCIONES DEL SUR SOCIEDAD LIMITADA", "registry_closure") in by
    assert not any(r["companyName"] == "MARTIN GOMEZ PEDRO" for r in rows), "individual entrepreneurs are skipped"
    dumped = json.dumps(rows, ensure_ascii=False)
    for name in PERSON_NAMES:
        assert name not in dumped, name


def test_collect_with_type_filter():
    async def fetch_text(url, accept_json):
        if "sumario/20261201" in url:
            return SUMARIO
        if "txt.php" in url:
            return HTML
        return None

    async def fetch_bytes(url):
        return None

    out = []

    async def emit(item):
        out.append(item)
        return True

    asyncio.run(collect({"eventTypes": ["capital_increase", "capital_reduction"]}, fetch_text, fetch_bytes, emit,
                        date(2026, 12, 1), log=lambda *a: None))
    assert sorted(o["eventType"] for o in out) == ["capital_increase", "capital_reduction"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
