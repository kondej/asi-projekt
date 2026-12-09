import math
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from asi_project.api.settings import PersistenceMode

ALLOWED_MONTHS = frozenset(
    {"Jan", "Feb", "Mar", "Apr", "May", "Jun", "June", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"}
)
ALLOWED_VISITOR_TYPES = frozenset({"Returning_Visitor", "New_Visitor", "Other"})


def _parse_strict_int(value: object) -> int:
    if isinstance(value, bool | np.bool_):
        raise ValueError("Wartość musi być liczbą całkowitą, a nie typu logicznego.")
    if isinstance(value, int | np.integer):
        return int(value)
    raise ValueError("Wartość musi być liczbą całkowitą.")


def _parse_strict_float(value: object) -> float:
    if isinstance(value, bool | np.bool_):
        raise ValueError("Wartość musi być liczbą rzeczywistą, a nie typu logicznego.")
    if isinstance(value, int | float | np.integer | np.floating):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("Wartość musi być skończoną liczbą rzeczywistą.")
        return parsed
    raise ValueError("Wartość musi być liczbą rzeczywistą.")


def _parse_strict_bool(value: object) -> bool:
    if isinstance(value, bool | np.bool_):
        return bool(value)
    raise ValueError("Wartość musi być typu logicznego (bool).")


def _validate_non_blank_str(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Wartość musi być napisem.")
    if not value.strip():
        raise ValueError("Wartość tekstowa nie może być pusta.")
    return value


StrictNonNegativeInt = Annotated[int, BeforeValidator(_parse_strict_int), Field(ge=0)]
StrictPositiveInt = Annotated[int, BeforeValidator(_parse_strict_int), Field(ge=1)]
StrictNonNegativeFloat = Annotated[
    float,
    BeforeValidator(_parse_strict_float),
    Field(ge=0.0, allow_inf_nan=False),
]
StrictUnitFloat = Annotated[
    float,
    BeforeValidator(_parse_strict_float),
    Field(ge=0.0, le=1.0, allow_inf_nan=False),
]
StrictBoolean = Annotated[bool, BeforeValidator(_parse_strict_bool)]
BinaryLabel = Annotated[Literal[0, 1], BeforeValidator(_parse_strict_int)]
NonBlankStr = Annotated[str, BeforeValidator(_validate_non_blank_str), Field(min_length=1)]


class PredictRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "Administrative": 2,
                    "Administrative_Duration": 45.5,
                    "Informational": 0,
                    "Informational_Duration": 0.0,
                    "ProductRelated": 18,
                    "ProductRelated_Duration": 620.0,
                    "BounceRates": 0.01,
                    "ExitRates": 0.025,
                    "SpecialDay": 0.0,
                    "Month": "Nov",
                    "OperatingSystems": 2,
                    "Browser": 2,
                    "Region": 1,
                    "TrafficType": 2,
                    "VisitorType": "Returning_Visitor",
                    "Weekend": False,
                }
            ]
        },
    )

    Administrative: StrictNonNegativeInt
    Administrative_Duration: StrictNonNegativeFloat
    Informational: StrictNonNegativeInt
    Informational_Duration: StrictNonNegativeFloat
    ProductRelated: StrictNonNegativeInt
    ProductRelated_Duration: StrictNonNegativeFloat
    BounceRates: StrictUnitFloat
    ExitRates: StrictUnitFloat
    SpecialDay: StrictUnitFloat
    Month: NonBlankStr
    OperatingSystems: StrictPositiveInt
    Browser: StrictPositiveInt
    Region: StrictPositiveInt
    TrafficType: StrictPositiveInt
    VisitorType: NonBlankStr
    Weekend: StrictBoolean

    @field_validator("Month")
    @classmethod
    def _validate_month(cls, value: str) -> str:
        if value.strip() not in ALLOWED_MONTHS:
            allowed = ", ".join(sorted(ALLOWED_MONTHS))
            raise ValueError(f"Niepoprawny miesiąc {value!r}; dozwolone: {allowed}.")
        return value

    @field_validator("VisitorType")
    @classmethod
    def _validate_visitor_type(cls, value: str) -> str:
        if value.strip() not in ALLOWED_VISITOR_TYPES:
            allowed = ", ".join(sorted(ALLOWED_VISITOR_TYPES))
            raise ValueError(f"Niepoprawny typ odwiedzającego {value!r}; dozwolone: {allowed}.")
        return value


class PredictResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prediction: BinaryLabel
    probability: StrictUnitFloat
    model_version: NonBlankStr


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    model_version: NonBlankStr
    persistence: PersistenceMode
