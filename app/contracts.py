"""The base types of the project's strict settings and model answers."""
from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints


def _decimal(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError('Money must be a decimal string, integer or Decimal; not a float')
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError('Invalid decimal amount') from exc
    if not result.is_finite():
        raise ValueError('Money must be finite')
    return result


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, strict=True)]
Amount = Annotated[Decimal, BeforeValidator(_decimal, json_schema_input_type=str | int), Field(ge=0)]


class Model(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
