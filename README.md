# switchyard

LLM gateway: routing, fallback, caching and per-team budgets. Work in progress.

Status: Phase 2 (an HTTP front on 127.0.0.1 in front of fake providers) is built and tested offline, with fakes
only. It is not deployed. Phase 2 is not closed: see `NEXT.md` for the open exit criteria.

Status: Phase 3 (static HTML admin views, `switchyard views`, `policy diff`, `sweep`, and an unsettled-holds
section in `report`) is built and tested offline, with fake providers and illustrative prices. It is not
deployed. Phase 3 is not closed until its pull request's CI is green and the Phase 2 pull request has merged:
see `NEXT.md`. Example pages for the provider-outage case are in `examples/views/c02-provider-outage/`.
