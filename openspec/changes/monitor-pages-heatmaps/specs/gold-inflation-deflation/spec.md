## MODIFIED Requirements

### Requirement: Inflation-Deflation Monitor dashboard
A dashboard "Inflation-Deflation Monitor" SHALL read the target's catalog and show, as of a date defaulting to the latest
day with a rating, on a first page named *Overview*: the rating and its label with the four stars, the rating's history,
one chart per star with the line it is compared with, the real interest rate over time, the answers with their reasons and
the date of each input; and on a second page the eight commodity benchmarks against their 200-day averages. It SHALL have
no Company Deep Dive page.

#### Scenario: Reading the rating
- **WHEN** the user opens the dashboard
- **THEN** the rating shown equals the latest `rating` row of `monitor_daily_signal`

#### Scenario: Pages
- **WHEN** the dashboard is generated
- **THEN** its pages are Overview and Commodities Deep Dive (and the global filters page), and none is named company-deep-dive
