from __future__ import annotations

from importlib.metadata import metadata, version
from importlib.resources import files

from prompt_data_separator import __version__


def test_version_matches_distribution() -> None:
    assert __version__ == version("prompt-data-separator")


def test_distribution_metadata_is_complete() -> None:
    meta = metadata("prompt-data-separator")

    assert meta["Name"] == "prompt-data-separator"
    assert meta["License-Expression"] == "MIT"
    assert meta["Requires-Python"] == ">=3.10"


def test_py_typed_marker_is_packaged() -> None:
    assert (files("prompt_data_separator") / "py.typed").is_file()
