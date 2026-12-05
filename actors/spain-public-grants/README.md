# Spanish Grants & Subsidies Tracker (BDNS)

Every new call for public grants in Spain in one daily feed, from the National Grants Database (Base de Datos Nacional de Subvenciones, BDNS): State, regional and local administrations. Budget, who can apply, application dates, sectors, regions, NextGenerationEU funds, regulatory bases and official documents. Ready for your CRM, newsletter or AI agent.

## Who uses it

- **Grant consultants and gestorías** that need every new call for their clients' sector and region, the day it is registered.
- **SMEs and startups** looking for funding for digitalisation, hiring, R&D, energy or exports.
- **Associations, foundations and town councils** tracking calls they can apply to.

## What you get for each call

| Field | Example |
|---|---|
| `bdnsCode`, `title`, `url`, `pdfUrl` | 947120, Ayudas para la adopción de inteligencia artificial en pymes |
| `administration`, `grantingAdministration`, `grantingBody` | state, MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL, RED.ES |
| `budgetEur`, `callType`, `instruments`, `purpose` | 1500000, Concurrencia competitiva |
| `applicationsOpen`, `applicationStart`, `applicationEnd`, `applicationEndText` | true, 2026-12-10, 2027-01-31 |
| `beneficiaryTypes`, `beneficiaryCategories` | PYME Y PERSONAS FÍSICAS…, ["sme", "self_employed"] |
| `sectorCodes`, `sectorSections` (CNAE-2025), `sectors`, `regions` | ["62"], ["K"], PROGRAMACIÓN Y CONSULTORÍA INFORMÁTICA, ES - ESPAÑA |
| `nextGenerationEU`, `euFunds`, `stateAid` | true |
| `regulatoryBases`, `regulatoryBasesUrl`, `officialJournalUrls`, `documents` | links to the bases, the official journal and the call's documents |

## How to use it

1. **Daily feed:** keep `What to return` = New since my previous run and add a [schedule](https://docs.apify.com/platform/schedules) every day. Each run returns only the calls registered since the previous one. Give each saved search its own `Memory name`.
2. **One-off search:** choose Last N days (up to 31).
3. **Filter** by calls anyone eligible can apply to (most calls each day are direct grants earmarked for a named organisation), who can apply, administration, region, sector (CNAE-2025 section or division), keywords, budget, open calls only or NextGenerationEU funds.

## Pricing

Pay per result: you pay for the calls you receive, plus a tiny fee per run.

## Data source

- Origen de los datos: Intervención General de la Administración del Estado (Base de Datos Nacional de Subvenciones, infosubvenciones.es), reused under Ley 37/2007. The IGAE does not sponsor or endorse this Actor. Each row links to the official page; the data is dynamic and may be corrected after it is read.
- Only calls for grants are returned. Grants awarded to beneficiaries (concesiones) are not read. Always check the official call before applying.

---

## En español

Todas las convocatorias de subvenciones nuevas de España en un feed diario, desde la Base de Datos Nacional de Subvenciones: Estado, comunidades autónomas y entidades locales. Presupuesto, quién puede pedirla, plazos, sectores, regiones, fondos NextGenerationEU y documentos oficiales. Filtra por región, sector o palabra clave.
