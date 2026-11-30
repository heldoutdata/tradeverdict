"""Symbol specification: the broker numbers that decide what a trade really costs."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Mapping

# MT5 numbers weekdays from Sunday = 0 (ENUM_DAY_OF_WEEK).
# Python's datetime.weekday() numbers them from Monday = 0.
_MT5_DAY_NAMES = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]

SWAP_MODES = ("points", "money", "interest")


def mt5_day_to_python(day: int) -> int:
    """Convert an MT5 day of week (Sunday = 0) to Python's (Monday = 0)."""
    if not 0 <= day <= 6:
        raise ValueError(f"day of week must be 0..6, got {day}")
    return (day - 1) % 7


def _parse_day(value: Any) -> int:
    if isinstance(value, str):
        name = value.strip().lower()
        if name not in _MT5_DAY_NAMES:
            raise ValueError(f"unknown weekday name: {value!r}")
        return _MT5_DAY_NAMES.index(name)
    return int(value)


@dataclass(frozen=True)
class SymbolSpec:
    """Contract and cost details for one symbol.

    Money fields are in the account currency unless the name says otherwise.

    swap_mode:
      "points"   swap_long / swap_short are in points per lot per night
                 (MT5 SYMBOL_SWAP_MODE_POINTS), paid in the profit currency.
      "money"    swap_long / swap_short are account-currency amounts per lot
                 per night (SYMBOL_SWAP_MODE_CURRENCY_DEPOSIT).
      "interest" swap_long / swap_short are annual percentages of the
                 position's notional value, charged per night on a 360-day year
                 (SYMBOL_SWAP_MODE_INTEREST_CURRENT).
    swap_triple_day uses the MT5 numbering, Sunday = 0, so Wednesday = 3.
    profit_to_account converts one unit of the profit currency into the
    account currency. Use 1.0 when they are the same.
    """

    symbol: str
    contract_size: float
    point: float
    spread_points: float = 0.0
    commission_per_lot_rt: float = 0.0
    swap_long: float = 0.0
    swap_short: float = 0.0
    swap_mode: str = "points"
    swap_triple_day: int = 3
    volume_min: float = 0.01
    volume_step: float = 0.01
    volume_max: float = 100.0
    profit_to_account: float = 1.0

    def __post_init__(self) -> None:
        if self.swap_mode not in SWAP_MODES:
            raise ValueError(f"swap_mode must be one of {SWAP_MODES}, got {self.swap_mode!r}")
        if self.contract_size <= 0 or self.point <= 0:
            raise ValueError("contract_size and point must be positive")
        if self.volume_min <= 0 or self.volume_step <= 0:
            raise ValueError("volume_min and volume_step must be positive")
        if self.profit_to_account <= 0:
            raise ValueError("profit_to_account must be positive")
        mt5_day_to_python(self.swap_triple_day)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SymbolSpec":
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown spec fields: {sorted(unknown)}")
        values = dict(data)
        if "swap_triple_day" in values:
            values["swap_triple_day"] = _parse_day(values["swap_triple_day"])
        return cls(**values)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SymbolSpec":
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover
            raise ImportError("reading YAML specs needs PyYAML: pip install pyyaml") from exc
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(yaml.safe_load(fh))

    @classmethod
    def from_mt5(cls, info: Any, profit_to_account: float = 1.0,
                 commission_per_lot_rt: float = 0.0) -> "SymbolSpec":
        """Build a spec from a MetaTrader5 ``symbol_info()`` result.

        MT5 does not expose commission through symbol_info, so pass it in.
        Swap modes other than points, deposit currency and current-price
        interest are not supported yet and raise ValueError.
        """
        mode_map = {1: "points", 4: "money", 5: "interest"}
        mode = mode_map.get(int(info.swap_mode))
        if mode is None:
            raise ValueError(f"MT5 swap_mode {info.swap_mode} is not supported yet")
        return cls(
            symbol=info.name,
            contract_size=float(info.trade_contract_size),
            point=float(info.point),
            spread_points=float(info.spread),
            commission_per_lot_rt=commission_per_lot_rt,
            swap_long=float(info.swap_long),
            swap_short=float(info.swap_short),
            swap_mode=mode,
            swap_triple_day=int(info.swap_rollover3days),
            volume_min=float(info.volume_min),
            volume_step=float(info.volume_step),
            volume_max=float(info.volume_max),
            profit_to_account=profit_to_account,
        )
