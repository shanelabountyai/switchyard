"""Runs the view tests render: every golden case, a served run, a run stopped mid-request, and that run swept.

Served runs come from the Phase 2 wiring and the Phase 1 ledger API; no file is committed for them
(PHASE-3-PLAN.md section 8). Everything is illustrative and runs on the fake providers.
"""

from __future__ import annotations

import pytest

from tests.views import sites


@pytest.fixture(scope="session")
def served_c02(tmp_path_factory: pytest.TempPathFactory) -> sites.Site:
    return sites.served_case_site(sites.CASE_BY_ID["c02-provider-outage"], tmp_path_factory.mktemp("served"))


@pytest.fixture(scope="session")
def unfinished(tmp_path_factory: pytest.TempPathFactory) -> sites.Site:
    return sites.unfinished_site(tmp_path_factory.mktemp("unfinished"), swept=False)


@pytest.fixture(scope="session")
def swept(tmp_path_factory: pytest.TempPathFactory) -> sites.Site:
    return sites.unfinished_site(tmp_path_factory.mktemp("swept"), swept=True)


@pytest.fixture(scope="session")
def every_site(served_c02: sites.Site, unfinished: sites.Site, swept: sites.Site) -> list[sites.Site]:
    return [*(sites.case_site(path) for path in sites.CASES), served_c02, unfinished, swept]
