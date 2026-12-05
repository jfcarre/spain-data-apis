# BORME Company Events Spain (Actos societarios)

Follow what Spanish companies do, the same day it is published in the official Mercantile Registry Gazette (BORME): capital increases and reductions, moves of registered office, name changes, mergers, demergers, dissolutions and more. One row per event, ready for your CRM, spreadsheet or AI agent.

## Who uses it

- **Sales teams** looking for buying signals: a company that raises capital, moves office or changes its business is a company that is about to spend.
- **Credit risk, banks and insurers** watching dissolutions, capital reductions and registry closures of their clients and suppliers.
- **M&A advisors, lawyers and journalists** tracking mergers, demergers and transformations.

## Event types

Capital increase, capital reduction, registered office change, name change, corporate purpose change or extension, bylaws change, dissolution, extinction, merger, demerger, global transfer of assets, change of legal form, reactivation, registry sheet closed or reopened, bond issue. Officer appointments and removals, sole-shareholder changes and insolvency situations are included as event types only, without any names.

## What you get for each event

| Field | Example |
|---|---|
| `eventType` / `eventLabel` | `capital_increase` / Ampliación de capital |
| `companyName`, `legalForm` | TORRELUCIA EDIFICACIONES SL, SL |
| `province` | CÁCERES |
| `capitalChangeEur`, `resultingCapitalEur` | 656550, 661550 |
| `newAddress`, `newMunicipality` | For registered office changes |
| `newName` | For name changes |
| `details` | The act's text as published (company acts only) |
| `registrySheet`, `registrationDate` | Registry sheet and date of registration |
| `bormePublicationDate`, `bormePdfUrl` | Link to the official PDF |

## How to use it

1. **Daily feed:** leave `Last N bulletins` = 1, pick the event types you care about and add a [schedule](https://docs.apify.com/platform/schedules) from Monday to Friday at 10:00 Madrid time. The BORME is not published at weekends, so a run on Saturday or Sunday would return Friday's events again.
2. **Backfill:** set `From date` and `To date` (up to 366 days).
3. **Filter** by event type, province, legal form or keywords in the company name or details.

## Pricing

Pay per result: you pay for the events you receive, plus a tiny fee per run. Set a maximum cost per run in the run options and the Actor stops when it is reached.

## Data source and privacy

- Source: the BORME, published by the Agencia Estatal Boletín Oficial del Estado (BOE) as open data, reused under Ley 37/2007. Each row links to the official document.
- **Only data about companies is returned.** Acts that name natural persons are reported as an event type without their text, and announcements about individual entrepreneurs are skipped.

---

## En español

Los actos societarios de las empresas españolas el mismo día que se publican en el BORME: ampliaciones y reducciones de capital, cambios de domicilio, de denominación y de objeto social, fusiones, escisiones, disoluciones y extinciones. Filtra por tipo de acto, provincia, forma jurídica o palabras clave. Solo datos de las sociedades, sin nombres de personas.
