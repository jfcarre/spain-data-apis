# Spanish Public Tenders Tracker (PLACSP)

Every Spanish public tender in one clean daily feed: the national Public Sector Procurement Platform (PLACSP) plus the regional platforms aggregated into it. Title, contracting authority, budget, CPV codes, place, deadline and, once awarded, the winning company and amount. Ready for your bid pipeline, CRM or AI agent.

## Who uses it

- **Companies that bid for public contracts** (IT, construction, cleaning, consulting, health…) that want only the tenders in their sector and region, every morning.
- **Tender consultants and bid writers** monitoring opportunities for several clients.
- **Sales and market intelligence teams** tracking who wins which contracts and for how much.

## What you get for each tender

| Field | Example |
|---|---|
| `title`, `tenderId`, `url` | Habilitación de aparcamiento inteligente…, 3090_OBRAS/2025/10, official page |
| `status`, `statusLabel` | `PUB` Open for bids, `EV`, `ADJ` Awarded, `RES`, `ANUL`… |
| `contractType`, `procedure` | Works, Open |
| `contractingAuthority`, `contractingAuthorityNif`, `contractingAuthorityCode` (DIR3 or platform code), `authorityHierarchy`, `authorityCity` | Ayuntamiento de…, P3103800C |
| `budgetWithoutTaxEur`, `budgetWithTaxEur`, `estimatedValueEur` | 226848.42 |
| `cpvCodes` | ["45110000", "45233252"] |
| `nutsCode`, `region`, `province`, `placeOfPerformance` | ES220, Comunidad Foral de Navarra, Navarra |
| `submissionDeadline`, `firstPublished`, `durationValue`, `durationUnit`, `lots`, `euFunded` | 2026-12-20T14:00:00 |
| `winners`, `awardedAmountWithoutTaxEur`, `awardDate`, `bidsReceived`, `awards` (per lot) | GAS NATURAL COMERCIALIZADORA, S.A. |

## How to use it

1. **Daily feed:** keep `What to return` = New since my previous run and add a [schedule](https://docs.apify.com/platform/schedules) every day. Each run returns only what the platform published since the previous one, so you receive every tender once, with no gaps and no repeats, even when the platform publishes a few days late. Give each saved search its own `Memory name`.
2. **One-off pull:** choose Last N days of updates (up to 7).
3. **Filter** by CPV codes, provinces or regions, keywords, contract type, budget and status. By default you get only tenders still open for bids.
4. **Award monitoring:** choose the statuses Awarded and Resolved to see who won each contract.

## Pricing

Pay per result: you pay for the tenders you receive, plus a tiny fee per run.

## Data source and privacy

- Source: open data syndication of the Plataforma de Contratación del Sector Público. Origen de los datos: Ministerio de Hacienda. Reused under Ley 37/2007. Each row links to the official page.
- Winners who are natural persons (self-employed people) are never output by name or ID, only flagged as such. Contact persons, phone numbers and e-mails are not output. Always check the official tender documents before bidding.

---

## En español

Todas las licitaciones públicas de España en un feed diario: la Plataforma de Contratación del Sector Público y las plataformas autonómicas agregadas. Título, órgano de contratación, presupuesto, CPV, lugar, plazo y, cuando se adjudica, la empresa ganadora y el importe. Filtra por CPV, provincia, presupuesto o palabra clave.
