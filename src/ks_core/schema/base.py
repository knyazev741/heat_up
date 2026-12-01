from __future__ import annotations

from datetime import datetime

import pydantic
from pydantic import ConfigDict


def serialize_datetime(x: datetime) -> int:
    return int(x.timestamp())


class BaseModel(pydantic.BaseModel):
    model_config = ConfigDict(
        use_enum_values=True,
        populate_by_name=True,
        str_strip_whitespace=True,
    )

    def to_telegram_html(self) -> str:
        return "?"
