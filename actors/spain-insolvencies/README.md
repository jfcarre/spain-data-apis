# Spain Insolvencies (Concursos de acreedores)

Every Spanish company in insolvency proceedings, from the official Mercantile Registry Gazette (BORME). Declarations, liquidations, conclusions, creditors' agreements and more, with court, procedure number, order date and, when the court publishes them, the company's tax ID (CIF) and its liabilities. Ready for your risk system, CRM or AI agent.

## Who uses it

- **Credit risk, trade credit insurers and finance teams** that need to know when a client or supplier is in insolvency.
- **Lawyers and insolvency professionals** looking for new proceedings and creditors to advise.
- **Debt collection and distressed-asset buyers** following liquidations and closures.

## What you get for each court order

| Field | Example |
|---|---|
| `companyName`, `cif`, `legalForm`, `province` | TRANSPORTES EJEMPLO SL, B12345678, SL, ALBACETE |
| `eventType` | `declaration`, `liquidation_opened`, `conclusion`, `creditors_agreement`, `administrator_appointed`, `classification`… |
| `resolution` | Auto de declaración de concurso. Voluntario |
| `insolvencyType`, `noAssets`, `microenterpriseProcedure` | voluntario, true, false |
| `liabilitiesEur` | 246228.2 (when stated in the order) |
| `debtorPowers` | `intervened` or `suspended` (when stated) |
| `procedureNumber`, `final`, `resolutionDate` | 681/2025, true, 2025-12-12 |
| `court`, `courtCity` | JUZGADO DE LO MERCANTIL NUMERO 1 DE ALBACETE, Albacete |
| `registrySheet`, `bormePublicationDate`, `bormePdfUrl` | Link to the official BORME |

## How to use it

1. **Daily feed:** leave `Last N bulletins` = 1, set `Maximum age of the court order` = 180 and add a [schedule](https://docs.apify.com/platform/schedules) from Monday to Friday at 10:00 Madrid time.
2. **Backfill:** set `From date` and `To date` (up to 366 days).
3. **Filter** by event type, province, court city or keywords in the company name.

The BORME publishes a court order once the Mercantile Registry records it, usually some weeks after the order. It sometimes registers much older orders: use `Maximum age of the court order` to skip them.

## Pricing

Pay per result: you pay for the court orders you receive, plus a tiny fee per run.

## Data source and privacy

- Source: "Situación concursal" entries of BORME Section A, published by the Agencia Estatal Boletín Oficial del Estado as open data, reused under Ley 37/2007. Each row links to the official PDF.
- **Only companies are returned.** Individual entrepreneurs, judges, insolvency administrators and anyone named in the court's text are never output, and the court's free text itself is not output. Fields are extracted automatically; always check the official source before acting on it.

---

## En español

Todas las empresas españolas en concurso de acreedores, desde el BORME: declaraciones, liquidaciones, conclusiones, convenios y más, con juzgado, número de procedimiento, fecha del auto y, cuando el juzgado los publica, el CIF y el pasivo. Filtra por tipo de evento, provincia, ciudad del juzgado o palabras clave. Solo empresas, sin datos personales.
