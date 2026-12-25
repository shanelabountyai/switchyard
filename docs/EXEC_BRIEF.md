# Switchyard: executive brief

**A portfolio build, not a product.** Every model provider in Switchyard is a fake with scripted behaviour, every
price is illustrative, and nothing is deployed or used by anyone. Written 2026-12-08 at closeout. Each figure
below was printed by a command in this repository (named next to it) or read from GitHub's API on 2026-12-08.

## At a glance

| | |
|---|---|
| **Who it is for** | Four roles that sit around a company's AI spend: the platform owner who sets routing and fallback, a team lead who owns a budget, an app developer who sends requests, and a finance reviewer who signs off the bill. The real reader of this piece is a hiring manager judging how Shane frames and builds governance tooling |
| **What was decided** | Money is counted in whole micro-dollars, never fractions. Each attempt reserves its worst-case cost before it runs. Retries are rationed per provider so an outage cannot turn into a retry storm. The cache only serves exact repeats. Every number on a screen points at the ledger lines it came from |
| **What was left out** | Real providers, keys, hosting, sign-in, a database, multi-server operation, semantic caching, streaming, and any measured speed, load or savings figure. Checking answer quality is left to the sibling project, Yardstick; the hand-off runs by hand on fakes, not in CI |
| **The complete journey** | A request arrives, a rule picks the model, the cache is checked, the budget is reserved, a fake provider answers or fails, failures fall back or stop, and a trace is written that ties to the ledger. Budgets, breakers, traces and a daily report are viewable as static pages. A proposed route change can be previewed with its cost difference before it ships |
| **Why someone comes back in week three** | Design intent, not usage: mid-month, a team lead opens the budgets page to see spend against their limits, and a platform owner previews a cheaper route before switching it |
| **Design** | Small, readable Python engines with a fake clock, so the same inputs always give the same output, byte for byte. Thirty worked examples in the spec are enforced as tests |

## What was built

Switchyard is an LLM gateway: the piece that sits between a company's apps and its model providers. It answers
three problems the spec names (PRD section 1): nobody can cap spend, nobody survives a provider outage, and
nobody can explain a bill.

It was built in four phases, each a reviewed pull request merged into `main`:

1. **Engines** (PR #2): routing, fallback with circuit breakers, per-team budgets, an exact-match cache and a
   cost trace for every request.
2. **A local HTTP front** (PR #5): an OpenAI-shaped endpoint on `127.0.0.1` only, in front of the fakes.
3. **Admin views and reports** (PR #7): static pages for budgets, the ledger, breakers, each request and a daily
   cost report, plus a route-change preview and a cleanup tool for holds a crash left behind.
4. **Demo and closeout docs** (PR #8): `switchyard demo` runs four scripted scenes offline.

A fifth pull request, #9, restyled the admin pages; Shane had it merged on 2026-12-08.

## What the demo shows (illustrative, fake providers)

All from `uv run switchyard demo --out demo-output`, whose full output is `examples/demo-transcript.txt`:

- **An outage.** One fake provider fails every call for 20 seconds. Six requests are all served, five of them
  by the fallback provider, for 650 µUSD of illustrative spend. Five requests arrive during the outage and the
  failing provider gets 5 calls; retrying each once would have made 10.
- **Budget limits.** A soft limit flags and never blocks; a hard limit either refuses, downgrades to a cheaper
  model, or allows a capped overage, depending on the team's setting.
- **A cache hit.** An exact repeat is served free with no ledger entry, until its time limit runs out.
- **A route change.** Moving one use case to a cheaper tier changes the worst case of one attempt from 18,000
  to 1,800 µUSD (illustrative), and the preview exits non-zero so a person looks before it ships.

## What it cost

See [`COST_REVIEW.md`](COST_REVIEW.md). In short: no billable service is used by the code. GitHub reports 0
billable milliseconds across the repository's 38 Actions runs (read 2026-12-08). The cost of the Claude sessions
that built it is not recorded in this repository, so it is **not measured** here.

## How it was checked

737 automated tests pass on `main` (`uv run pytest`, 2026-12-08), including the 30 worked examples and nine
invariants written into the spec. A fresh clone of `main` ran the demo with networking switched off and its
output matched the committed transcript byte for byte (`NEXT.md`, closure section).

Not checked: a screen reader or a full accessibility audit of the pages, and any speed or load figure. None is
claimed.

## What is next

Nothing is scheduled; the implementation plan ends at Phase 4. Open items are Shane's:

- Phase 2's two Yardstick criteria (X20, X21) are met on branch `phase-2-yardstick` (D-141); merging its pull
  request is his call. Yardstick gates a route change by hand on fakes, and cannot gate on cost yet (D-136).
- The LinkedIn drafts in [`LINKEDIN_DRAFTS.md`](LINKEDIN_DRAFTS.md) are unposted and his to edit.
