"""Enroll KS GO accounts into HitUp warmup (idempotent, no fabricated persona)."""

from __future__ import annotations

import asyncio

from database import add_account, get_account, get_persona, save_persona
from warmup_sqlite import init_warmup_schema
from warmup_runtime import FullWarmupRuntime
from work import ensure_warmup_program

GROUPS = {
    "Russia": [1148, 1155, 1156, 1161, 1164],
    "Portugal": [1150, 1153, 1159, 1160, 1167],
    "Japan": [1149, 1152, 1157, 1163, 1166],
}


async def main() -> None:
    init_warmup_schema()
    runtime = FullWarmupRuntime()
    enrolled = []
    for country, ids in GROUPS.items():
        for ks_go_id in ids:
            session_id = str(ks_go_id)
            existing = get_account(session_id)
            if existing:
                account_id = existing["id"]
            else:
                account_id = add_account(
                    session_id=session_id,
                    phone_number=f"ksgo:{ks_go_id}",
                    country=country,
                    min_daily_activity=2,
                    max_daily_activity=3,
                    provider="ks_go",
                )
            if not account_id:
                raise RuntimeError(f"enrollment_failed:{ks_go_id}")
            if not get_persona(account_id):
                save_persona(
                    account_id,
                    {
                        "country": country,
                        "activity_level": "moderate",
                        "personality_traits": [],
                        "interests": [],
                        "communication_style": "neutral",
                        "full_description": "",
                        "background_story": "",
                    },
                )
            ensure_warmup_program(account_id)
            await runtime._ensure_program(account_id)
            enrolled.append(
                {"local_id": account_id, "ks_go_id": ks_go_id, "country": country}
            )
    print("ENROLLED", enrolled)
    print("LOCAL_IDS=" + ",".join(str(item["local_id"]) for item in enrolled))


if __name__ == "__main__":
    asyncio.run(main())