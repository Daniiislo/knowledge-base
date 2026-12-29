"""Select trusted compiler-adapter profiles without consulting the scanned repository."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import stat

from tools.source_map.pipeline.batch import BatchAdapter


_CONFIG_BYTES = 16_384
_OPTION_LIMIT = 256
_REQUIRED_PATHS = frozenset({"helper", "references"})
_HOSTED_PATHS = _REQUIRED_PATHS | {"dotnet"}
_PATH_OPTION_SETS = (_REQUIRED_PATHS, _HOSTED_PATHS)
SUFFIXES = frozenset({".cs"})
MISSING_ADAPTER_ERROR = "C# files require a Roslyn batch adapter"
_CONTEXT_OPTIONS = frozenset({"defines", "global_usings"})
_CONFIG_HINT = (
    "Configure ~/.config/knowledge-base/roslyn.json with trusted helper and references paths "
    "(also dotnet for a framework-dependent DLL), or pass them via --adapter csharp-roslyn "
    "and --adapter-option."
)
_MISSING_CONFIG = f"C# requires a trusted Roslyn configuration. {_CONFIG_HINT}"


def _user_config_path() -> Path:
    # The tool user's home is stable across environments; the checkout is never a fallback.
    return Path.home() / ".config" / "knowledge-base" / "roslyn.json"


def _strict_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configured field")
        result[key] = value
    return result


def _read_config(path: Path) -> dict[str, str]:
    try:
        if not stat.S_ISREG(path.lstat().st_mode) or path.resolve(strict=True) != path:
            raise ValueError("The configuration must be a regular file at the user config path")
        with path.open("rb") as handle:
            raw = handle.read(_CONFIG_BYTES + 1)
        if len(raw) > _CONFIG_BYTES:
            raise ValueError("Configuration too large")
        settings = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_fields)
        if (not isinstance(settings, dict) or settings.keys() not in _PATH_OPTION_SETS
                or any(not isinstance(value, str) or not value
                       or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value)
                       for value in settings.values())):
            raise ValueError("Expected exactly helper and references, with dotnet only for hosted mode")
    except FileNotFoundError as exc:
        raise ValueError(_MISSING_CONFIG) from exc
    except (OSError, RuntimeError, ValueError) as exc:
        # The CLI should never print malformed config contents, which may contain secrets.
        raise ValueError(f"Invalid Roslyn configuration. {_CONFIG_HINT}") from exc
    return settings


def _context_overrides(options: dict[str, str]) -> dict[str, tuple[str, ...]]:
    result = {}
    for key in sorted(options):
        invalid = f"{key} must be a JSON array of unique, nonempty strings"
        text = options[key]
        if len(text) > _CONFIG_BYTES:
            raise ValueError(invalid)
        try:
            value = json.loads(text)
        except (ValueError, RecursionError) as exc:
            raise ValueError(invalid) from exc
        if (not isinstance(value, list) or len(value) > _OPTION_LIMIT
                or any(not isinstance(item, str) or not item or item != item.strip()
                       or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in item)
                       for item in value)
                or len(set(value)) != len(value)):
            raise ValueError(invalid)
        result[key] = tuple(value)
    return result


def _extractors(settings: dict[str, str], context: dict[str, tuple[str, ...]], *,
                projects=None, expected_support_hashes=None):
    from .roslyn import create_roslyn_extractors

    # The factory checks the trusted helper executable or DLL against the requested mode.
    host = Path(settings["dotnet"]) if "dotnet" in settings else None
    options = {"projects": projects} if projects is not None else {}
    if expected_support_hashes is not None:
        options["expected_support_hashes"] = expected_support_hashes
    return create_roslyn_extractors(Path(settings["helper"]), Path(settings["references"]), host, **options, **context)


def _extractor(settings: dict[str, str], context: dict[str, tuple[str, ...]], *, projects=None):
    return _extractors(settings, context, projects=projects)[0]


@lru_cache(maxsize=1024)
def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _identity(settings: dict[str, str], context: dict[str, tuple[str, ...]], projects=None, *,
              support_scope: tuple[str, ...] = (), support_hashes: dict[str, str] | None = None) -> str:
    # Hash contents rather than install paths, so the same compiler and context match across machines.
    helper = Path(settings["helper"])
    compiler = [helper, *(helper.parent / name for name in (
        "RoslynHelper.dll", "Microsoft.CodeAnalysis.dll", "Microsoft.CodeAnalysis.CSharp.dll"))]
    references = sorted(Path(settings["references"]).glob("*.dll"))
    # The provenance lists and hashes the files. Leave their names out here, so that a new file
    # does not look like a different compiler to everything that was read from the other files.
    rows = [{**{key: value for key, value in row.items() if key != "paths"},
             **({"references": [_file_digest(Path(ref)) for ref in row["references"]]}
                if "references" in row else {})} for row in projects or ()]
    document = {"compiler": {path.name: _file_digest(path) for path in compiler if path.is_file()},
                "references": {path.name: _file_digest(path) for path in references},
                "context": context, "projects": rows if projects is not None else None}
    if support_scope or support_hashes:
        document["support_scope"] = sorted(support_scope)
        document["support_hashes"] = dict(sorted((support_hashes or {}).items()))
    return hashlib.sha256(json.dumps(document, sort_keys=True).encode("utf-8")).hexdigest()


def _csharp_batch(extract, identity, extract_with_support=None) -> BatchAdapter:
    return BatchAdapter("csharp", SUFFIXES, extract, identity=identity,
                        extract_with_support=extract_with_support)


def explicit_adapter(options: dict[str, str], *, projects=None,
                     support_scope: tuple[str, ...] = (),
                     support_hashes: dict[str, str] | None = None) -> BatchAdapter:
    if options.keys() - _CONTEXT_OPTIONS not in _PATH_OPTION_SETS:
        raise ValueError("csharp-roslyn requires helper and references; a DLL also requires dotnet")
    context = _context_overrides({key: value for key, value in options.items() if key in _CONTEXT_OPTIONS})
    # Bind approved support hashes directly into the extractor so stale bytes fail before compilation.
    extract, raw_extract_support = _extractors(
        options, context, projects=projects, expected_support_hashes=support_hashes,
    )
    observed_support: dict[str, str] = {}

    def extract_with_support(sources, supports):
        result = raw_extract_support(sources, supports)
        if support_hashes is None:
            observed_support.clear()
            observed_support.update({p: hashlib.sha256(data).hexdigest() for p, data in supports.items()})
        return result

    return _csharp_batch(
        extract,
        lambda: _identity(
            options, context, projects, support_scope=support_scope,
            support_hashes=support_hashes if support_hashes is not None else (observed_support or None),
        ),
        extract_with_support=extract_with_support if projects is not None else None,
    )


def _local(path: Path) -> bool:
    return path.is_absolute() and not str(path).startswith(("\\\\", "//"))


def _inside_repository(path: Path, repository: Path | None) -> bool:
    if repository is None or not _local(path):
        return False
    return (path.is_relative_to(repository)
            or path.resolve().is_relative_to(repository))


def default_adapter(options: dict[str, str], repo_root: Path | None) -> BatchAdapter:
    if options.keys() - _CONTEXT_OPTIONS:
        raise ValueError("Use --adapter with --adapter-option for explicit Roslyn SDK paths")
    context = _context_overrides(options)

    def extract(sources):
        # The batch core only calls this for approved C# bytes. Other languages
        # do not inspect the user's config and do not start a compiler.
        try:
            path = _user_config_path()
            repository = repo_root.resolve() if repo_root is not None else None
            if not _local(path) or _inside_repository(path, repository):
                raise ValueError("Roslyn configuration must be local and outside the inspected repository.")
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"{_MISSING_CONFIG} {exc}") from exc

        settings = _read_config(path)
        try:
            if any(_inside_repository(Path(value), repository) for value in settings.values()):
                raise ValueError("Configured SDK paths must be outside the inspected repository.")
            compiler = _extractor(settings, context)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"Invalid Roslyn configuration. {_CONFIG_HINT} {exc}") from exc
        return compiler(sources)

    # Provenance asks for this only after an approved C# scan has already used the same file.
    return _csharp_batch(extract, lambda: _identity(_read_config(_user_config_path()), context))
