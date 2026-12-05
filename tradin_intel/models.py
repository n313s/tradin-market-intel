from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any


@dataclass(slots=True)
class Tick:
    symbol: str
    source: str
    received_ts: float
    event_ts: float | None = None
    bid: float | None = None
    ask: float | None = None
    last: float | None = None
    bid_size: float | None = None
    ask_size: float | None = None
    volume: float | None = None

    @property
    def price(self) -> float | None:
        if self.bid is not None and self.ask is not None and self.bid > 0 and self.ask > 0:
            return (self.bid + self.ask) / 2.0
        if self.last is not None and self.last > 0:
            return self.last
        if self.bid is not None and self.bid > 0:
            return self.bid
        if self.ask is not None and self.ask > 0:
            return self.ask
        return None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["price"] = self.price
        return data
