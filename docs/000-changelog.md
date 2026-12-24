---
status: current
created: 2026-04-26
updated: 2026-12-24
---

# 000 - Changelog

> **TL;DR** — Reverse-chronological record of what shipped, newest under `[Unreleased]`.
> Consult it to find when a feature landed and which doc covers it; each entry links
> out. Nothing to do unless you are about to cut a release.

## [Unreleased]

### Fixed — a clone changes RevenueCat only if you saw the box (2026-12-24)
- "Update RevenueCat" counts only when it is on the screen and ticked; if the clone preview fails, the dialog now says so ([bug 167](bugs/167-a-clone-can-ask-for-a-revenuecat-swap-you-never-saw.md)).

### Fixed — a subscription apply names planned price changes (2026-12-24)
- If another price is already planned in App Store Connect for a country you apply a price to, the result names the country and the date ([bug 166](bugs/166-subscription-apply-is-silent-about-a-planned-change.md)).

### Fixed — an apply names the countries it skipped (2026-12-24)
- After a price apply, the Pricing page names each skipped country with the reason and offers to send those prices anyway; after an outage, the failure and the countries not tried are named first ([bug 165](bugs/165-web-page-hides-prices-that-start-later.md)).

### Fixed — "Sync Price Tiers" loads old lists again (2026-12-24)
- Lists of possible App Store prices that are empty or older than 30 days are loaded again; an empty answer from Apple no longer replaces a full list ([bug 164](bugs/164-cached-price-lists-are-never-loaded-again.md)).

### Fixed — a RevenueCat app of another project is named (2026-12-24)
- After a new project ID, the settings and the connection test say when the saved app is not in the project; cached RevenueCat lists of the old project are dropped ([bug 161](bugs/161-revenuecat-project-change-keeps-the-old-app.md)).

### Fixed — the swap checklist waits for failed Apple steps (2026-12-24)
- If a step in App Store Connect failed, the MCP swap tools say not to change the app yet, also without RevenueCat ([bug 157](bugs/157-swap-checklist-says-ship-although-apple-steps-failed.md)).

### Fixed — a clone retry keeps in-app purchase prices set by hand (2026-12-24)
- If the new in-app purchase already has other prices, a retry changes none and names the countries ([bug 156](bugs/156-iap-clone-retry-replaces-prices-set-by-hand.md)).

### Fixed — a price apply stops when Apple is down (2026-12-23)
- Applying or cloning subscription prices stops at the first failure that means an outage and names the countries not tried ([bug 154](bugs/154-price-writes-keep-trying-during-an-outage.md)).

### Fixed — a clone retry compares prices (2026-12-23)
- A country where the new subscription has another price than the old one is named, and the old product stays on sale ([bug 152](bugs/152-clone-retry-keeps-a-different-price.md)).

### Fixed — "Force" is for one price (2026-12-23)
- A forced price no longer passes its force on to the next price of that country, and the confirmation names the forced countries with their prices ([bug 145](bugs/145-force-switch-survives-a-new-price.md)).

### Fixed — RevenueCat questions say what customers notice (2026-12-23)
- Archiving an offering or entitlement, deleting a package and attaching products to an entitlement name the item and the effect on customers ([bug 128](bugs/128-revenuecat-questions-understate-the-effect.md)).

### Fixed — Apple Ads campaigns stay with their owner's app (2026-12-23)
- A sync no longer links a campaign to another user's copy of the app, and no longer fails when two users have it ([bug 126](bugs/126-ads-sync-links-campaigns-to-another-users-app.md)).

### Fixed — an opened clone shows your choices (2026-12-23)
- The clone dialog shows the reference name and the RevenueCat choice of an unfinished clone, not its defaults ([bug 124](bugs/124-an-opened-clone-shows-the-wrong-name-and-revenuecat-choice.md)).

### Fixed — the ±50% check covers prices that start later (2026-12-23)
- Where a subscription's only price at Apple starts later, a new price is compared with it ([bug 121](bugs/121-no-price-band-where-the-price-starts-later.md)).

### Fixed — prices name the plan (2026-12-23)
- For a subscription that also sells the monthly plan, a price apply and the list of possible prices name the upfront plan ([bug 120](bugs/120-price-writes-and-price-points-name-no-plan.md)).

### Fixed — the old product waits for the whole monthly plan (2026-12-23)
- A clone takes the old subscription off sale only when the new one sells the monthly plan in all its countries; up to five missing ones are named. If the old product still sells the plan afterwards, the step says so, and a retry runs only the archive ([bug 119](bugs/119-archive-checks-the-monthly-plan-by-price-only.md)).

### Fixed — a copy before every migration (2026-12-23)
- The local SQLite database is copied to `aso_light.db.before-migration-…` before its version changes; the first copy of each of the last three versions and the newest one stay. `alembic downgrade base` is refused while the database holds an account ([bug 118](bugs/118-a-migration-can-empty-the-database-without-a-backup.md)).
- Copies of a database are ignored by git.

### Fixed — "Block" works where the money was spent (2026-12-23)
- "Block" on the Paid Search overview adds the search term to the ad group that paid for it, no longer to the first enabled campaign ([bug 111](bugs/111-block-can-hit-the-wrong-campaign.md)).

### Fixed — a deleted product takes its price versions along (2026-12-23)
- Deleting a subscription or in-app purchase also deletes its saved price versions, and a clone cannot be retried once its old product was deleted here ([bug 109](bugs/109-deleted-product-leaves-price-versions.md), [bug 132](bugs/132-a-clone-retry-can-use-the-wrong-source.md)).

### Fixed — settings that were not saved (2026-12-23)
- RevenueCat settings can be changed without entering the key again, and the RevenueCat app can be cleared ([bug 107](bugs/107-settings-that-report-success-but-do-nothing.md)).
- The availability page shows whether Apple turns on new countries automatically and links to App Store Connect. The switch it had was never sent. `available_in_new_territories` is no longer part of the update (REST and `availability_update`).

### Fixed — removed product texts are deleted at Apple (2026-12-23)
- Removing a language of a subscription or in-app purchase and saving now deletes its text in App Store Connect, after a question that names the languages ([bug 106](bugs/106-removed-product-text-is-not-deleted.md)).

### Fixed — three more dialogs keep what you typed (2026-12-23)
- Renaming a subscription or a group, and choosing languages in "Fix missing locales", are no longer reset by a refresh in the background ([bug 105](bugs/105-four-more-dialogs-lose-typed-text.md)).

### Fixed — a cloned free trial keeps its country (2026-12-23)
- A clone takes an offer's country from Apple's own field and reports an offer without a readable one instead of creating it without a country ([bug 103](bugs/103-clone-sends-free-trial-without-its-country.md)).

### Fixed — suggested keyword fields keep the spelling of words (2026-12-23)
- "Fußball" and "ύπνος" are no longer rewritten, and "l'eau" no longer leaves a lone "l" in the field or drops a good proposal ([bug 099](bugs/099-packed-keywords-have-altered-spelling.md)).

### Fixed — Hindi, Thai and Tamil words tracked from the metadata grid stay whole (2026-12-23)
- A word keeps the vowel sign at its end ([bug 098](bugs/098-metadata-grid-cuts-hindi-words.md)). Planned price changes of a cloned in-app purchase were fixed with bug 087 ([bug 100](bugs/100-iap-clone-drops-scheduled-price-changes.md)).

### Fixed — after a rejection, the rejected name and subtitle are edited (2026-12-23)
- A metadata sync picks the app info record that can be edited instead of the live one ([bug 095](bugs/095-rejected-app-info-edits-the-live-record.md)).

### Fixed — the gaps grid tells "not checked" from "unranked" (2026-12-23)
- A keyword whose rank was never checked in a country is no longer marked as missing there, and the grid has pages, so that many keywords no longer slow it down ([bug 092](bugs/092-gaps-grid-shows-unchecked-as-unranked.md)).

### Fixed — organic ranks beside Search Ads results name their country (2026-12-23)
- The rank is the one of the campaign's country instead of the newest from any country ([bug 091](bugs/091-paid-organic-join-mixes-countries.md), [bug 139](bugs/139-paid-organic-table-mixes-countries.md)).

### Fixed — a swap retry says when RevenueCat is no longer connected (2026-12-23)
- The retry stays unfinished instead of reporting success, and a stored RevenueCat key that cannot be read has its own message ([bug 089](bugs/089-swap-retry-hides-a-missing-revenuecat-key.md)).

### Fixed — a cloned in-app purchase gets its prices from Apple (2026-12-23)
- Cloning or swapping an in-app purchase copies its prices, planned changes and base territory from Apple, without a sync first. Prices or a screenshot that cannot be copied are an error instead of a silent skip ([bug 087](bugs/087-iap-clone-without-prices-reports-success.md)).

### Fixed — experiments can be started from the app (2026-12-23)
- An approved experiment shows Start instead of Stop, and Stop only while it runs. Submit, start and stop confirm what happened ([bug 086](bugs/086-experiments-page-cannot-start-a-test.md)).

### Fixed — a metadata sync keeps what you save meanwhile (2026-12-23)
- A text or language saved while a sync is running no longer goes back to the old state in the editor ([bug 082](bugs/082-metadata-sync-can-restore-old-text.md)).

### Fixed — free trials stop at an outage (2026-12-23)
- If Apple stops answering while free trials are applied, the apply stops and says which countries were not tried (five by name, then a count) ([bug 079](bugs/079-free-trial-apply-keeps-trying-in-an-outage.md)).

### Fixed — a rate limit no longer hangs a page (2026-12-23)
- If Apple or RevenueCat asks for a pause of more than a minute, the request stops at once and says when to try again ([bug 075](bugs/075-apple-retry-after-has-no-limit.md)).

### Fixed — an unreadable answer from Apple is explained (2026-12-23)
- A success that carries no readable data gives a clear message instead of a bare server error. A change that may have gone through is not sent twice ([bug 074](bugs/074-a-non-json-apple-success-is-a-raw-500.md)).

### Fixed — applying in-app purchase prices leaves the rest alone (2026-12-23)
- An apply keeps the base territory chosen at Apple instead of setting it to the US, and writes nothing when no price was accepted. A territory named twice in one request is refused ([bug 072](bugs/072-iap-apply-with-nothing-accepted-still-replaces-the-schedule.md)).

### Fixed — a cloned subscription gets the prices Apple holds (2026-12-23)
- Cloning or swapping a subscription reads its prices from Apple instead of the local copy, and names countries whose first price starts later ([bug 066](bugs/066-clone-copies-prices-from-a-partial-or-stale-local-cache.md)).
- A price that Apple lists without an amount is no longer stored as 0.00 ([bug 067](bugs/067-subscription-price-read-stores-zero-when-apple-omits-the-price-point.md)).

### Fixed — errors from Apple and RevenueCat say what to do (2026-12-23)
- No page or MCP tool shows raw text from Apple Ads or a bare "ASC API error" any more: one mapping for all routes and tools gives the reason ([bug 063](bugs/063-raw-upstream-error-text-in-remaining-routes.md), [bug 115](bugs/115-text-lists-of-products-answer-with-a-bare-error.md)). An outage of Apple is a 504 on every route.

### Fixed — assigning a custom product page in Apple Ads (2026-12-23)
- `asa_assign_cpp` sent the page's id instead of a creative's, so Apple could not accept it. It now creates the creative first and refuses a page of another app. List requests to Apple Ads send their paging as Apple documents it ([bug 061](bugs/061-asa-assign-cpp-does-not-check-the-page.md)).

### Fixed — a clone that breaks off is marked as failed (2026-12-23)
- It stayed "running" for good, without a reason. It is now `failed`, says why, and the clone window offers a retry. A second clone onto the same product id is refused while one is running ([bug 058](bugs/058-clone-operation-stays-running-after-a-failure.md)).

### Fixed — the Reviews page goes past 100 reviews (2026-12-23)
- "Load more" loads older reviews; before, the list stopped at 100 without saying so ([bug 055](bugs/055-reviews-list-capped-at-100.md)).

### Fixed — a failed request no longer looks like missing data (2026-12-23)
- Every page now says what could not be loaded and why, with a "Try again" button, instead of "nothing found" ([bug 053](bugs/053-query-failures-render-as-empty-states.md)). After a failed refresh, the loaded data and typed text stay on screen.

### Fixed — negative keywords no longer stop an Apple Ads sync (2026-12-23)
- A sync stopped at the first negative keyword and never completed ([bug 127](bugs/127-negative-keywords-break-the-ads-sync.md)). A migration adds two unique indexes and removes duplicate negatives, keeping the newest.

### Fixed — a sync says what failed (2026-12-23)
- Syncing apps, price tiers or Apple Ads reported success although Apple had refused some or all of it. The message now names the key or the number of countries, and the reason ([bug 146](bugs/146-failed-syncs-report-success.md)). `apps_sync` returns `failures`, the price point syncs `territories_failed` and `failure`.
- A failed Apple Ads sync no longer counts as done, so the next one loads the missing days.

### Fixed — error messages say why (2026-12-23)
- 34 actions that failed with a general "try again", or silently, now show the reason the backend gives, for ten seconds ([bug 052](bugs/052-mutation-errors-drop-the-backend-detail.md)).

### Fixed — importing a price file works (2026-12-23)
- The prices of an imported file wait in the price table and are sent only after "Apply to App Store". Before, the import reported success and did nothing ([bug 050](bugs/050-price-import-does-nothing.md)). Rows without a usable price or in another currency are left out and named. `pricing_import_prices` also returns `currency_code` and `skipped`.
- Selecting another subscription, or "Clear Preview", drops typed prices and force switches. Before, they stayed for the next subscription.
- Applying typed prices no longer adds a free trial by itself; it is a switch that starts off.

### Fixed — "saved" now means saved (2026-12-23)
- Every request stores its changes before it answers. A failed save returns an error instead of success, and a page that reloads right after a save sees the new data ([bug 047](bugs/047-session-commits-after-response-is-sent.md)).
- The keyword brainstorm after an app sync finds newly added apps.

### Changed — SQLite checks foreign keys (2026-12-23)
- A delete that would leave orphaned rows is now refused on SQLite as on PostgreSQL ([bug 046](bugs/046-price-versions-fk-blocks-credential-delete-on-postgres.md)).

### Fixed — analytics numbers and saving during a sync (2026-12-23)
- Stored impressions, page views and downloads could be too low: numbers split over two of Apple's files were not added up, and an older file could replace a newer one ([bug 143](bugs/143-stored-analytics-numbers-can-be-too-low.md)). Sync each app's analytics once to correct the last 30 days.
- Saving something during an analytics sync no longer fails with a locked database ([bug 141](bugs/141-analytics-sync-locks-the-database.md)).

### Added — daily sync without anyone pressing Sync (2026-12-23)
- `make sync-daily` refreshes prices, analytics, keyword ranks and visibility watches of every App Store app; `make install-sync` runs it every day at 4:30 on a Mac, `make uninstall-sync` stops that ([spec 027](specs/027-daily-unattended-sync.md)). A failure in one app does not stop the others. Searches are 3.5 seconds apart, so Apple does not block the address.

### Fixed — a planned price showed as today's (2026-12-23)
- Opening the prices of an in-app purchase shows and stores only the prices in effect today, and removes stored prices Apple no longer lists ([bug 073](bugs/073-iap-price-read-caches-scheduled-prices.md), [spec 037](specs/037-shared-price-sync-service.md)). The MCP tool `pricing_get_iap_prices` is no longer marked read-only, so clients may ask before running it.

### Added — audit score per country (2026-12-23)
- ASO Check scores each country 0-100 from rankings, listing and competition, and names the fixes that gain most, with a complete keyword field to copy. New checks: spaces next to commas, filler words, words that a store reads twice. Hints can be hidden. The Growth page shows the best fixes ([spec 035](specs/035-audit-score-per-country.md)).
- The check "tracked keyword not placed" is gone: it compared every keyword with every language. The fixes per country replace it.

### Fixed — suggestions repeated words of a Japanese name (2026-12-23)
- The optimizer, the proposal score and the audit find a keyword inside a name written without spaces ([bug 116](bugs/116-packer-and-proposals-miss-words-inside-unspaced-text.md)).

### Added — ranks in each keyword's own country (2026-12-23)
- A rank refresh checks each keyword in the home store of its language, the longest unchecked first, and stores the competitors' ranks, popularity and difficulty from the same search. The Keywords page has a country filter, movers, the best rival and a visibility score per country ([spec 034](specs/034-country-rank-tracking-with-rivals.md)).
- New: `GET /apps/{id}/keywords/visibility`, MCP `keywords_visibility`. `keywords_list_for_app` returns 100 rows per call and `listing_gaps` 20 keywords; both take `limit` and `offset`.
- The competitor comparison reads stored ranks: `checked_at` and `our_checked_at` replace `search_failed`.

### Fixed — one line mixed the values of several countries (2026-12-23)
- Rank, change and popularity of a keyword now belong to one named country ([bug 136](bugs/136-the-keyword-list-mixes-countries.md)).

### Changed — more App Store writes need consent (2026-12-23)
- The six `*screenshots_sync` / `*previews_sync` MCP tools need a consent token with `apply=true`; the dry run does not. `asa_unassign_cpp` and the store text updates of subscriptions, subscription groups and in-app purchases need one on every call. "Apply to all territories" for free trials asks before it replaces offers ([spec 022](specs/022-consent-gate-covers-destructive-writes.md)).

### Added — header and search art on App Store pages (2026-12-23)
- Four MCP tools place creative assets from Apple's asset library on a Custom Product Page, a test variant or the next version: `creative_assets_refdata`, `creative_assets_list`, `creative_assets_sync` (dry run by default, never deletes) and `creative_assets_delete` ([spec 018](specs/018-asset-library-creative-placements.md)). Not tried against the real API yet.

### Added — keyword popularity from app ratings, and bulk import (2026-12-23, story 001)
- Popularity without Apple Ads data comes from the ratings of apps that carry the term in their title. On 50 fresh terms it followed Apple's own value at 0.80 against 0.70 before ([spec 032](specs/032-audience-volume-score.md)).
- Import up to 500 keywords at once with popularity, difficulty and ranks, on the Keywords page or through the MCP tool `keywords_import` ([spec 033](specs/033-bulk-keyword-import.md)). The list shows where each popularity comes from.
- "Underserved" marks terms that people type while hardly any used app serves them.

### Fixed — rank change and table styles (2026-12-23, story 001)
- Rank change compares ranks of one country only, and the newest rank is chosen by date.
- The stylesheet of the table component was missing, so tables showed "nothing here" next to their rows. The keyword list has pages now.

### Fixed — a clone gets its own name in RevenueCat (2026-12-23)
- Without a typed name, a clone asked RevenueCat to use the name of the old product, although names have to be unique there. It uses the new product id now ([bug 131](bugs/131-revenuecat-gets-the-name-of-the-old-product.md)).

### Fixed — a new reply never replaces a public one (2026-12-23)
- Posting to a review that already has a reply replaced the public text. It is refused now, through the page and MCP, and the current reply is shown ([bug 130](bugs/130-a-reply-can-overwrite-a-public-one-unnoticed.md)).

### Fixed — Apple Ads data is private to its owner (2026-12-23)
- Users with the same app saw the Apple Ads campaigns, budgets, keywords and bids that another user had synced. Each user sees only the data behind their own keys now ([bug 125](bugs/125-users-of-the-same-app-see-each-others-apple-ads-campaigns.md)).

### Fixed — a clone never writes onto a product it did not make (2026-12-23)
- If the new product id already belonged to another product in preparation, the clone overwrote its texts, prices and screenshot. It is refused now. A clone can no longer fill a product made by hand ([bug 123](bugs/123-a-clone-can-write-onto-an-unrelated-product.md)).

### Fixed — a clone gets its own name (2026-12-23)
- The clone dialog sent the name of the old product to Apple, which wants a different one for each product. The field is empty now and the new product id is used ([bug 122](bugs/122-clone-dialog-sends-a-name-apple-already-has.md)).

### Fixed — App Store reviews (2026-12-23)
- All review requests went to an address with a doubled version, "Update reply" used a request Apple does not document, and existing replies were not requested. All three follow Apple's documentation now; not tried against Apple yet ([bug 113](bugs/113-update-reply-uses-a-request-apple-does-not-document.md), [bug 114](bugs/114-review-calls-use-a-doubled-version-in-the-address.md)).

### Fixed — RevenueCat asks before risky changes (2026-12-23)
- Detaching a product from an entitlement or a package, and changing the current offering, ran on one click. All three ask first and say what customers notice. An archived offering cannot be made current ([bug 112](bugs/112-revenuecat-actions-run-without-a-question.md)).

### Fixed — a save never takes the app off sale everywhere (2026-12-23)
- Saving availability turns countries on first, and turns the others off only if a country that should stay on is on. Countries Apple does not list for the app are shown as "Not available" and no longer count ([bug 110](bugs/110-off-sale-check-can-be-bypassed.md)).

### Fixed — Apple Ads keys leave nothing to the next key (2026-12-23)
- On SQLite, a new key could show the metrics of a deleted one and use the access token of a deleted or rejected one, even another user's ([bug 108](bugs/108-deleted-apple-ads-key-leaves-metrics-and-token.md)).

### Fixed — the clone dialog keeps its result (2026-12-23)
- After a clone the dialog could lose the result and offer the same clone again. It keeps the result, stays open while a clone runs, and refuses an id that was already cloned to ([bug 104](bugs/104-clone-dialog-forgets-a-finished-clone.md)).
- The second click on a "What to copy" checkbox crashed the page.

### Fixed — a subscription price sync removes prices Apple no longer has (2026-12-23)
- Previews, the ±50% check and clones could use the price of a country that Apple no longer prices. Sync each subscription once ([bug 077](bugs/077-subscription-sync-keeps-prices-apple-dropped.md)).

### Fixed — the monthly plan's price is never taken for the yearly one (2026-12-23)
- For a yearly subscription that also sells the monthly plan with a 12-month commitment, a sync could store the monthly price. Sync the prices of such a subscription once before you apply or clone ([bug 080](bugs/080-price-sync-ignores-plan-type.md)).

### Fixed — a swap keeps a product on sale whose monthly plan was not copied (2026-12-23)
- A clone does not copy the monthly plan with a 12-month commitment. It now warns about that, leaves the old product on sale and can be retried once the new product has the plan ([bug 102](bugs/102-swap-archives-a-product-whose-monthly-plan-is-not-copied.md)).

### Fixed — a cloned in-app purchase gets price ids of its own (2026-12-23)
- The clone sent the old product's price point ids, which Apple may refuse. A saved price that cannot be read now stops the price step and names the country ([bug 101](bugs/101-iap-clone-sends-the-old-products-price-points.md)).

### Fixed — test code cannot reach the dev database (2026-12-23)
- A test file run from outside the test folder deleted all local data. Every import from `tests` now switches to a temporary database first ([bug 117](bugs/117-a-scratch-test-wiped-the-dev-database.md)).

### Fixed — a tracked phrase counts as placed when its words are (2026-12-23)
- "sleep timer" was reported as missing although the keyword field held `sleep,timer`; a phrase tracked in several languages was reported several times ([bug 097](bugs/097-coverage-misses-phrases-built-from-single-words.md)).
- Parts of words no longer count: "art" is not found in "Smart".

### Fixed — every text of an in-app purchase is read (2026-12-23)
- With many languages, some texts could be missing: saving them failed and a clone copied only part ([bug 096](bugs/096-iap-texts-beyond-the-first-page-are-missed.md)).

### Fixed — iPhone texts and screenshots no longer go to the Mac version (2026-12-23)
- An app with an iPhone and a Mac version in preparation is edited through its iPhone version only. Before, the newer one was used ([bug 094](bugs/094-ios-texts-can-go-to-the-mac-version.md)).
- **After this update, sync the metadata of each app once.** Until then the version texts (description, keywords and so on) are read-only, because the stored version could be the Mac one.
- Deleting a language of a version that is not editable is refused with a reason.

### Fixed — a failed popularity lookup is unknown, not 0 (2026-12-23)
- When Apple refuses a search-hints request, the keyword's popularity is "Unknown". A 0 is no longer saved over a known score, and keyword packs name the terms they had to leave out ([bug 090](bugs/090-failed-hints-lookup-scores-popularity-zero.md)).
- `keyword_intel_refresh_providers` reports `failed_lookups`; keyword suggestions answer with an error instead of an empty list.

### Fixed — a late AI draft no longer lands on another review (2026-12-23)
- A reply draft or translation that arrives after you opened another review is dropped, and a draft no longer replaces text you typed ([bug 085](bugs/085-late-ai-draft-lands-on-another-review.md)).
- Typed replies survive a refresh.

### Fixed — six more actions ask first (2026-12-23)
- Turning countries off, removing a keyword, a competitor, a negative keyword or a price preset, and "Block" on a search term no longer run on one click ([bug 084](bugs/084-more-one-click-actions-without-a-confirm.md)).
- With every country switched off, Availability explains why it cannot be saved.

### Fixed — an App Store Connect key can be deleted (2026-12-23)
- Deleting a key always failed in the app. It works now, and the dialog names the apps and data that go with it ([bug 083](bugs/083-asc-credential-cannot-be-deleted.md)).
- Deleting an Apple or Google Play key removes everything stored for its apps. Before, rows could stay behind and show up under a new app.
- Error texts, the dialog and [docs/007](007-mcp-integration.md) explain how to replace a key without losing history: add the new key, sync apps, then delete the old one.

### Fixed — a refresh no longer removes unsaved edits (2026-12-23)
- Product texts, availability, RevenueCat settings, bulk edit and the Google Play listing keep what you typed when their data is refreshed, a translation finishes late, or Apple refuses a save ([bug 081](bugs/081-other-editors-lose-unsaved-edits-on-refetch.md)).
- A save sends the current server values for everything you did not touch, so it no longer undoes a change made elsewhere.
- Unsaved product texts and switches no longer carry over to another app.

### Fixed — a cloned subscription no longer gets expired offers back (2026-12-23)
- A clone or swap recreated introductory offers that had ended, as offers without an end. Ended offers are left out and end dates are kept ([bug 078](bugs/078-clone-revives-expired-intro-offers.md), [docs/006](006-product-swap-ios-integration.md)).
- Offers for the monthly plan are no longer turned into standard ones. They are not copied; the step detail names their territories.
- A retry copies an offer that is still missing, also when the new product has another one of the same kind in that territory.

### Fixed — applying in-app purchase prices keeps scheduled changes (2026-12-23)
- An apply cancelled every price change scheduled in App Store Connect, and a temporary price lost its end date. Both are sent back now; an apply changes only today's price ([bug 071](bugs/071-iap-apply-drops-scheduled-price-changes.md), [docs/017](017-iap-lifecycle-and-price-schedules.md)).
- The apply response has `notices`, shown on the page: scheduled changes that still apply where you changed a price, and changes Apple does not list afterwards.

### Fixed — the listing audit accepts full fields and finds repeated words (2026-12-23)
- The audit no longer warns about a field that is 95-100% used; only a field over Apple's limit is an error. The `near-limit` code is gone.
- Repeated words are found one by one: next to punctuation in the name ("Refresher:") and across phrases (`sleep timer,sleep sounds`) ([bug 070](bugs/070-listing-audit-warns-about-full-fields.md)).
- Hindi, Thai and Tamil words were cut at their vowel signs, so a suggested keyword field could hold single letters and scores compared letters. Words stay whole now, and scores for these languages can change.

### Fixed — a new language no longer overwrites a related one (2026-12-23)
- Saving product texts for UK English next to US English replaced the US text at Apple. The Chinese, Portuguese, Spanish and French pairs had the same fault, for subscriptions and in-app purchases, on the page and through MCP ([bug 093](bugs/093-saving-product-texts-overwrites-sibling-language.md)).
- A bulk save refuses a second row for the same language, and lists a language whose update Apple refused with its old text.

### Fixed — the locale map follows Apple's own table (2026-12-23)
- Germany, France and most other storefronts list `en-GB`, not `en-US`, and Dutch, Arabic and Norwegian keywords were scored in the US store ([bug 069](bugs/069-cross-localization-map-is-wrong.md), [docs/003](003-keyword-analysis.md)). The map now covers 175 storefronts and 50 locales.
- Packing a storefront whose languages the app does not have names the locale to add. A default pack translates the same languages as before, plus Dutch, Arabic and Norwegian where the app has them, and names those it left out.
- Simplified Chinese text is no longer reused as Traditional Chinese, or the other way round; it is translated.
- Every locale dropdown offers Apple's 50 codes. A keyword tracked from the Search tab gets the country's real locale.

### Fixed — a failed App Store search is reported, not saved as "not ranked" (2026-12-23)
- An outage or refusal looked like an empty result: rankings dropped to "not ranked", difficulty became 0 and visibility stored an empty snapshot ([bug 068](bugs/068-failed-itunes-search-saved-as-unranked.md), [docs/003](003-keyword-analysis.md)). Nothing is stored for a failed search now, and rows saved by past failures stay.
- A ranking refresh returns `failed` beside `recorded`, a comparison row has `search_failed`, a brainstorm has `unscored`, and `difficulty` can be null.
- Search, visibility poll, App Clash and competitor sites answer with an error (502, or a tool error in MCP) instead of empty data.

### Fixed — RevenueCat changes really reach RevenueCat, and a swap protects the live paywall (2026-12-23)
- Attaching, detaching and deleting packages, updating entitlements and offerings, and every list over 50 items used requests that RevenueCat's v2 API does not have ([bug 062](bugs/062-revenuecat-client-shapes-do-not-match-the-v2-api.md), [docs/006](006-product-swap-ios-integration.md)). They follow the published document now. Not yet tested against a live project.
- A swap moves live packages only after Apple has approved the new product and the entitlements grant it. Until then the operation is `partial`; retry it after the approval, from the clone window or with `clone_retry_operation`.
- After any failed App Store Connect step a swap changes nothing in RevenueCat ([bug 064](bugs/064-revenuecat-swap-runs-after-a-failed-clone.md)).
- A clone or retry never writes onto a product that Apple has already approved. A second clone of an IAP used to replace its live price schedule.

### Fixed — public replies and other irreversible actions ask first (2026-12-22)
- Posting, updating and deleting a public review reply; submitting, stopping and deleting an experiment; deleting a treatment, a visibility watch or an introductory offer; revoking a token; archiving a RevenueCat entitlement or offering ([bug 054](bugs/054-irreversible-actions-have-no-confirm.md)). They ran on one click.
- The browser's own confirm windows are replaced by the same dialog (`frontend/src/lib/confirm.tsx`). Cancel is the default.

### Fixed — the metadata editor keeps unsaved text (2026-12-22)
- Saving one field, syncing or a background refresh reset every other field to the stored text ([bug 051](bugs/051-metadata-editor-wipes-unsaved-edits-on-refetch.md), [docs/006](006-metadata-editor.md)). Only fields without unsaved text are updated now.
- Text typed during a save or a translation stays. A failed refresh shows a message above the editor instead of closing it.
- Picking the current locale again no longer resets the form.

### Fixed — applying a free trial never deletes offers Apple still prices (2026-12-22)
- Offers in territories whose price was not synced here were deleted at Apple, with no message ([bug 076](bugs/076-free-trial-apply-deletes-live-offers.md), [docs/005](005-subscription-management.md)). The apply now reads prices and offers from Apple, and changes nothing when an answer is missing or incomplete.
- A changed offer is replaced one territory at a time, and the rest stop after the first loss. The new response fields `intro_offer_applied`, `intro_offer_kept`, `intro_offer_removed` and `intro_offer_lost_territories` say what happened.
- The Introductory offers window always shows a result.
- An incomplete list page from Apple is an error for price sync and price tiers too, instead of a shorter list.

### Fixed — a subscription price change never skips the safety check for unsynced prices (2026-12-22)
- With no stored price for a territory, the apply behaved as if Apple had none: no ±50% check, and existing subscribers were not kept on their price even when asked ([bug 049](bugs/049-subscription-apply-unchecked-when-prices-never-synced.md), [docs/001](001-pricing-system.md)). It now asks Apple once and refuses the whole apply (409 / `ToolError`), naming the territories to sync.
- After the first prices of a new, cloned or swapped subscription, sync once before changing them again.
- An unknown territory code refuses the apply before anything is sent, and a failed price sync shows Apple's reason in the API instead of a 500.

### Fixed — in-app purchase and availability calls survive a temporary Apple error (2026-12-22)
- These calls skipped the shared Apple client, so a rate limit, an expired token or a dropped connection failed them at once ([bug 045](bugs/045-iap-and-availability-calls-bypass-asc-client.md), [docs/002](002-asc-integration.md)). They now retry like every other call. Creating an IAP is still never repeated after an unclear failure.
- An availability update that succeeds in part returns `failed_territories` with a reason for each (REST, MCP and the Availability page).
- A failed read of an IAP review screenshot is an error instead of "no screenshot".
- An expired token no longer cuts off the other requests in flight, and a gateway error page is no longer shown in messages.

### Fixed — an IAP price change keeps prices set in App Store Connect (2026-12-22)
- Applying IAP prices re-sent every untouched territory from the local cache, so a price changed in App Store Connect since the last sync was silently overwritten ([bug 044](bugs/044-iap-schedule-replace-trusts-stale-cache.md), [docs/017](017-iap-lifecycle-and-price-schedules.md)). Each apply now reads Apple's schedule first, compares the ±50% band with the live price, and stores what it applied.
- An apply is refused, with nothing sent, when that read fails or is incomplete, when Apple reports no prices but some are stored, or when Apple lists an unknown territory. A sync now deletes prices Apple no longer has.

### Fixed — a repeated Ads sync no longer multiplies the metrics (2026-12-22)
- Every sync inserted a second copy of each daily metric row, so impressions, taps, installs and spend grew with the number of syncs ([bug 005](bugs/005-asa-metric-resync-duplicates-null-storefront-rows.md)). A search term matched by several keywords is now summed instead of stored once per keyword.
- Migration `b5e2c8d4f6a1` removes the existing copies and keeps the newest. Run one sync with `full_backfill` per Ads credential afterwards: it restores correct search-term sums for the last 90 days.

### Added — China mainland compliance reminder (2026-12-19)
- While an app is on sale in China, the Availability page and the MCP `availability_get` / `availability_update` tools list the two App Compliance declarations Apple requires (Security Assessment, AI Generated or Synthetic Content), what each needs and the January 31, 2027 deadline, as `china_compliance` ([docs/002](002-asc-integration.md)). Apple's API does not expose the declarations, so they are completed in App Store Connect and the reminder does not clear itself.

### Added — Google Play store listing (2026-12-12)
- Edit, AI-translate and publish Play title, short and full description and video per language, several languages in one commit, plus replace image sets, in the UI (`/play/apps/{id}/listing`) and over MCP (`play_listing_get`, `play_listing_update`, `play_listing_translate`, `play_images_list`, `play_images_replace`) ([spec 031](specs/031-google-play-store-listing.md), [docs/022](022-google-play.md)). Publishing goes to Google review unless held; stale text is a 409, a review in progress a 423. Not yet tried on a real Google account.

### Added — Google Play accounts and apps (2026-12-11)
- Connect a Google service-account key and sync Android apps, in the UI and over MCP (`play_apps_list`, `play_apps_sync`) ([spec 029](specs/029-google-play-base.md), [docs/022](022-google-play.md)). Every Apple route refuses a Play app. Pricing and store listing follow in specs 030 and 031.
- Migration `a7d3e9b1c5f4`: `play_credentials`, `play_changes`, and `apps.credential_id` / `apps.asc_app_id` become nullable.

### Fixed — a CPP id is checked against the app (2026-12-02)
- `GET /apps/{id}/cpps/{cpp_id}` and every `cpp_*` MCP tool passed `cpp_id` to Apple unchecked, so app A's id plus a page of app B (same Apple team) read, edited or deleted B's page ([bug 048](bugs/048-cpp-ids-not-checked-against-the-app.md), [docs/007](007-mcp-integration.md)). The page must now be in the app's own list: REST 404, MCP `ToolError`, before any call names it.
- **Breaking for MCP callers:** `cpp_list_screenshots` and `cpp_upload_screenshot` now require `cpp_id` next to `localization_id`, and refuse a localization of another page.

### Fixed — directory sync folders are configured per user (2026-11-29)
- Every directory-sync tool (screenshots and previews, main listing, CPP and PPO treatment) read one server-wide `SCREENSHOT_SYNC_ROOTS`, so any registered user could upload the host's files ([bug 028](bugs/028-dir-sync-reads-server-filesystem.md), [docs/007](007-mcp-integration.md)).
- `SCREENSHOT_SYNC_ROOTS` is now a JSON object mapping a user's email to their folders, default `{}`. An unlisted user cannot sync, and a refusal never names any folder.

### Added — CPP search keywords and promotional text; app preview videos from a directory (2026-10-17)
- **`cpp_keywords_get` / `cpp_keywords_set {app_id, cpp_id, locale, keywords[], apply=false}`** link a Custom Product Page localization's `searchKeywords` to the `appKeywords` ids Apple lists for the app's locale, so the page can rank in organic search ([spec 017](specs/017-cpp-keywords-promo-text-and-previews.md), [docs/013](013-custom-product-pages-and-visual-compare.md)). `set` returns `add` / `remove` / `keep`. A keyword Apple does not offer is an `error` row and blocks the apply; a crowded 4.3(b) term is a `warning`.
- **`cpp_ensure_localization` takes `promotional_text`** (≤170 characters, refused before any call) and writes it to the editable version's localization.
- **`previews_sync`, `cpp_previews_sync`, `experiment_previews_sync`** load app preview videos (`<dir>/<locale>/NN_*.mp4`) onto the main listing, a CPP or a PPO treatment ([docs/007](007-mcp-integration.md)). Before any upload, ffprobe (`FFPROBE_BIN`) checks each file: 15–30 s, 886×1920 or 1200×1600, H.264 at ≤30 fps, stereo audio, ≤500 MB. At most 3 per type. A `NN_*.poster.txt` sets the poster frame. Backlog B-004 is closed.
- The screenshot sync's engine moved into `services/asc/asset_sync.py`, parameterised by an `AssetKind`; screenshots and previews share it. `services/asc/screenshots.py` keeps every public name, and the screenshot tests pass unchanged.

### Fixed — a PPO test can be submitted, started and stopped (2026-10-02)
- `experiment_submit_for_review` and `experiment_stop` PATCHed the read-only `state`, and Apple refused them ([bug 010](bugs/010-experiment-submit-patches-read-only-state.md)).
- A submit now goes through a review submission. It refuses an open submission that already holds other items (REST 409), and a retry after a failed submit reuses the submission already holding the test.
- Start and stop set `started`. There is a new consent-gated `experiment_start`.
- `experiment_update` no longer takes `state`. The REST `PATCH {state}` routes to the new paths.

### Fixed — a sync no longer plans `replace` for uploads Apple is still processing (2026-09-30)
- For a while after a commit, Apple reports a screenshot with no `sourceFileChecksum`, even once its state reads `COMPLETE`. The planner read those slots as changed, so re-running an apply deleted good uploads and sent them again ([bug 009](bugs/009-sync-reads-processing-uploads-as-changed.md), [docs/007](007-mcp-integration.md)).
- A slot with no checksum now counts as the file when three things hold: it has an explicit state other than `AWAITING_UPLOAD`/`FAILED`, the same name, and the same byte size. The row reports these slots as `processing`.

### Added — `experiment_screenshots_sync`: a studio variant export as a PPO treatment's screenshots (2026-09-30)
- **`experiment_screenshots_sync {app_id, experiment_id, treatment_id, dir, locales?, display_types?, apply=false}`** ([spec 016](specs/016-experiment-screenshots-sync.md), [docs/007](007-mcp-integration.md), [docs/015](015-product-page-optimization.md)). It is the 013/015 sync with a treatment as the third localization source.
- The experiment must belong to the app and the treatment to the experiment. The experiment must still be editable (`PREPARE_FOR_SUBMISSION`, `READY_FOR_REVIEW`, `REJECTED`). Each check is refused by name before any write.
- `asc_tool_error` now also maps `ChildResourceNotFoundError`, and the experiment tools share it.

### Fixed — App Store Connect retries, and a failing sync row no longer kills the apply (2026-09-30)
- One Apple 500 mid-upload aborted a whole `cpp_screenshots_sync` apply ([bug 007](bugs/007-asc-client-does-not-retry-5xx.md)). `ASCClient` now retries with backoff through one `_send` loop, shared by requests, pagination, the upload PUT and the download GET:
  - 429 on any method;
  - 500/502/503/504, timeouts and dropped connections on GET/PUT/PATCH/DELETE;
  - connect failures on any method.
- A POST is never retried blind. A persistent network failure is `ASCNetworkError` (HTTP 504, "network error: …"). An HTML error body becomes the error's detail.
- A sync row that fails is re-planned from its live set and applied once more; the re-plan sweeps the reservation the failure left behind. A second failure is reported on the row (`error: "apply failed twice: …"`) while every other row still applies, and a re-run repairs it.
- Clone's one-shot POST retry skips network failures, which may have landed.

### Fixed — `cpp_screenshots_sync` names a device family the page would still lack (2026-09-30)
- A Custom Product Page synced with iPhone shots only planned and applied clean, and App Store Connect then refused to submit it: "upload a screenshot for the iPad Pro 13-inch display" ([bug 008](bugs/008-cpp-sync-hides-missing-device-family.md), [docs/007](007-mcp-integration.md)). The result now has `missing_families`, per locale the display types the app's editable main listing holds that the page lacks after the sync, for the dry run and the apply. It is informational; an apply never refuses on it.

### Fixed — `screenshots_sync` / `cpp_screenshots_sync` apply no longer times out silently (2026-09-29)
- An apply over a 39-locale export ran about 15 minutes with no MCP progress. Claude Code aborted it at 300 s, and the server finished for nobody ([bug 006](bugs/006-screenshot-sync-apply-silent-past-client-timeout.md), [docs/007](007-mcp-integration.md)). Both tools now report progress through the FastMCP `Context`: once per locale × display-type row, plus a 30 s heartbeat.
- A second apply on the same page is refused while one runs, before it plans, so a retry no longer races the first apply.

### Added — `cpp_screenshots_sync` / `cpp_screenshots_delete`: a studio variant export as a Custom Product Page's screenshots (2026-09-29)
- **`cpp_screenshots_sync {app_id, cpp_id, dir, locales?, display_types?, apply=false}`** ([spec 015](specs/015-cpp-screenshots-sync.md), [docs/007](007-mcp-integration.md)). It runs the same plan/apply as `screenshots_sync`, generalised over a localization source (`LocalizationScreenshotService`, with a main-listing source and a CPP source). A locale the page lacks is planned as `create_localization` and created on apply, but only for the app's own locales. A rerun writes nothing.
- **`cpp_screenshots_delete`**: delete by id, by position or all, consent-gated like `cpp_delete`.

### Fixed — CPP writes no longer land on a version in review (2026-09-29)
- `ASCCustomProductPageService.get_editable_version` treated `WAITING_FOR_REVIEW` / `IN_REVIEW` as editable and fell back to `versions[0]`. It now refuses them and names the states found. Editable means `PREPARE_FOR_SUBMISSION` or a rejected state. Every CPP write tool is covered, and `cpp_upload_screenshot` checks its localization's version.
- `POST /apps/{id}/cpps/from-upload` answers 409 when the new page has no editable version. It deletes the page instead of leaving it empty.

### Added — `screenshots_sync`: a studio export directory as the main listing's screenshots (2026-09-29)
- **`screenshots_sync {app_id, dir, locales?, display_types?, apply=false}`** ([spec 013](specs/013-screenshots-sync-from-directory.md), [docs/007](007-mcp-integration.md)). It reads `<dir>/<locale>/NN.png` from disk and infers each file's display type from its pixel size. Only the types present are touched: the Watch and iPad sets are never read for deletion, unlike fastlane `deliver`'s per-locale wipe. Each type is replaced as a unit, in filename order. A slot whose `sourceFileChecksum` equals the file's MD5 is skipped, so a rerun writes nothing. The final state is the 010 read-back inventory.
- **A dry run by default; any error row blocks the whole apply.** Error rows cover:
  - an unknown pixel size;
  - an unknown locale directory;
  - more than 10 files of one type;
  - a non-image file;
  - a symlink out of `SCREENSHOT_SYNC_ROOTS` (a new setting, default `~/JACK`).

  `variants/`, dot-directories and top-level files are listed under `untouched`.

  At apply time each file is re-read and must still hash to its planned MD5 before the slot's old asset is deleted. File I/O runs off the event loop.

### Added — Product Page Optimization (PPO / App Store Version Experiments) (2026-07-16)
- **PPO feature** ([docs/015](015-product-page-optimization.md)): manage Apple App Store Version Experiments — experiment CRUD + lifecycle (submit-for-review / stop), ≤3 treatments, and per-treatment-localization screenshot upload. Mirrors the CPP feature ([013](013-custom-product-pages-and-visual-compare.md)) across all three layers: `ASCExperimentService` (`backend/app/services/asc/experiment.py`), `experiment_*` MCP tools, `/apps/{id}/experiments…` REST routes, and a React Experiments page. **API v1/v2 split**: experiment CRUD is v2 (`base_v2 = BASE_URL.replace("/v1","/v2")`), treatments + treatment localizations are v1.
- **No results via API**: Apple exposes no experiment-results endpoint (impressions / conversion / confidence are ASC-Analytics-only), so the UI deep-links to App Store Connect; there is deliberately no results-reading tool/method.
- **DRY extraction**: the shared `appScreenshotSets`/`appScreenshots` upload + shaping moved to `backend/app/services/asc/screenshots.py` + `backend/app/schemas/screenshots.py`; both CPP and PPO delegate to it (CPP behaviour unchanged).
- **IDOR guards**: `assert_experiment_in_app` / `assert_treatment_in_experiment` / `assert_localization_in_treatment` (mirroring `ASCPricingService._assert_member`) membership-check every child id against the verified app before read/mutate → 404 (REST) / `ToolError` (MCP); the screenshot list/upload paths are nested under experiment/treatment so the whole chain is checkable.

### Added — MCP tool-name guard test (2026-07-16)
- `backend/tests/test_mcp_tool_names.py`: a tripwire asserting every registered MCP tool **and** prompt name matches the Anthropic regex `^[a-zA-Z0-9_-]{1,64}$` (no dots), so the Claude-Desktop-breaking regression fixed by the rename below cannot silently recur (Claude Code masks it by rewriting `.`→`_`).

### Fixed — MCP tool names use underscores, not dots (2026-07-15)
- Renamed all 156 MCP tools from dotted (`account.whoami`, `swap.subscription_product`) to underscored (`account_whoami`, `swap_subscription_product`) across `backend/app/mcp/tools/*.py`. The Anthropic tool-name regex `^[a-zA-Z0-9_-]{1,64}$` rejects dots, so **Claude Desktop refused the whole server** (an invalid tool at ~index 173 of the combined tool list); Claude Code had hidden it by rewriting `.`→`_` before the API call, so the sanitized name — and every existing Claude Code integration — is **byte-identical** before and after. Also updated the `get_tool("…")` test lookups + `.name ==` assertions, the `swap_product_safely`/`optimize_keywords` prompt bodies, the server `instructions=` string, [docs/007](007-mcp-integration.md), and `CONTRIBUTING.md` (which had prescribed the dotted form). No collisions after the transform; longest name 46 chars.

### Added — Phase 5: Metadata Editor + Cross-Loc + AI Translation (2026-05-05)
- **Metadata Editor** (spec 007): per-locale CRUD for App Store metadata (name, subtitle, description, keywords, promotional text, what's new, marketing/support/privacy URLs) via ASC `appInfoLocalizations` and `appStoreVersionLocalizations`. Preview-then-apply pattern mirrors `pricing.py`. State-machine guard refuses non-`promotionalText` mutations on `READY_FOR_DISTRIBUTION` (409). UI greys out forbidden fields based on `editable_fields` list returned by `GET /apps/{id}/metadata`.
- **Bulk fan-out**: edit one field once, broadcast to N selected locales (cap 50) with diff preview before commit. `force=True` overrides only soft skips (unchanged, state-guess); never overrides hard skips (char overflow, missing row).
- **Claude AI translation** (`AbstractTranslator` ABC + `AnthropicTranslator` impl): one-click translate metadata fields via Anthropic Claude Haiku 4.5. Field-aware prompts (char limit + brand allowlist). Keywords-field post-processing (split commas, dedupe, lowercase, truncate 100). **Suggestion-only — never auto-applied.** Per-app rolling 30-day soft cap (500) via `MetadataTranslationCache` (composite-indexed for cap-query speed).
- **Cross-Localization Grid page**: territories × indexed locales pivot, GDP-sorted (default), green dot = metadata filled, blue dot = indexed-but-empty. Surfaces Apple's secondary-indexing pattern (e.g. `es-MX` content shows in BR/AR/CL/CO/PE) with "community-derived" disclaimer.
- **Color-coded keyword coverage** on Keywords page: per-keyword colored dots showing where each tracked keyword lives across locales (green=title, orange=subtitle, yellow=keywords field, gray=none). Backed by pure `classify_keyword()` in `services/metadata/coloring.py` (18 unit tests).
- **`Territory.gdp_per_capita_usd`** column + World Bank 2024 PPP seed data — powers GDP-sort.
- **Shared API deps**: `backend/app/api/v1/_deps.py` — `_get_verified_app` + `_get_asc_client_for_app` extracted from `pricing.py`/`keywords.py` (single source of truth for ASC ownership check).
- **`ANTHROPIC_API_KEY`** config setting (optional; without it `/translate` returns 503 and the UI button is disabled).
- **Migrations**: `002_add_gdp_per_capita_to_territories`, `003_add_metadata_tables`. Hand-written (idempotent `_has_column`/`_has_table` pattern matching existing `001_preset_config`).
- **Routes**: `apps/:id/metadata`, `apps/:id/cross-localization` wired into per-app sub-nav.

### Added — Pre-Phase-5
- **Subscription management write-paths**: Create / rename subscription groups, create / update subscriptions, CRUD group localizations, list / create / delete introductory offers — all driven from the Subscriptions tab via 4 new modals. Submit-for-review remains manual.
- **GDP-bracket pricing strategy** (spec 005): 4 absolute-price tiers (top / mid / low / special) with World Bank GDP/capita PPP data and per-preset config (`PricePreset.config` JSON column). Loosens price safety band to symmetric ±50%.
- **App availability management page**: Per-territory availability editor backed by `subscriptionAvailability` ASC API.
- **IAP full pricing workflow**: Sync, preview, apply, manual pins for in-app purchases — mirrors subscription pricing with shared components
- **Manual price pins**: Pin territories for manual price management, resolve to nearest Apple price tier per-territory
- **Review screenshot upload**: 3-step upload flow (reserve → PUT binary → commit) for both subscriptions and IAPs
- **Localization management**: CRUD + bulk sync for subscription and IAP display names/descriptions across locales
- **Localizations tab** in Pricing page with inline editing, JSON import, and character limit validation (30 name / 55 description)
- **Price point filesystem cache**: Per-territory JSON cache under `backend/.cache/price_points/` with sync button and cache status display
- **Price safety checks**: Skip territories where price change exceeds +20% up or -25% down (protects against bad FX data)
- **ASC rate limiter**: Global 150ms throttle between requests + exponential backoff on 429 (up to 6 retries)
- **Sync Price Tiers** button with cache status badge (territory count + sync date tooltip)
- **Exchange Rate pricing mode**: Converts USD base price to local currencies using live FX rates from rate-cache-api (`api.overx.ai`), with smart currency-aware rounding (±10% flex)
- **Smart currency rounding**: 50+ currency profiles — `.99` for USD/EUR/GBP, ¥1490 for JPY, ₩14900 for KRW, ₹799 for INR, R$52.90 for BRL, etc.
- **Rate-cache-api client**: `backend/app/services/rates/client.py` — async httpx client for exchange rate fetching (166 currencies)
- **"Smart" charming mode**: Currency-aware rounding available for all index types via `charming_mode="smart"`
- `RATE_CACHE_API_URL` config setting (defaults to `https://api.overx.ai`)
- **Cache-first pricing architecture**: Prices and preview read from DB cache — no ASC API calls on page load
- **Sync from Apple endpoint**: `POST /apps/{id}/subscriptions/{sub_id}/sync` — fetches ~175 current prices from ASC in ~2.5s, stores in DB
- **Sync from Apple button**: Frontend button to trigger explicit price sync from ASC
- **ARS currency rounding profile**: Tiered rounding for Argentine Peso (49.99, 349.99, 4099.99)
- **Territory mapping extracted**: `ALPHA2_TO_ALPHA3` dict moved to `backend/app/data/territories.py` (shared across services)

### Changed
- `redirect_slashes=False` on FastAPI app — prevents 307 redirects that strip auth headers
- All root route paths changed from `"/"` to `""` (apps, credentials, territories)
- Credential `POST` endpoint uses `Form()` + `File()` annotations for multipart upload
- `httpx.AsyncClient.aclose()` used instead of `.close()` in ASCClient
- Removed `platform` from ASC `fields[apps]` query (Apple deprecated the field)
- PriceGrid falls back to `suggested_price` when `nearest_apple_price` is null
- Charming Price selector no longer locked to "Smart" for Exchange Rate mode
- IAP price schedule uses v2 API (`/v2/inAppPurchases/{id}/iapPriceSchedule`) — v1 path doesn't exist for v2 IAPs
- ASCClient `_MAX_RETRIES` increased from 3 to 6
- PricePointCache concurrency reduced from 5 to 2 (avoids rate limit hits)

### Fixed
- Login redirect loop: 307 slash redirect stripped Authorization header → 401 → token cleared
- Credential creation crash: async lazy-load of `credential.apps` relationship
- Territory code mismatch: frontend defaulted to `"USA"` but DB uses `"US"`
- ASC API `platform` field rejection on app sync
- Vite proxy target: port 8002 → 8000
- Indices refresh notification: response shape `{refreshed: {...}}` not flat object
- Charming mode mismatch: frontend sends `.99`/`.95`, backend matched `99`/`95`
- Duplicate territories in preview: `_unique_territories()` helper added
- IAP localizations 404: switched to v2 API for listing
- Screenshot upload auth conflict: separate httpx client without Bearer token for S3 PUT
- Screenshot stuck AWAITING_UPLOAD: delete existing before creating new
- IAP price schedule v1 404: rewrote to v2 with base64 ID decoding + pagination
- Safety check downward: added -25% threshold alongside +20% up
- Safety check without tiers: use `suggested_price` fallback when `nearest_apple_price` is null
- Price point cache sync I/O: moved to async via `asyncio.to_thread()`
- Path traversal: `_validate_path_segment()` regex guard on cache paths

---

## [0.1.0] - 2026-03-23

### Added
- **User auth**: Register, login, JWT access+refresh tokens (HS256)
- **ASC credentials**: Upload `.p8` keys (Fernet-encrypted at rest), test connection
- **App sync**: Fetch and store apps from App Store Connect API
- **Territory database**: 202 territories seeded with currency codes and VAT rates
- **Price management**:
  - Read subscription and IAP prices from ASC API (175 territories)
  - Price calculators: PPP, Big Mac, Netflix, Spotify, Fixed Payout
  - VAT application per territory
  - Charming price rounding (.99 / .95 / none)
  - Price preview (calculate without applying)
  - Price apply (bulk push to ASC API)
  - Price presets (save/load pricing configurations)
  - Excel (.xlsx) and CSV export/import
- **Economic indices**:
  - PPP fetcher via World Bank API
  - Big Mac Index fetcher via Economist GitHub CSV
  - Netflix/Spotify seed data (~70 countries each)
  - Index refresh service with status tracking
- **Keyword analysis**:
  - Keyword suggestions via iTunes Search Hints API
  - Keyword rank tracking via iTunes Search API
  - Cross-localization matrix (114 locale→territory mappings)
  - Competitor app tracking and keyword analysis
- **Frontend**:
  - Auth pages (login/register)
  - ASC credential management with .p8 upload
  - App dashboard with sync
  - Price grid (175 rows, sortable/filterable, diff visualization)
  - Price multiplier panel (index selector, VAT toggle, charming mode)
  - Preset manager (save/load configurations)
  - Export/import buttons
  - Keyword tracking table with rank history charts
  - Cross-localization matrix UI
  - Competitor analysis
  - Settings page with index freshness indicators