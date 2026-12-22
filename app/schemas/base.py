"""Schema base classes. Inherit one of these instead of repeating `model_config`."""

from pydantic import BaseModel, ConfigDict


class BaseSchema(BaseModel):
    """Root of every schema. Can be built from ORM objects."""

    model_config = ConfigDict(from_attributes=True)


class RequestSchema(BaseSchema):
    """Data coming in: unknown fields are rejected, surrounding spaces are removed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ResponseSchema(BaseSchema):
    """Data going out."""
