from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

import yaml

from app.core.config import get_settings

_ONE_MILLION = Decimal("1000000")
_COST_QUANT = Decimal("0.00000001")


@dataclass(frozen=True)
class ModelPrice:
    input_per_1m: Decimal
    output_per_1m: Decimal
    simulated: bool


class PricingTable:
    def __init__(
        self,
        models: dict[str, ModelPrice],
        defaults: dict[str, ModelPrice],
        version: str = "unknown",
    ) -> None:
        self._models = models
        self._defaults = defaults
        self.version = version

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PricingTable":
        file_path = Path(path)
        if not file_path.exists():
            fallback = ModelPrice(Decimal("0"), Decimal("0"), False)
            return cls(models={}, defaults={"unknown": fallback}, version="missing")

        data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
        models = {
            name.lower(): ModelPrice(
                input_per_1m=Decimal(str(entry.get("input_per_1m", 0))),
                output_per_1m=Decimal(str(entry.get("output_per_1m", 0))),
                simulated=bool(entry.get("simulated", False)),
            )
            for name, entry in (data.get("models") or {}).items()
        }
        defaults = {
            name.lower(): ModelPrice(
                input_per_1m=Decimal(str(entry.get("input_per_1m", 0))),
                output_per_1m=Decimal(str(entry.get("output_per_1m", 0))),
                simulated=bool(entry.get("simulated", False)),
            )
            for name, entry in (data.get("defaults") or {}).items()
        }
        return cls(models=models, defaults=defaults, version=str(data.get("version", "unknown")))

    def lookup(self, model: str, provider: str) -> ModelPrice:
        candidates = [
            model.lower(),
            f"{provider.lower()}/{model.lower()}",
        ]
        # Strip provider prefix if passed as gemini/gemini-2.5-flash
        if "/" in model:
            candidates.append(model.split("/", 1)[1].lower())

        for key in candidates:
            if key in self._models:
                return self._models[key]

        # Prefix fallback for versioned model aliases (e.g., gemini-2.5-flash-001)
        model_lower = candidates[0]
        for key in sorted(self._models.keys(), key=len, reverse=True):
            if model_lower.startswith(key):
                return self._models[key]

        return (
            self._defaults.get(provider.lower())
            or self._defaults.get("unknown")
            or ModelPrice(Decimal("0"), Decimal("0"), False)
        )

    def calculate_cost_usd(
        self,
        model: str,
        provider: str,
        input_tokens: int,
        output_tokens: int,
    ) -> tuple[Decimal, bool]:
        price = self.lookup(model=model, provider=provider)
        in_cost = (Decimal(max(0, input_tokens)) / _ONE_MILLION) * price.input_per_1m
        out_cost = (Decimal(max(0, output_tokens)) / _ONE_MILLION) * price.output_per_1m
        total = (in_cost + out_cost).quantize(_COST_QUANT, rounding=ROUND_HALF_UP)
        return total, price.simulated


@lru_cache(maxsize=1)
def get_pricing_table() -> PricingTable:
    return PricingTable.from_yaml(get_settings().pricing_config_path)
