from pathlib import Path

import pytest
from verification.mbt.adapters.replay import replay_trace

TRACE_ROOT = Path("verification/mbt/traces")
TRACES = sorted(TRACE_ROOT.glob("*.itf.json"))


@pytest.mark.asyncio
@pytest.mark.parametrize("path", TRACES, ids=lambda path: path.name)
async def test_verified_itf_scenarios_run_through_real_domain_services(path: Path) -> None:
    await replay_trace(path)
