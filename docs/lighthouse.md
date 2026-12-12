# Lighthouse audit

**Live site, 11 Dec 2026** (https://transit-pulse-eta.vercel.app, same mobile profile):

| Page | Performance | Accessibility | Best practices | SEO | Largest paint | Blocking time |
|---|---|---|---|---|---|---|
| Briefing | 100 | 100 | 100 | 100 | 0.9 s | 40 ms |
| Ridership | 100 | 100 | 100 | 100 | 0.9 s | 50 ms |
| Training | 100 | 100 | 100 | 100 | 0.9 s | 30 ms |
| **Live map** | **65** | 100 | 100 | 100 | 1.0 s | 10,410 ms |

The map's blocking time is the same software-WebGL effect described below. The table that follows
is the earlier run against a local production build.

Run on 11 Dec 2026 against the production build (`npm run build && npm start`), using
Lighthouse's default mobile profile (emulated Moto G-class phone, simulated slow 4G, 4x CPU
slowdown) in headless Chrome. The desktop row uses the desktop preset.

| Page | Performance | Accessibility | Best practices | SEO | First paint | Blocking time | Layout shift |
|---|---|---|---|---|---|---|---|
| Briefing (mobile) | 100 | 100 | 100 | 100 | 0.8 s | 0 ms | 0 |
| Briefing (desktop) | 100 | 100 | 100 | 100 | 0.2 s | 0 ms | 0 |
| Ridership | 100 | 100 | 100 | 100 | 0.8 s | 10 ms | 0 |
| Routes & fleet | 99 | 100 | 100 | 100 | 0.9 s | 120 ms | 0 |
| Anomalies | 100 | 100 | 100 | 100 | 0.8 s | 0 ms | 0 |
| Data quality | 100 | 100 | 100 | 100 | 0.8 s | 0 ms | 0 |
| How it works | 100 | 100 | 100 | 100 | 0.8 s | 0 ms | 0 |
| **Live map** | **36** | 100 | 100 | 100 | 5.0 s | 6,030 ms | 0 |

## The live map scores low on performance

It loads a WebGL map (MapLibre) and a deck.gl overlay, about 450 KB of JavaScript, and replays
roughly 40,000 positions. In this lab setup the page is rendered by software WebGL under a 4x
CPU slowdown, which exaggerates the cost; a phone with a GPU will do better. This was not
measured on a real device, so treat 36 as a worst case, not a typical result.

I tried deferring the map until the page was idle. First paint fell from 5.0 s to 0.8 s, but the
page shifted as the map appeared (layout shift 0.59) and the performance score did not improve,
so I kept the simpler version. The map opens three simulated hours in so it is populated on arrival.

## What the audit found and what changed

- Low-contrast text on route pills, links and sidebar headings: darkened.
- Headings that skipped a level on two pages: fixed.
- A missing favicon logged a console error: added one.
- Remaining notice: Lighthouse flags missing source maps in third-party map libraries. Not a defect in this code.

## Reproduce

```bash
cd web && npm run build && npm start -- -p 3111
npx lighthouse http://localhost:3111/ --only-categories=performance,accessibility,best-practices,seo
```

Scores vary a few points between runs. The raw JSON reports (about 600 KB each) are not committed.
