import importlib
import inspect
import pkgutil

from pydantic import BaseModel

import app.schemas
from app.schemas.base import BaseSchema


def test_every_schema_inherits_the_project_base() -> None:
    for module_info in pkgutil.iter_modules(app.schemas.__path__):
        module = importlib.import_module(f"app.schemas.{module_info.name}")

        for name, member in inspect.getmembers(module, inspect.isclass):
            if issubclass(member, BaseModel) and member is not BaseModel:
                assert issubclass(member, BaseSchema), f"{module.__name__}.{name}"
