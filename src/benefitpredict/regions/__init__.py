"""Registered markets. Only registered modules may be loaded by the CLI."""

from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from types import ModuleType


@dataclass(frozen=True)
class Region:
    slug: str
    name: str

    def output(self, override: Path | None = None) -> Path:
        return override if override is not None else Path("site") / self.slug

    def data_output(self, override: Path | None = None) -> Path:
        if override is not None:
            return override
        if self.slug.startswith("wa/"):
            from .wa import wa_data_root
            return wa_data_root() / self.slug.removeprefix("wa/")
        return self.output()

    def module(self, component: str) -> ModuleType:
        package = self.slug.replace("/", ".").replace("-", "_")
        return import_module(f"{__name__}.{package}.{component}")


DEFAULT_REGION = "wa/king"
REGIONS = {DEFAULT_REGION: Region(DEFAULT_REGION, "King County, WA")}
