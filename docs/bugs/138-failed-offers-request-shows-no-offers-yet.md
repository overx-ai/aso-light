---
id: 138
title: "The intro offer dialog says \"No introductory offers yet\" when loading them failed"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: spec 022 review
repo: aso-light
files: frontend/src/components/pricing/IntroOffersModal.tsx
release:
---

# BUG 138 - A failed offers request looks like "no offers"

> **TL;DR** — When Apple or the network fails, the introductory offers dialog shows "No introductory offers yet." You may then add an offer that exists already, or believe that your free trials are gone.

## Symptom

Let `GET /apps/7/subscriptions/5/intro-offers` answer 502 and open the introductory offers dialog. Expected: an error with a way to try again. Actual: "No introductory offers yet." Found by reading the code.

## Root cause

`IntroOffersModal` reads only `data` and `isLoading` of `useIntroOffers`. Without data the list falls back to `[]`, and the empty text is shown for a failure as well.

## Fix

Use `isError` and `refetch`, and show the error the way other lists on the pricing page do.

## Regression test

A browser check with a failing request: the dialog shows the error and a retry, not the empty text.
