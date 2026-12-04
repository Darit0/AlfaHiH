from decimal import Decimal
from math import isfinite

from app.domain.services.validation import DomainError


def number(value: Decimal) -> float:
    try:
        result = float(value)
    except OverflowError as error:
        raise DomainError("KPI_RANGE", "Расчёт превышает диапазон чисел API.") from error
    if not isfinite(result):
        raise DomainError("KPI_RANGE", "Расчёт превышает диапазон чисел API.")
    return result


def parameters(source: dict) -> dict:
    return {key: source[key] for key in ("monthly_volume", "hourly_cost_rub")}


def _metrics(steps: list[dict], context: dict) -> dict[str, Decimal]:
    active = sum((Decimal(str(step["processing_min"])) for step in steps), Decimal(0))
    waiting = sum((Decimal(str(step["waiting_min"])) for step in steps), Decimal(0))
    hours = Decimal(str(context["monthly_volume"])) * active / 60
    return {
        "active_minutes": active,
        "waiting_minutes": waiting,
        "cycle_minutes": active + waiting,
        "monthly_labor_hours": hours,
        "monthly_labor_cost_rub": hours * Decimal(str(context["hourly_cost_rub"])),
    }


def calculate(steps: list[dict], context: dict) -> dict:
    return {key: number(value) for key, value in _metrics(steps, context).items()}


def _reduction(saved: Decimal, baseline: Decimal) -> float | None:
    return number(saved / baseline * 100) if baseline else None


def compare(source: dict, steps: list[dict], overrides: dict) -> dict:
    original = parameters(source)
    effective = original | overrides
    baseline = _metrics(source["steps"], effective)
    target = _metrics(steps, effective)
    active_saved = baseline["active_minutes"] - target["active_minutes"]
    cycle_saved = baseline["cycle_minutes"] - target["cycle_minutes"]
    return {
        "original_context": original,
        "comparison_context": overrides,
        "effective_context": effective,
        "as_is": {key: number(value) for key, value in baseline.items()},
        "to_be": {key: number(value) for key, value in target.items()},
        "delta": {
            "active_saved_per_case_min": number(active_saved),
            "cycle_saved_per_case_min": number(cycle_saved),
            "monthly_labor_hours_saved": number(baseline["monthly_labor_hours"] - target["monthly_labor_hours"]),
            "gross_labor_saving_rub_per_month": number(baseline["monthly_labor_cost_rub"] - target["monthly_labor_cost_rub"]),
            "active_reduction_percent": _reduction(active_saved, baseline["active_minutes"]),
            "cycle_reduction_percent": _reduction(cycle_saved, baseline["cycle_minutes"]),
        },
    }
