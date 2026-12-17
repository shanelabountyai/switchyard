# Switchyard: cost review

Written 2026-12-08 at closeout (D-132). **Measured figures only.** Where a figure was not read, it says so.
Switchyard is not deployed: there is no hosting, database, domain, model API or other paid service to review.

## Billable services the code uses

None. The package opens no network connection, reads no environment variable and calls no API (CLAUDE.md,
invariant SW-09). Providers are fakes. Prices in `fixtures/catalog/illustrative-catalog.yaml` are illustrative
and are not a cost of running anything.

## GitHub Actions (CI)

Read from the GitHub REST API on 2026-12-08: `GET repos/shanelabountyai/switchyard/actions/runs` and, for each
run, `GET .../actions/runs/{id}/timing`.

| Measure | Value | Range |
|---|---|---|
| Workflow runs | 38 (35 success, 2 failure, 1 in progress when read) | first started 2026-11-26T19:36:29Z, last 2026-12-08T14:30:33Z |
| Billable time (`billable.*.total_ms`, summed) | 0 ms | same |
| Run duration (`run_duration_ms`, summed) | 1,743,000 ms | same |

Run duration is wall-clock time reported by GitHub, not billed minutes. The repository is public (API field
`visibility: public`). The account's GitHub billing page was not read.

## Claude sessions that built it

**Not measured.** The phases were built in scheduled and interactive Claude sessions; no token, session or plan cost is
recorded anywhere in this repository, and this run had no way to read one.

## New billable pieces added at closeout

None. This closeout adds three documents, edits four existing ones and changes no code, dependency, workflow or setting.
