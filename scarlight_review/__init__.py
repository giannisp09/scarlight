"""Read-only, evidence-linked reviews of completed Scarlight sessions."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _release_version() -> str:
    root = Path(__file__).resolve().parents[1]
    if (root / "pyproject.toml").is_file() and (root / "scarlight").is_file():
        import tomllib

        with (root / "pyproject.toml").open("rb") as config:
            return tomllib.load(config)["project"]["version"]
    try:
        return version("scarlight-review")
    except PackageNotFoundError:
        return version("scarlight")


__version__ = _release_version()
