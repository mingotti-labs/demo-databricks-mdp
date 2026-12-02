## MODIFIED Requirements

### Requirement: Market climate dashboard
A dashboard "Market Climate Monitor" SHALL read the gold tables of its target's catalog and have four pages in this order,
each with a date defaulting to the latest day with a climate row:
*Overview* (the "Climate as of" date, the latest
date of each input, a traffic light per climate with its yes count, then the light history, the P/E, Fed
target (with the hike and cut periods shaded) and S&P 500 trend charts, then the answers table, which shows for each
answer the day it was measured on, the same day as the lights); *Climate Deep Dive* (a period choice of 1W, 30D, 3M, 6M,
12M and YTD defaulting to 30D, a sector map and a company map, then the day's index row, the 10 members
with the largest and the 10 with the smallest effect with their "without" ratio, the members left out with
their reason, all members filterable by sector and use, and the checks that the member rows add up to the
index row); *Sector Deep Dive* (a sector selector, the sector's P/E against the index P/E, the index P/E
without the sector, the sector's members by effect, and a company map of the chosen sector with the same period choice);
and *Company Deep Dive* (a company selector and range selector, the last close, change on the day,
52-week high and low, the close with Bollinger bands of 20 days and 2 standard deviations, and the steps from
price and filing to the trailing and the 10-year inflation-adjusted P/E). Sector SHALL come from
`silver_domain_investments.company` by `company_id`.

A map SHALL draw one tile per sector or company: tile area in proportion to market value on the period's last day, colour
by the price change over the period (red down, green up, full colour at 10% either way), and on each tile large enough the
name (the trading symbol for a company), the change and the P/E on 10-year inflation-adjusted earnings ("n/a" when there is
none). The period SHALL end on the latest valuation day on or before the dashboard's date and start on the latest
valuation day on or before the period's start (YTD: the last day of the previous year). A sector's change SHALL be the
market-value-weighted price change of its members; its P/E SHALL be over its members used by the index. On Climate Deep
Dive, the company map SHALL show the companies of the sector clicked in the sector map, and a hint to click one until a
sector is clicked.

#### Scenario: Checking a light
- **WHEN** the user opens Climate Deep Dive for the latest day
- **THEN** the member sums shown equal the index row and the largest effects explain the ratio

#### Scenario: Pages in reading order
- **WHEN** the dashboard is generated
- **THEN** its pages are Overview, Climate Deep Dive, Sector Deep Dive and Company Deep Dive, in this order

#### Scenario: Answers carry their day
- **WHEN** the user sets the date at the top to a Sunday
- **THEN** the answers table shows only the answers of the latest climate day on or before it, with that day in "Measured on"

#### Scenario: Clicking a sector
- **WHEN** the user clicks the Information Technology tile in the sector map
- **THEN** the company map shows only Information Technology companies, laid out to fill the map

#### Scenario: Changing the period
- **WHEN** the user picks 3M
- **THEN** the tiles are coloured by the change since the latest valuation day on or before three months before the end day

### Requirement: Company Deep Dive in every monitor dashboard
The Market Climate Monitor and the Strategy Monitor dashboards SHALL each have the same *Company Deep Dive* page (a company
selector and a range selector, the last close, change on the day, 52-week high and
low, the close with Bollinger bands, and the steps to the trailing and 10-year inflation-adjusted P/E), built from one
shared definition, and the dashboard's as-of date SHALL drive the page's date-dependent datasets as it does on the Market
Climate Monitor. The Inflation-Deflation Monitor and the Currency Monitor SHALL not have the page.

#### Scenario: The same page in every dashboard
- **WHEN** the monitor dashboards are generated
- **THEN** the Market Climate and Strategy dashboards each have a page named company-deep-dive with
  identical widgets, and the Inflation-Deflation and Currency Monitors have none

#### Scenario: The date at the top moves the page
- **WHEN** a user changes the as-of date of the Strategy Monitor
- **THEN** the Company Deep Dive shows the figures of the latest day on or before it
