# Spain Insolvencies (Concursos de acreedores)

Every Spanish company that enters insolvency proceedings, the day the court edict is published in the Official State Gazette (BOE). Company name, tax ID (CIF), court, procedure number, type of proceedings and phase, ready for your risk system, CRM or AI agent.

## Who uses it

- **Credit risk, trade credit insurers and finance teams** that need to know at once when a client or supplier files for insolvency.
- **Lawyers and insolvency professionals** looking for new proceedings and creditors to advise.
- **Debt collection and distressed-asset buyers** following liquidations.

## What you get for each company

| Field | Example |
|---|---|
| `companyName`, `cif`, `legalForm` | ACME LOGISTICA, S.L, B12345678, SL |
| `eventType` | `declaration`, `liquidation_opened`, `conclusion`, `creditors_agreement`, `restructuring_plan`, `other` |
| `insolvencyType` | `voluntario`, `necesario`, `consecutivo`, `sin_masa` |
| `court`, `courtCity` | Juzgado de lo Mercantil n.º 1 de Madrid, Madrid |
| `procedureNumber` | 1234/2026 |
| `resolutionDate` | Date of the court order |
| `debtorPowers` | `intervened` or `suspended` |
| `boePublicationDate`, `boeUrl` | Link to the official edict |

## How to use it

1. **Daily feed:** leave `Last N bulletins` = 1 and add a [schedule](https://docs.apify.com/platform/schedules) from Monday to Saturday at 10:00 Madrid time. The BOE is not published on Sundays.
2. **Backfill:** set `From date` and `To date` (up to 366 days).
3. **Filter** by event type, court city or keywords in the company name.

## Pricing

Pay per result: you pay for the companies you receive, plus a tiny fee per run.

## Data source and privacy

- Source: Section IV (Administración de Justicia) of the BOE, published by the Agencia Estatal Boletín Oficial del Estado as open data, reused under Ley 37/2007. Each row links to the official edict.
- **Only legal entities are returned.** Debtors who are natural persons, court clerks and insolvency administrators are never output. Fields are extracted automatically from free text; always check the official edict before acting on it.

---

## En español

Las empresas españolas que entran en concurso de acreedores, el mismo día que el BOE publica el edicto: nombre, CIF, juzgado, número de procedimiento, tipo de concurso y fase. Filtra por ciudad del juzgado, tipo de evento o palabras clave. Solo personas jurídicas, sin datos personales.
