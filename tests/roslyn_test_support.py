"""Opt-in integration setup for tests that need actual C# binding."""

import os
from pathlib import Path

from tools.source_map.adapters.catalog import load_batch_profiles


def has_roslyn():
    helper = os.environ.get("KB_TEST_ROSLYN_HELPER", "")
    return (bool(helper and os.environ.get("KB_TEST_ROSLYN_REFERENCES"))
            and (Path(helper).suffix.lower() != ".dll" or bool(os.environ.get("KB_TEST_DOTNET"))))


def roslyn_adapters():
    helper = os.environ["KB_TEST_ROSLYN_HELPER"]
    options = [f"helper={helper}", f"references={os.environ['KB_TEST_ROSLYN_REFERENCES']}"]
    if Path(helper).suffix.lower() == ".dll":
        options.append(f"dotnet={os.environ['KB_TEST_DOTNET']}")
    return load_batch_profiles("csharp-roslyn", options)
