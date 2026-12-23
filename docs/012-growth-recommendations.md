---
status: current
created: 2026-06-01
updated: 2026-12-23
---

# 012 - Growth Recommendations Advisor

> **TL;DR** — An audit score per country with the fixes that gain most, and a feed that lists the
> best of them with pricing advice. Rules on stored data only, no AI. MCP: `aso_aso_check` and
> `growth_recommendations`.

**Prerequisites**: [003 - Keyword Analysis](003-keyword-analysis.md), [006 - Metadata Editor + Cross-Loc](006-metadata-editor.md), [009 - Reviews Theme Classifier](009-reviews-theme-classifier.md), [010 - Keyword Intelligence](010-keyword-intelligence.md), [011 - Apple Search Ads Analytics](011-apple-search-ads-analytics.md)
**Related**: [001 - Pricing System](001-pricing-system.md)

## Overview

Two pages turn stored data into advice, with rules only: no AI, no request to Apple.

- **ASO Check** scores the listing per country and names the fixes that gain most ([spec 035](specs/035-audit-score-per-country.md)).
- **Growth Advisor** lists the best of these fixes together with pricing advice.

## ASO Check

**Backend**: `services/aso_check/` — `service.py` loads, `audit.py` checks single locales, `score.py` rates countries (both pure)
**API**: `GET /apps/{app_id}/aso-check`, MCP `aso_aso_check` (adds Search Ads coverage) · **Frontend**: `pages/AsoCheckPage.tsx`

### Score per country

One score for the home store of each language the app has. It is our own estimate, not Apple's.

| Part | Weight | How |
|---|---|---|
| Rankings | 40 | The [visibility score](003-keyword-analysis.md#keyword-ranking-tracker) of the checked keywords |
| Listing | 40 | Mean of two shares: popularity of the tracked keywords that some field covers, and used characters of name, subtitle and keywords (repeats, spaces and filler words count as unused) |
| Competition | 20 | 100 minus the difficulty, averaged by popularity |

- A part without data is left out, listed in `missing` and labelled "Partial". It is never 0.
- A keyword without a stored popularity is not scored; `unchecked` counts it. The rank refresh measures it.
- The average over countries uses rough size tiers (`app/data/market_weights.py`): US 10, China and Japan 5, seven more 2, the rest 1.
  They are our judgement. Apple publishes billings per region only ([2025 figures](https://www.apple.com/newsroom/2026/06/app-store-ecosystem-reaches-1-point-4-trillion-usd-as-developers-thrive-globally/)).

### Top fixes

At most five per country, at most three per rule, the highest gain first. Gain = popularity × (1 − difficulty) of the keywords covered.
An unknown difficulty counts as 0 here, and is left out of the Competition part.

| Code | Fix |
|---|---|
| `keyword-room` | A complete new keyword field: the old one without waste, filled with whole tracked keywords while they fit 100 characters |
| `extra-locale` | Another language the store reads without keywords yet, filled with what is left. Never `en-GB`, which 115 stores show as their main text, and never the language of a larger market (`en-US` for Japan) |
| `term-not-covered` | A keyword with searches for which no room is left |

Nothing is applied. While `keywords_editable` is false, the field changes only with a new version.

### Checks per locale

Empty, over-long and underused fields, bad or missing links, and for the keyword field: `kw-duplicate`, `kw-redundant` (already in name or
subtitle), `kw-spaces`, `kw-filler`, `kw-repeated-locale` (a store reads the word twice, in two of its languages; only
for languages that `extra-locale` could suggest there). Hints of severity
`info` can be hidden in the browser; one comes back when its text changes.

## Growth Advisor

**Service**: `backend/app/services/growth/recommendations.py`
**API**: `GET /apps/{app_id}/growth/recommendations`, MCP `growth_recommendations`
**Frontend**: `pages/GrowthPage.tsx`, hook `useGrowthRecommendations(appId)`; schema `app/schemas/growth.py`

| Rule | Category | Fires when |
|---|---|---|
| `listing_recommendations` | keywords | A country has an audit fix: its best one, for up to three countries, ordered by gain × market size |
| `LocalizedUsdPricingRule` | pricing | Stores with much lower income pay the same USD price as the US |
| `MissingPricingCacheRule` | pricing | A product has no stored prices |

To add a pricing rule, subclass `PricingRecommendationRule` and add it to the service. Other advice is a function from loaded data to
`GrowthRecommendationOut`, called in `recommendations_for_app`. Nothing is stored: every request computes the list again.
