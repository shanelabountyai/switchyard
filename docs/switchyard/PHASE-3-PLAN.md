# Switchyard: Phase 3 plan (admin views and reports)

Scope: let each of the four users in PRD section 2 see their answer without reading JSON. Static HTML pages built
from the ledger and trace files (budgets, ledger, breaker timeline, trace explorer, daily cost report), a
`switchyard policy diff` command, a `switchyard sweep` command for stale holds, and a report section for
`unsettled` holds and adjustments. **No real provider, no API key, no outbound network call, no live model call,
no server-side state, no CDN, nothing deployed.** Prices stay illustrative.

This file is a plan. It was written on 2026-12-05 in an unattended run that built nothing: no product code and
no dependency change. Judgment calls are rows D-077 to D-095 in `DECISIONS.md`. The next run builds from these
defaults unless Shane changes a row.

Done means: every exit criterion in section 2 passes, in CI where the criterion says CI.

Where this plan and the PRD disagree, the PRD wins and the difference is recorded. Where a worked example and
this plan disagree, the worked example wins. The three places this plan reads the PRD in a way that needs a note
are annotated in the PRD in the same pull request (section 12).

## 0. When the build starts

The build run starts only when PR #5 (Phase 2) has merged into `main`, and cuts `phase-3` from `main` (D-078).
Phase 2's two open exit criteria, X20 and X21 (the Yardstick target, D-064), do not block Phase 3: nothing in
Phase 3 calls Yardstick or depends on its target format. They stay open in `NEXT.md` as Phase 2 items until
Shane closes or waives them.

One known risk is carried in (D-065, D-075): Hypothesis 6.170.15 mixes literals from every loaded local module
into its generated data, so every new module in `src/` can shift the derandomized examples of
`tests/invariants/test_generators_reach.py`. Phase 3 adds modules. If that test goes red during the build, the
build stops and reports it. It does not edit the test, the generator or its thresholds without a new row from
Shane. D-065 option (a) (turn off the local-constant pool in a `tests/conftest.py`) is the fix that removes the
dependence, and it is Shane's call.

## 1. What Phases 1 and 2 left for Phase 3 to build on

| Earlier piece | How Phase 3 uses it |
|---|---|
| `cases.load_case` / `run_case` | One of the two view sources: a golden case is run in process and its traces, ledger and team config are rendered |
| `ledger.jsonl`, `traces.jsonl` written by `switchyard serve` (Phase 2 `server/sinks.py`) | The other view source. Read with `Ledger.from_jsonl` and `trace.from_jsonl`, which validate every line |
| `trace.reconcile` | Run before any page is written. Gains one keyword argument (section 6) |
| `report.daily_rows`, `render_markdown` | The daily cost page renders the same rows. `daily_rows` gains one keyword argument (section 6) |
| `Ledger.sweep(now, ttl_ms)` | Already releases holds at age `>= reservation_ttl_ms` with the `unsettled` flag (D-040). `switchyard sweep` wraps it around a file |
| `routing.route`, `routing.worst_case`, `config_io.config_version` | `policy diff` routes each sample request under both policies |
| `money.format_usd`, `clock.format_utc`, `clock.day_of`, `clock.period_of` | Every displayed amount, time, day and period |
| `canonical_json` (rejects floats) | `policy diff --json` output |
| `tests/http/replay.py` (`replay_case`) | Y10 renders views from the data directory of an HTTP replay and compares them with views from the in-process run |

Three facts about the code shape this plan:

1. **Breaker state changes are recorded only on traces** (`probe`, `breaker_opened`, `breaker_closed`,
   `breaker_open_skip` events, D-032, D-045). The ledger has none, and the data directory holds no breaker
   snapshot. So the breaker timeline is built from trace events alone (D-083).
2. **Limits are not in the ledger or the traces.** Soft limit, hard limit, overage policy and cap live in the
   team config. The budget view needs them, so "every number ties to a ledger or trace line" is read as "...or,
   for a limit, to a line of the team config" (D-081, PRD 14 annotated).
3. **A reserve closed by `sweep` has no trace.** A trace is written only after every attempt of a request has
   settled, so a hold that `sweep` released belongs to a request that never finished. `reconcile` reports such a
   reserve as `unclaimed_entry`, and `daily_rows` then refuses. Without a change, the "report section for
   `unsettled` holds" in `IMPLEMENTATION_PLAN.md` could never print (D-086, section 6).

## 2. Exit criteria

Each one names the check that decides it. "CI" means the `check` job on the Phase 3 pull request head. "Every
golden case" means all 15 case files.

| # | Criterion | Decided by |
|---:|---|---|
| Y1 | The gates pass: `uv sync --locked`, `ruff check`, `ruff format --check`, `mypy` (strict, `src` and `tests`), `pytest`, the example-report drift step, and the new example-views drift step (section 10). `tests/invariants/test_generators_reach.py` is part of `pytest` and passes unedited (section 0) | CI |
| Y2 | Earlier phases are untouched where they are a contract. `git diff --exit-code main -- fixtures/cases fixtures/catalog fixtures/policy fixtures/teams examples/provider-outage-report.md src/switchyard/server src/switchyard/engine.py src/switchyard/routing.py src/switchyard/budget.py src/switchyard/cache.py src/switchyard/breaker.py src/switchyard/ledger.py src/switchyard/models.py src/switchyard/clock.py src/switchyard/money.py src/switchyard/canonical.py src/switchyard/cases.py src/switchyard/providers` prints nothing. `git diff main --stat -- tests/` shows **only added files**: no existing test file changes | The command and the stat, pasted in the pull request body |
| Y3 | **Every number on every page ties to a source line.** For the pages of every golden case, of the served run in Y10 and of the swept run in Y14: every digit in visible text sits inside an element that carries `data-src`, and every `data-src` value parses under the grammar in section 5.2 and points at a line that exists | `tests/views/test_provenance.py::test_every_digit_has_a_source`, CI |
| Y4 | **The tie is right, not just present.** For each such element, a derivation written in the test (`tests/views/derive.py`, which imports no view code) recomputes the value from the cited lines by the element's `data-rule`, and also recomputes **which** lines that rule selects from the whole ledger and trace set. The value, the displayed text and the set of cited lines must all match | `tests/views/test_provenance.py::test_every_number_is_derived`, CI |
| Y5 | Worked examples show on the views with their PRD values and sources: WE-17 (c07 budget page: `support` 2026-11 spent 9,970 citing ledger lines 1, 3 and 5, held 0); WE-30 (c02 daily page: 6 requests, 6 ok, 11 attempts, 5 failed, 2,400 input and 72 output tokens, cost 650, `0.000650`); WE-08 to WE-11 (c02 breaker page: `alder` opened at 09:00:02.050Z, probe at 09:00:13.000Z, reopened at 09:00:13.050Z, probe at 09:00:24.000Z, closed at 09:00:24.400Z, one skip at 09:00:03.000Z); WE-22 (c11: two `support` periods, 2026-11 spent 9,950, 2026-12 spent 90); WE-23 (c12: the 90 on the 2026-11-30 daily row); WE-25 (c13: a `hit` with avoided 320); WE-04 (c01: a `no_route` trace page with an empty chain and no attempts table) | `tests/views/test_worked_examples_views.py`, CI |
| Y6 | Offline. No page holds a `<script>`, a `<link>` to a stylesheet, an `<iframe>`, an `<img>`, or any `href`/`src` that starts with a scheme or `//`. Every `href` resolves to a file the same run wrote, or to an `id` on the target page. `switchyard views` writes nothing outside `--out`. The SW-09 test passes unedited and its scan covers the new modules | `tests/views/test_offline.py`, `tests/invariants/test_sw09_fakes_only.py`, CI |
| Y7 | Deterministic (SW-01 for views). Each golden case rendered twice gives byte-identical files with the same names. No page holds a generation time, a host name or an absolute path | `tests/views/test_determinism_views.py`, CI |
| Y8 | Accessibility basics, as defined in section 5.5: language, title, one `h1`, no skipped heading level, a caption and scoped headers on every table, a skip link, a visible keyboard focus style, no positive `tabindex`, every link with text, unique ids, and a contrast ratio of at least 4.5:1 for every text and background pair in the palette (3:1 for the focus outline). Checked on every page of every golden case | `tests/views/test_a11y.py`, CI |
| Y9 | Hostile input renders as text. A served run (with an opening adjustment posted through `build_gateway(opening=...)`, the only way a served run gets a memo) whose request id, team, app, use case and that adjustment's memo hold `<script>`, `"`, `&`, `'` and a lone `>` produces pages where each appears escaped and no new element appears. A marker string sent as message content appears on no page (AC-E5) | `tests/views/test_escaping.py`, CI |
| Y10 | Views from a served run equal views from the case. For each of the 14 sequential cases, the case is replayed over HTTP into a data directory (`tests/http/replay.py`), the test writes the case's `teams` mapping as a D-073 file (`illustrative: true`, `teams:`), then `switchyard views --data-dir` renders it; the files equal those rendered from `--case` byte for byte, apart from the source label (section 5.1) | `tests/views/test_served_views.py`, CI |
| Y11 | A run that does not reconcile still renders, and says so. With a ledger that ends on an open reserve (a served run stopped mid-request), `switchyard views` exits 0, every page carries the banner with the difference count, the index lists each difference, and the open hold shows in `held` | `tests/views/test_pages.py::test_unreconciled_run_shows_banner`, CI |
| Y12 | `switchyard policy diff`. On the committed fixtures, PD-01 changes (rule `support-reply`; planned `alder-medium` worst case 18,000 before, `alder-small` 1,800 after, change -16,200; chain `[alder-medium]` before, `[alder-small, birch-small, alder-medium]` after) and PD-02 does not (rule `support-triage`, `alder-small`, 120 both). Exit 1 when any sample's rule or chain changes, 0 when none does (the same file against itself), 2 on bad input. `--json` writes canonical JSON. Output is byte-identical when run twice | `tests/test_policy_diff.py`, `tests/test_cli_phase3.py`, CI |
| Y13 | `switchyard sweep`. A hold at age `ttl - 1` is kept and one at age `ttl` is released (D-040), with flag `unsettled`, posted to the reserve's period. The output file starts with the input file's exact bytes and adds only `release` lines. The input file's bytes are unchanged. `--dry-run` writes nothing. An existing output path, a `--now` earlier than the last entry, and a malformed ledger exit 2 | `tests/test_sweep.py`, `tests/test_cli_phase3.py`, CI |
| Y14 | Unsettled holds are listed, not hidden and not fatal. After `sweep` of a ledger whose last request never finished on its **first** attempt: `daily_rows(..., allow_unsettled=True)` returns rows and the exceptions section lists the hold (release seq, reserve seq, team, period, request id, attempt, amount held); the views show it on the budget and daily pages. With the default (`allow_unsettled=False`) `daily_rows` still raises, as in Phase 1. A reserve closed by a release **without** `unsettled` (D-044), an unclaimed `settle`, and every AC-E3 mutation are still differences with the option on. Known limit, tested and stated: if the unfinished request had already settled an earlier attempt, that settle is unclaimed money with no trace, so it stays a difference and the report still refuses (the views render it with the banner) | `tests/test_exceptions.py`, CI |
| Y15 | `switchyard report` prints an "Unsettled holds and adjustments" section after the table when there is at least one, and reads files as well as cases (`--ledger`, `--traces`, `--teams`). For c02, which has neither, the output is unchanged (the existing drift step and `tests/test_cli.py::test_report_matches_committed_example` pass unedited). For c04 the section lists the opening adjustment | `tests/test_cli_phase3.py`, CI |
| Y16 | Integer money (SW-07). No new module creates a float, uses `/`, or calls `float(`; the existing scan covers them. Every `µUSD` figure is an `int` formatted with integer grouping, every USD figure is `format_usd` of the same `int` | `tests/invariants/test_sw07_integer_money.py`, `tests/views/test_provenance.py`, CI |
| Y17 | Honest labels. The sentence "Fake providers, illustrative prices. Not deployed." is: on every page, the text of the `<p class="label">` that follows the skip link as the second element of `<body>`; the first line of `policy diff` and `sweep` output; and the top-level `"label"` value in the `policy diff --json` file | `tests/views/test_pages.py::test_every_page_is_labelled`, `tests/test_cli_phase3.py`, CI |
| Y18 | Import boundaries. Importing `switchyard.views`, `switchyard.policy_diff`, `switchyard.sweep` or `switchyard.exceptions`, and running `views`, `policy diff`, `sweep` and `report`, loads neither `werkzeug` nor `switchyard.server` (checked in a subprocess's `sys.modules`) | `tests/test_cli_phase3.py::test_phase3_commands_do_not_import_the_server`, CI |
| Y19 | `README.md` has one status line for Phase 3 (built and tested offline, fakes, not deployed). `fixtures/README.md` describes the policy-diff fixtures. `NEXT.md` is updated. New decisions are rows in `DECISIONS.md` | The pull request diff |

The worked values in Y12 are illustrative and computed by hand from the catalog in PRD 3.3 (section 7,
`policy_diff.py`). The build's test is the real check; if it disagrees, follow section 14.

## 3. No new dependency (D-079)

Phase 3 adds no package. HTML is built from strings with the standard library's `html.escape`; parsing in tests
uses `html.parser`. No template engine, no JavaScript, no CSS framework, no web fonts.

| | stdlib strings + `html.escape` | Jinja2 (not in the lock) | MarkupSafe (in the lock, via Werkzeug) |
|---|---|---|---|
| Lock change | none | a new pin and `uv lock` (D-019: not until something needs it) | none, but it is Werkzeug's dependency, not ours |
| Escaping | explicit at one choke point (`views/html.py`) | autoescape | `Markup` / `escape` |
| Provenance (section 5.2) | each number goes through one helper | a filter, same idea | same as stdlib |
| What it costs | a few small helpers | a dependency and a template directory | coupling `views/` to the HTTP library's dependency tree, which Y18 forbids in spirit |

The pages are few and fixed (section 5.1), so a template engine buys little. This run changes no
`pyproject.toml` or `uv.lock`, and neither does the build.

## 4. Repository layout after Phase 3

New files are marked `+`. Changed files are marked `~`. Everything else is untouched.

```text
~ README.md (one status line)        ~ .github/workflows/ci.yml (one drift step, section 10)
  src/switchyard/
~   trace.py     ~ report.py     ~ config_io.py     ~ cli.py
+   exceptions.py          unsettled holds and adjustments (pure)
+   policy_diff.py         route sample requests under two policies (pure)
+   sweep.py               sweep a ledger file into a new file (file I/O)
+   views/__init__.py      a docstring only
+   views/sources.py       load a case or a data directory into ViewInputs (file I/O)
+   views/model.py         page models: every number with its sources (pure)
+   views/html.py          escaping, the palette, page and table helpers, the one number helper (pure)
+   views/render.py        page models -> {relative path: HTML}; write_site (file I/O only in write_site)
  tests/
+   views/__init__.py   + views/derive.py (independent derivations)   + views/htmlcheck.py (parser helpers)
+   views/test_provenance.py   + views/test_worked_examples_views.py   + views/test_offline.py
+   views/test_determinism_views.py   + views/test_a11y.py   + views/test_escaping.py
+   views/test_served_views.py   + views/test_pages.py   + views/test_model.py
+   test_exceptions.py   + test_sweep.py   + test_policy_diff.py   + test_cli_phase3.py
  fixtures/
+   policy-diff/illustrative-policy-cheaper.yaml    + policy-diff/illustrative-requests.yaml
~   README.md
  examples/
+   views/c02-provider-outage/        (written by `switchyard views`, checked for drift in CI; D-089)
  docs/switchyard/
~   DECISIONS.md   ~ ../../NEXT.md   (PRD.md is annotated by this plan's pull request, section 12)
```

## 5. The views

### 5.1 Inputs, outputs and the command

```text
switchyard views --case PATH --out DIR
switchyard views --data-dir DIR --teams PATH --out DIR
```

- **`--case`**: runs the case with `run_case` and renders its traces, ledger and team config. Source label: the
  case `id`.
- **`--data-dir`**: reads `ledger.jsonl` and `traces.jsonl` from a `switchyard serve` data directory, with the
  team config from `--teams` (the D-073 file shape). Source label: the directory's final path component. No
  absolute path appears on any page (Y7).
- Exactly one of the two. Never the running server: there is no admin endpoint (D-080).
- `--out` must not exist or must be an empty directory; anything else exits 2 (as D-057). Files are created with
  exclusive create.
- Exit 0 when the pages are written, **even when `reconcile` finds differences** (the banner says so, D-085);
  exit 2 on bad input. The report stays the strict tool.

Pages written (all paths relative; links between them are relative):

| Path | For | What it shows |
|---|---|---|
| `index.html` | everyone | Source label, the reconcile result (clean, or each difference), counts of traces and ledger lines, links to the other pages |
| `budgets.html` | team lead | One table per team: one row per period that has a ledger line: spent, held, committed, soft limit, hard limit, overage policy, cap, ceiling, remaining (`hard - spent`), adjustments, reserves above the soft limit, reserves above the hard limit, unsettled releases. Then the "Unsettled holds and adjustments" section (5.4). Teams in the config with no ledger line are named with the words "no ledger entries" |
| `ledger.html` | finance reviewer | Every entry in `seq` order, each row with `id="L<seq>"`: seq, time, team, period, kind, request, attempt, amount (µUSD and USD), the `ref_seq` as a link to `#L<ref_seq>`, flags, memo |
| `breakers.html` | platform owner | One table per provider, in provider-id order: every breaker event from every trace (5.3), each with time, event, state after, and a link to the trace page that caused it. Then per provider: attempts, failed attempts, skipped calls, retries, and `no_retry` counts by reason |
| `traces/index.html` | app developer | One row per trace in file order: request id (link), team, status, cache, cost, attempts, arrival time |
| `traces/T000001.html` … (at least six digits, more when a run has more traces; zero-padded to the width of the largest number so names sort) | app developer | One page per trace, named by its line number in the trace file, never by request id (D-082): the request fields, `model_hint`, `config_version`, the route (rule, limits, every reason with tier, worst case and declared latency, chain), cache status and `avoided_micro`, events, attempts (with `reserve_seq` and `settle_seq` linked to `../ledger.html#L<seq>`), flags, cost |
| `daily.html` | finance reviewer | The rows of `daily_rows(..., allow_unsettled=True)` with the PRD 8.3 footnote, then the section in 5.4. If the run has differences other than unsettled holds, the page says the report cannot be built and lists them instead of rows |

Every page starts with the same header: the label line (Y17), the source label, and the reconcile banner.

### 5.2 Every number has a source (D-081)

Every digit a page shows is written by one helper in `views/html.py`, `num(value, refs, rule, text)`, into an
element that names its sources:

```html
<data value="9970" data-rule="spent" data-src="L1 L3 L5">9,970</data>
<time datetime="2026-11-02T09:00:02.050Z" data-rule="field:at_ms" data-src="T3.e1">2026-11-02T09:00:02.050Z</time>
```

`data-src` is a list of references separated by single spaces. The grammar is closed; a reference never holds a
caller-controlled name, so a team called `a.b c` or `<script>` cannot break it (D-081):

```text
refs  = "" | ref *(" " ref)
ref   = "L" seq | "T" n [ "." ( "a" k | "e" i | "r" i ) ] | "K" t "." field | "R" i | "S"
seq, n, k, i, t = 1*DIGIT (no leading zero)      field = 1*( "a"-"z" | "_" )
```

| Reference | Points at |
|---|---|
| `L<seq>` | the ledger entry with that `seq` |
| `T<n>` | the `n`-th trace (1-based): the `n`-th non-empty line of the trace file, or the `n`-th trace of the case run |
| `T<n>.a<k>` | attempt number `k` of that trace |
| `T<n>.e<i>` / `T<n>.r<i>` | event `i` / route reason `i` (1-based, in the trace's order) |
| `K<t>.<field>` | a field of the `t`-th team in the team config, teams sorted by name (limits, overage, cap, cache TTL) |
| `R<i>` | the `i`-th difference in the sorted list `reconcile` returns (with the run's explained reserves, 5.4) |
| `S` | the source label (a case id or a directory name) |

An empty `data-src` is allowed only when the rule selects no line (a sum over nothing is `0`).

`data-rule` says how the value comes from the cited lines. Rule arguments are drawn from closed sets (a field
name, a status, an outcome, an event code, a `no_retry` reason, a flag, a column name), never from input names;
the provider, team or period an element belongs to is given by the cited lines, not spelled in the rule. The rules,
and the independent derivation the test applies (Y4):

| Rule | Value | Lines it must cite |
|---|---|---|
| `spent` | sum of `amount_micro` | every `settle` and `adjustment` of the team and period |
| `held` | sum of `amount_micro` | every `reserve` of the team and period with no `settle` or `release` pointing at it |
| `committed` | spent + held | the union of the two |
| `remaining` | hard limit − spent | the `spent` lines and `K<t>.hard_limit_micro` |
| `ceiling` | hard limit + cap (cap counted only for `allow_with_flag`) | `K<t>.hard_limit_micro`, `K<t>.overage`, `K<t>.overage_cap_micro` |
| `limit:<field>` | the config field | `K<t>.<field>` |
| `sum:adjustments` | sum of `amount_micro` | every `adjustment` of the team and period |
| `count:<what>` | the number of cited items | exactly the items that match, from this closed list: `traces`, `ledger`, `status:<status>`, `reserve_flag:<flag>`, `unsettled_release`, `adjustment`, `attempt`, `outcome:<outcome>`, `failed_attempt` (timeout, server_error, rate_limited), `event:<code>`, `no_retry:<reason>`, `differences`. Scoped to the cited items' team and period (budgets) or provider (breakers) |
| `entry:<field>` | that field of the one cited ledger entry (`seq`, `ts_ms`, `attempt`, `ref_seq`, `amount_micro`, `period`, `request_id`, `team`, `memo`) | one `L` |
| `field:<name>` | that field of the one cited trace, attempt, event or reason (`event.detail.<key>` and `reason.detail.<key>` included) | one `T…` |
| `age` | `ts_ms` of the first cited entry minus `ts_ms` of the second (a release and the reserve it closes) | two `L` |
| `duration` | `finished_ms − started_ms` of one attempt, or of one trace | one `T<n>.a<k>` or one `T<n>` |
| `key:period` / `key:day` | the period or UTC day that heads a budget or daily row | every line the row's figures cite |
| `report:<column>` | the daily row's column | by the table below |
| `difference` | the text of one difference | one `R<i>` |
| `label` | the source label | `S` |

Which items a daily-row column cites (PRD 8.3's day rules decide which ones fall on the row):

| Columns | Cites |
|---|---|
| `requests`, the six status counts, `cache_hits`, the four flag counts, `avoided_micro` | `T<n>` of each trace that arrived that day |
| `attempts`, `failed_attempts`, `input_tokens`, `output_tokens`, `cost_micro`, `cost_usd` | `T<n>.a<k>` of each attempt reserved that day (the trace side; `reconcile` already ties each attempt to its settle) |
| `adjustments_micro` | `L` of each adjustment dated that day |
| `spent_micro` (period-to-date) | `L` of each settle and adjustment in the period up to the end of that day by accounting time |
| `soft_limit_micro`, `hard_limit_micro` | `K<t>.<field>` (blank, with no digit, for a team with no config) |
| `remaining_micro` | the `spent_micro` items and `K<t>.hard_limit_micro` |

Text rules, checked by the same test: an amount in µUSD is shown with comma grouping (`f"{value:,}"`), with a
leading ASCII hyphen-minus when negative (as `format_usd` does); an amount in USD is `format_usd(value)` with the
same `value`; a time is `format_utc(ms)`, a day is `day_of(ms)`, a period is the period string; a name or memo is
the field's text, escaped. Static text in the templates holds no digit at all. The `<title>` holds no digit either:
it is the page's kind and "Switchyard views", without the source label. Text inside `<style>` and attribute
values are not visible text and are not scanned (but `href` targets are checked by Y6).

This is why Y3 and Y4 are strong: Y3 makes it impossible to print a number without naming its source, and Y4
makes it impossible to name the wrong sources or to sum them wrongly, because the test re-selects the lines
itself.

### 5.3 The breaker timeline (D-083)

Built only from trace events whose code is `probe`, `breaker_opened`, `breaker_closed` or `breaker_open_skip`.
The subject of the first three is the provider (D-045). For a skip the subject is the model and the provider is in
`detail.provider` (`engine.py` writes it; c02's fourth trace holds `{"provider": "alder"}`). The model id's
spelling is never parsed for a provider name. `retry` and `no_retry` events name a model and carry no provider;
each is counted against the provider of the attempt that immediately precedes it in the same trace (the failed
attempt it follows). Events are ordered by (`at_ms`, trace line, event index). "State after" is derived
from the code: `probe` gives `half_open`, `breaker_opened` gives `open`, `breaker_closed` gives `closed`, and a
skip leaves the state as it was.

The page says plainly that it shows state changes recorded on traces (PRD 5.2), not a continuous state: an
`open` breaker becomes `half_open` only when a request asks.

### 5.4 Unsettled holds and adjustments (D-086)

One section, on `budgets.html`, `daily.html` and in `switchyard report` (5.6 and section 6):

- **Unsettled holds**: each `release` with the `unsettled` flag: release seq and time, the reserve it closes
  (seq, time, team, period, request id, attempt, amount held), and the age at release. The note under it is the
  PRD 6.1 sentence: if the provider did bill, the fix is a manual `adjustment`.
- **Adjustments**: each `adjustment`: seq, time, team, period, signed amount, memo.

### 5.5 Accessibility basics (D-090)

"Basics" means exactly these checks, run by `tests/views/test_a11y.py` on every page, with no browser and no
added package:

1. `<html lang="en">`, a non-empty `<title>`, `<meta charset="utf-8">` and a viewport meta.
2. Exactly one `<h1>`. Heading levels never skip (an `h3` only under an `h2`).
3. Every `<table>` has a `<caption>`; every `<th>` has `scope="col"` or `scope="row"`; no table is used for layout.
4. The first link on the page is a skip link to `#main`, and `<main id="main">` exists.
5. The style sheet has a `:focus-visible` rule with a solid outline at least 2px wide. No element has a positive
   `tabindex`. Every interactive element is a native `<a href>`; there are no buttons, forms or scripts.
6. Every link has non-empty text. Every `id` on a page is unique.
7. Colour: `views/html.py` declares the palette as data: a list of `(selector, text colour, background colour)`
   pairs plus the focus outline colour (one light theme), and generates the colour rules of the style sheet from
   that list; no other rule sets a colour. The test asserts both that the style sheet's colour rules are exactly
   the generated ones and that every pair has a WCAG relative-luminance contrast ratio of at least 4.5:1, and the
   outline at least 3:1 against the page background. The ratio is computed in the test (floats there are fine;
   SW-07 scans `src/` only). Status is never shown by colour alone: the word is always printed.

This is not a WCAG conformance claim, and the pull request says so. No screen reader or browser audit is run.

### 5.6 Display formats (D-092)

Amounts in µUSD with comma grouping, and in USD with `format_usd` where the PRD shows USD. Times in UTC with
milliseconds (`format_utc`). Latency and other durations as integer milliseconds. No relative `t=` times: a data
directory has no case start, and Y10 needs both sources to render the same. Large runs are not paginated; one
file per trace (Not in Phase 3).

## 6. Changes to earlier modules

Each change is additive, and each is guarded the same way: **every Phase 1 and Phase 2 test passes with no
edit** (Y2). If a change needs an existing assertion or golden value to move, stop and report both derivations.

| File | Change | Why |
|---|---|---|
| `trace.py` | `reconcile(traces, entries, *, explained_reserves: frozenset[int] = frozenset())`. A reserve whose `seq` is in the set is not reported as `unclaimed_entry`. Nothing else changes; the default gives Phase 1's result exactly | Fact 3 in section 1. The caller decides which reserves are explained, so `reconcile` keeps one job |
| `report.py` | `daily_rows(traces, entries, teams, *, allow_unsettled: bool = False)`. When true it passes `exceptions.unsettled_reserve_seqs(traces, entries)` as `explained_reserves`. `render_exceptions_markdown(section)` renders 5.4 as Markdown, or `""` when the section is empty. `render_markdown(rows, title, *, source: Literal["case", "files"] = "case")`: the default keeps today's bytes (the c02 example); `"files"` replaces the two sentences that are untrue for `serve` files ("from a golden case run under a fake clock" becomes "from ledger and trace files", and "found no difference" becomes "found no difference other than the unsettled holds listed below" when the section is not empty). `--json` output is unchanged: the rows only; the section is Markdown only | The report section in `IMPLEMENTATION_PLAN.md`; an honest preface for file input |
| `config_io.py` | `load_sample_requests_file(path)`: the D-073 shape with key `requests`, a list of request mappings validated as `Request`; duplicate `request_id` is a `ConfigError` | `policy diff` input |
| `cli.py` | New commands `views`, `sweep` and a `policy` sub-app with `diff`. `report` keeps `CASE` as its first argument and gains `--ledger`, `--traces`, `--teams` (used together, instead of `CASE`); it passes `allow_unsettled=True` and appends `render_exceptions_markdown` after the table when it is not empty (D-091) | The three commands in `IMPLEMENTATION_PLAN.md`, and a way to report on swept files |
| `PRD.md` | Annotated by this plan's pull request (section 12) | CLAUDE.md: a PRD change is made in the same change, with a row |

What is **not** changed: the engine, routing, budget checks, the cache, the breaker, the ledger, the models,
the HTTP server, every fixture that exists, and the Markdown of `render_markdown` itself (the section is a
separate function, so the c02 example stays byte-identical).

If `tests/test_cli.py` turns out to depend on `report`'s exact signature in a way the new options break, the
fallback is a separate `switchyard report-files` command, recorded in a new row. It is not expected: the
existing tests pass `CASE` positionally.

## 7. New modules

### `exceptions.py` (pure)

- **In / out.** `UnsettledHold` (release seq and ts, reserve seq and ts, team, period, request id, attempt,
  amount held, age), `AdjustmentLine` (seq, ts, team, period, amount, memo), `Section` (both tuples).
  `unsettled_reserve_seqs(traces, entries) -> frozenset[int]`: reserves that no trace attempt claims and that a
  `release` carrying `unsettled` closes. `section(traces, entries) -> Section`.
- **Invariants.** A reserve closed by a release without `unsettled` is never in the set (D-044 stays a
  difference). A claimed reserve is never in the set.
- **Tests.** Y14. A hand-built ledger: request A settles normally and has a trace; request B reserves and never
  finishes; `sweep` releases B. Then: the set is `{B's reserve}`; `reconcile` with it is clean; without it
  reports `unclaimed_entry`; the AC-E3 mutations of PRD 8.4 are each still reported with it.

### `sweep.py` (file I/O)

- **In / out.** `sweep_file(ledger_path, out_path, now_ms, ttl_ms, *, dry_run) -> list[LedgerEntry]`. Reads
  the input bytes, requires them to be canonical (every line equals `canonical_json` of its parsed entry, no
  blank line, a final newline; otherwise exit 2, because a re-serialised file would not start with the input's
  bytes), loads them with `Ledger.from_jsonl`, calls `Ledger.sweep(now_ms, ttl_ms)`, and (unless `dry_run`)
  writes the input bytes **copied unchanged** followed by the canonical release lines to `out_path` with
  exclusive create. Files written by `serve` are canonical (Phase 2 X17).
- **CLI.** `switchyard sweep --ledger PATH --policy PATH --now 2026-12-01T00:00:00.000Z --out PATH
  [--dry-run]`. The TTL is the policy's `engine.reservation_ttl_ms` (rules are data; no TTL option). `--now` is
  required and parsed by `clock.parse_utc`: the command never reads the system clock, so the same inputs give
  the same file. Prints the label line and one line per release; exit 0 whether or not anything was released.
- **Why a new file (D-087).** `switchyard serve` holds `ledger.jsonl` open while it runs, and two writers on one
  append-only file is the race the ledger lock exists to prevent. Writing a new file keeps the input untouched,
  and Y13 proves the output only appends. A person swaps the files when nothing is running.
- **Invariants.** The output's first bytes equal the input. `--now` before the last entry's `ts_ms`, an
  existing `--out`, and a malformed line exit 2 before anything is written.
- **Tests.** Y13.

### `policy_diff.py` (pure)

- **In / out.** `policy_diff(old: RoutingPolicy, new: RoutingPolicy, catalog: Catalog, samples:
  Sequence[Request]) -> PolicyDiff`. Per sample: rule id, chain, planned model (or none), planned worst case (or
  none), and the whole-request bound `max_attempts * effective max_cost_micro` (PRD 4.1), before and after, and
  `changed` when the rule id or the chain differs. Per policy pair: `config_version` before and after, and the
  rule ids added, removed and changed (any field), sorted. `render_markdown(diff)` and `to_json(diff)`
  (`canonical_json`).
- **CLI.** `switchyard policy diff OLD NEW --catalog PATH --requests PATH [--json PATH]`. Markdown to stdout,
  first line the label. Exit 1 if any sample changed, 0 if none, 2 on bad input (D-088). When the two
  `config_version` values differ the output adds: "Applying NEW changes `config_version`, so every cache entry
  stops matching (PRD 7.1)."
- **Fixtures (illustrative).** `fixtures/policy-diff/illustrative-requests.yaml` holds two samples:
  PD-01, the WE-03 request (support / helpdesk / reply-draft / draft, 3,000 in, max out 1,500), and PD-02, the
  WE-01 triage request (400 in, max out 50). `illustrative-policy-cheaper.yaml` is the illustrative policy
  with one change: rule `support-reply` lists tiers `economy, standard` instead of `standard, premium`.
- **The worked values, by hand from PRD 3.3** (illustrative):
  - PD-01 before: as WE-03, chain `[alder-medium]`, worst case 18,000.
  - PD-01 after: economy `alder-small` (3,000 × 200,000 + 1,500 × 800,000) / 1,000,000 = 1,800 and
    `birch-small` (3,000 × 250,000 + 1,500 × 1,000,000) / 1,000,000 = 2,250, both candidates; standard
    `alder-medium` 18,000 candidate and `birch-medium` 22,500 `excluded_cost` (limit 20,000). Chain
    `[alder-small, birch-small, alder-medium]`, planned `alder-small`, worst case 1,800, change -16,200. Whole-
    request bound 3 × 20,000 = 60,000 before and after.
  - PD-02: `support-triage` both times, `alder-small`, worst case 120 (WE-01). Not changed.
  - So the command exits 1. The rule summary names `support-reply` as changed.
- **Tests.** Y12. Hypothesis: a policy diffed against itself never reports a change; swapping OLD and NEW swaps
  every before and after.

### `views/sources.py` (file I/O)

- **In / out.** `ViewInputs` (source label, traces in order, ledger entries, team configs).
  `from_case(path)` and `from_data_dir(dir, teams_path)`. A data directory is read **line by line**: each
  non-empty line is validated as one `LedgerEntry` or `Trace`, and the entries are kept as a list. It does not
  go through `Ledger.from_jsonl`, whose `from_entries` raises `LedgerError` on a seq gap, a double close or a
  settle above its reserve; those are exactly the broken runs D-085 wants rendered with a banner, and
  `reconcile` reports them. Page models compute balances from the entry list, not from a `Ledger`. A line that
  is not valid JSON or fails its model is a `ConfigError` naming the file and line number (exit 2); pydantic's
  `ValidationError` is caught and converted, never left to escape.

### `views/model.py` (pure)

- **In / out.** `Num(value: int, refs: tuple[str, ...], rule: str)` and `Stamp(ms: int, refs, rule)`. One
  builder per page: `index_model`, `budgets_model`, `ledger_model`, `breakers_model`, `trace_index_model`,
  `trace_model`, `daily_model`. Each takes `ViewInputs` and returns frozen dataclasses that hold `Num`/`Stamp`
  values and plain strings, never formatted numbers.
- **Invariants.** Iteration is sorted or in file order on purpose. No clock, no I/O, no float.
- **Tests.** `tests/views/test_model.py`: each builder on a small hand-built input, plus Y5's values at model
  level.

### `views/html.py` (pure)

- **In / out.** `esc(text)` (the one call to `html.escape`, with `quote=True`), `num(n: Num, kind)` for µUSD,
  USD, counts and milliseconds, `stamp(s: Stamp)`, `table(caption, headers, rows)`, `page(title, label, banner,
  body, depth)`, the palette tokens and the style sheet text.
- **Invariants.** No other module calls `html.escape` or writes a digit into markup. Every string from an input
  goes through `esc`.

### `views/render.py` (pure, except `write_site`)

- **In / out.** `render_site(inputs) -> dict[str, str]` (relative path to HTML, sorted) and
  `write_site(site, out_dir)` (exclusive create, refuses a non-empty directory).

## 8. Test helpers

- `tests/views/derive.py`: the independent derivations of section 5.2's rules, written against the Phase 1
  models and PRD 8.3. It imports nothing from `switchyard.views` or `switchyard.report`. It is deliberately a
  second implementation: if it and the views disagree, one of them is wrong, and the build finds out which by
  hand, as with a worked example.
- `tests/views/htmlcheck.py`: an `html.parser` subclass that collects visible text with its enclosing elements,
  every element's attributes, headings, tables, links and ids, and checks that tags balance.
- Served runs for Y9, Y10, Y11 and Y14 come from `tests/http/replay.py` and from the Phase 1 `Ledger` API; no
  file is committed for them.

## 9. Build order

Tests first inside each step. Run the gates after each step. Commit each step on its own, naming files.

| Step | Work | Files | Acceptance |
|---:|---|---|---|
| 1 | Re-read `DECISIONS.md` for any row Shane changed or added after D-095, D-065 (a) in particular. Confirm #5 is merged and cut `phase-3` from `main`. Run the gates once and record the baseline. If D-065 (a) has not been taken, measure the risk before writing code: add a throwaway, uncommitted stub module under `src/switchyard/` holding literals like those the views will hold (`"T"`, `"L"`, `".html"`, small integers), run the full suite, record the `test_generators_reach` result, and delete the stub. If it goes red, stop here and report (section 0) | none committed | Baseline gates as on `main`; the stub measurement recorded in `NEXT.md` |
| 2 | Exceptions: `exceptions.py`, the `reconcile` keyword, `daily_rows(allow_unsettled=)`, `render_exceptions_markdown`. **Checkpoint: the whole existing suite passes unedited** | `exceptions.py`, `trace.py`, `report.py`, `tests/test_exceptions.py` | Y14; Y2 so far |
| 3 | Sweep | `sweep.py`, `cli.py`, `tests/test_sweep.py`, `tests/test_cli_phase3.py` | Y13 |
| 4 | Policy diff and its fixtures | `policy_diff.py`, `config_io.py`, `cli.py`, `fixtures/policy-diff/*`, `tests/test_policy_diff.py`, `tests/test_cli_phase3.py` | Y12 |
| 5 | View sources and page models, with the independent derivations | `views/__init__.py`, `views/sources.py`, `views/model.py`, `tests/views/__init__.py`, `tests/views/derive.py`, `tests/views/test_model.py` | Y5 at model level |
| 6 | HTML helpers and rendering; provenance, offline, accessibility and escaping tests | `views/html.py`, `views/render.py`, `tests/views/htmlcheck.py`, `tests/views/test_provenance.py`, `test_offline.py`, `test_a11y.py`, `test_escaping.py`, `test_pages.py`, `test_worked_examples_views.py` | Y3 to Y6, Y8, Y9, Y11, Y17 |
| 7 | `switchyard views`; served-run equivalence; determinism | `cli.py`, `tests/views/test_served_views.py`, `tests/views/test_determinism_views.py` | Y7, Y10 |
| 8 | `switchyard report` file options and the exceptions section | `cli.py`, `tests/test_cli_phase3.py` | Y15, Y18 |
| 9 | Committed example views and the CI drift step | `examples/views/c02-provider-outage/*`, `.github/workflows/ci.yml` | Y1 |
| 10 | README status line, `fixtures/README.md`, `DECISIONS.md`, `NEXT.md`, independent review, draft pull request | docs | Y19 |

After each step that adds a module, run `uv run pytest tests/invariants/test_generators_reach.py` inside the
full suite. If it fails, stop (section 0).

## 10. How the build stays offline

- **There is still no upstream.** Phase 3 reads files and writes files. It never starts the server and never
  calls a provider, fake or otherwise, except through `run_case` and the in-process HTTP replay in tests, which
  use the Phase 1 fakes.
- **The pages need no network.** No script, no external stylesheet, no font, no image, no absolute URL (Y6).
  The style sheet is inline in each page.
- **SW-09 is untouched and still applies.** Note for the build: its text scan looks for the needle `import time`,
  which also matches `from datetime import timedelta`; use `clock.py`'s helpers instead of importing `datetime`
  names in new modules.
- **SW-09's import scan:** `views/` imports `html` (the standard library's markup escaping, not
  `http`), `pathlib` and the Phase 1 modules. No new import is on the forbidden list, so the scan needs no
  exception and no edit.
- **No clock.** `sweep` takes `--now`; the views and `policy diff` read no time at all. The existing scan for
  real time and sleep covers the new modules.
- **CI** gains one step and no secret; its permissions stay `contents: read`:

  ```yaml
  - name: example views are up to date
    run: |
      rm -rf examples/views/c02-provider-outage
      uv run switchyard views --case fixtures/cases/c02-provider-outage.yaml --out examples/views/c02-provider-outage
      test -z "$(git status --porcelain examples/)"
  ```

  `git status --porcelain` catches a changed, a deleted and an added file, which `git diff` alone would miss
  for an added one.

## 11. PRD and plan items Phase 3 closes

| Item | Where it is stated | Proved by |
|---|---|---|
| Budget view: period-to-date spent, held, limits, flags, per team | `IMPLEMENTATION_PLAN.md` Phase 3; PRD 14 | Y3 to Y5 |
| Breaker timeline: state changes and skipped calls per provider | same | Y5 (WE-08 to WE-11) |
| Trace explorer: route reasons, events, attempts, charges with ledger `seq` links | same | Y5, Y6 (every link resolves) |
| Daily cost report as a view | same | Y5 (WE-30) |
| Static HTML from the files, no CDN, no server-side state | same | Y6, Y10 |
| `switchyard policy diff old.yaml new.yaml` with planned model and worst-case cost before and after | `IMPLEMENTATION_PLAN.md`; PRD 9 step 2; PRD 14 | Y12 |
| `switchyard sweep` for stale reserves | `IMPLEMENTATION_PLAN.md`; PRD 6.1, Q11; Phase 2 plan 5.6 | Y13 |
| A report section for `unsettled` holds and adjustments | `IMPLEMENTATION_PLAN.md` | Y14, Y15 |
| Every number on a view traced by a test to a ledger or trace line | `IMPLEMENTATION_PLAN.md` exit gate; PRD 14 | Y3, Y4 |
| Views render from the golden cases offline | same | Y1 (drift step), Y6, Y7 |
| Accessibility basics: headings, table headers, contrast, keyboard focus | `IMPLEMENTATION_PLAN.md` exit gate | Y8 |
| AC-E5 (no message text) on the views | PRD 8.4 | Y9 |

PRD section 9 (the Yardstick gate) stays a design. `policy diff` is its step 2 input; nothing in Phase 3 runs
Yardstick or adds a CI step that does.

## 12. PRD annotations made by this plan's pull request

Three short notes, each naming its row. No worked example, expected value or acceptance criterion changes.

| PRD place | Note | Row |
|---|---|---|
| 8.3, after "The report runs `reconcile` first…" | From Phase 3: a reserve that no trace claims and that `sweep` closed with an `unsettled` release is listed in the report's "Unsettled holds and adjustments" section instead of being counted as a difference. Any other unclaimed entry is still a difference | D-086 |
| 9, step 2 | Until rules carry `eval` blocks, the sample requests come from a file passed with `--requests` | D-088 |
| 14, Phase 3 exit gate | "Every number on a view ties to a ledger or trace line, or, for a limit, to the team config" | D-081 |

## 13. Open items, each with the default that stands

| # | Item | Default the build uses | Row |
|---:|---|---|---|
| 1 | Decision numbering: the prompt said start at D-076, but `main` already holds D-076 (merge if green) | Rows start at D-077 | D-077 |
| 2 | Phase 2 is not closed (X20, X21) | Phase 3 starts once #5 is merged; X20 and X21 stay open as Phase 2 items | D-078 |
| 3 | The Hypothesis local-constant risk (D-065, D-075) | Stop if `test_generators_reach` goes red; no test change without Shane | D-078 |
| 4 | `retry` and `no_retry` events carry no provider | Counted against the provider of the attempt just before the event in the same trace. (A skip's provider is in its `detail.provider`, so no catalog is needed) | D-083 |
| 5 | What happens to views when `reconcile` finds differences | Render, banner, exit 0 | D-085 |
| 6 | Whether `policy diff` exits 1 on a rule change that no sample exercises | No: exit codes follow the samples; the rule summary still lists it | D-088 |
| 7 | Committed example views and a CI drift step | Yes, for c02 only | D-089 |
| 8 | Dark theme | Not in Phase 3; one light palette, contrast-checked | D-090 |
| 9 | Carried "Shane to confirm" rows: D-012, D-014, D-015, D-016, D-022, D-038, D-058 | Each default stands. Phase 3 displays their effects (per-attempt holds, the cap, the UTC month, the cache rules) and changes none | D-093 |

## 14. Not in Phase 3

- Real providers, API keys, any outbound call, any deployment, any hosting, any account.
- An admin HTTP endpoint, a page served by the gateway, authentication, live refresh, or any JavaScript.
- Charts and graphs. Tables only: every figure must carry its source, and a chart cannot.
- Pagination, search, or a size cap for very large runs (one file per trace; D-094).
- Editing the ledger in place, a `sweep` endpoint, or a sweep that runs on a timer.
- Running Yardstick, the `eval` block in rules, or any CI step for the PRD section 9 gate.
- Resume from existing files, a database, more than one process.
- A dark theme, a WCAG conformance claim, a screen-reader or browser audit.
- New worked examples in PRD section 11, or any change to a case file, the catalog, the policy or the teams file.
- Any load, throughput or latency measurement. No performance number is claimed.
- The demo script, the full README and release notes (Phase 4).

## 15. Risks and how to handle them

- **A view and the independent derivation disagree.** Do not edit either to match. Work out by hand from the
  ledger lines which is right, as with a worked example. If the PRD's day rule is ambiguous, record the reading.
- **An existing test needs an edit.** Stop. A section 6 change is not additive. Report the test and both values.
- **`test_generators_reach` goes red when a new module loads.** Stop and report (section 0). This is the most
  likely stop in this phase.
- **Y10 differs beyond the source label.** A view is reading something only one source has (breaker end state,
  case `start_at`, the catalog). Remove that dependence; do not loosen the comparison.
- **The provenance test is slow on the served runs.** Keep the runs small. Never sample pages or skip digits.
- **Scope creep.** No charts, no JavaScript, no endpoint. See section 14.

## 16. Pull request for Phase 3

Branch `phase-3` cut from `main` after #5 merges. One draft pull request titled "switchyard: Phase 3 (admin
views and reports)". Body: what was built; the exit criteria table with met, failed or open for each and the
real output of the gates; the test files added (and the statement that none was changed); the new rows; reviewer
findings; "Not verified" (at least: no browser or screen-reader check, no WCAG claim, no measurement); and
"You:" steps. Then stop. Do not start Phase 4.
