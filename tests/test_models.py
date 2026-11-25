"""Every pydantic model of the three packages can be built at runtime.

A model's field annotations are evaluated by pydantic at runtime, so the names they use
must be imported for real, not under `if TYPE_CHECKING:`. Ruff knows this for direct
`BaseModel` subclasses only (`runtime-evaluated-base-classes`); a model inheriting from
another project model (e.g. `CommandEntry(RouteDescriptor)`) slips through, and the
mistake only shows when the model is first instantiated, at runtime.
"""

import importlib
import inspect
import pkgutil

import pytest
from pydantic import BaseModel

PACKAGES = ("contractsKIT", "modulesKIT", "LuraminaKIT")


def project_models() -> list[type[BaseModel]]:
    """Import every module of the packages and collect the models they define.

    Returns:
        The models, each listed once, in a stable order.
    """
    models: dict[str, type[BaseModel]] = {}
    for package_name in PACKAGES:
        package = importlib.import_module(package_name)
        for info in pkgutil.walk_packages(package.__path__, prefix=f"{package_name}."):
            module = importlib.import_module(info.name)
            for _, cls in inspect.getmembers(module, inspect.isclass):
                if issubclass(cls, BaseModel) and cls.__module__ == module.__name__:
                    models[f"{cls.__module__}.{cls.__qualname__}"] = cls
    return [models[name] for name in sorted(models)]


@pytest.mark.parametrize("model", project_models(), ids=lambda model: model.__qualname__)
def test_model_is_fully_defined(model: type[BaseModel]) -> None:
    """Every name used in the model's annotations resolves at runtime."""
    _ = model.model_rebuild(raise_errors=True)

    assert model.__pydantic_complete__
