import inspect
from dataclasses import asdict, is_dataclass
from decimal import Decimal
from typing import Any


def decimal(value: Any) -> Decimal:
    return Decimal(str(value))


def weighted_average(w1: float, v1: float, w2: float, v2: float) -> float:
    total_weight = decimal(w1) + decimal(w2)
    if total_weight == 0:
        return 0.0
    return float((decimal(w1) * decimal(v1) + decimal(w2) * decimal(v2)) / total_weight)


def asdict_with_properties(instance) -> dict[str, Any]:
    if not is_dataclass(instance):
        raise ValueError("Instance is not a dataclass")
    d = asdict(instance)
    cls = type(instance)
    for name, _ in inspect.getmembers(cls, lambda m: isinstance(m, property)):
        val = getattr(instance, name)
        if is_dataclass(val):
            d[name] = asdict_with_properties(val)
        else:
            d[name] = val
    return d
