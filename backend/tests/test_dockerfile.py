"""Keep the Dockerfile COPY list in sync with modules the served app imports."""

from __future__ import annotations

import ast
import re
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DOCKERFILE = BACKEND_DIR.parent / "Dockerfile"
COPY_BACKEND = re.compile(r"^COPY\s+backend/(\S+)\s+")


def _dockerfile_backend_copies() -> set[str]:
    copied: set[str] = set()
    for raw in DOCKERFILE.read_text().splitlines():
        line = raw.strip()
        if line.startswith("#"):
            continue
        match = COPY_BACKEND.match(line)
        if match:
            copied.add(match.group(1).rstrip("/"))
    return copied


def _is_copied(relative_posix: str, copied: set[str]) -> bool:
    if relative_posix in copied:
        return True
    return any(
        relative_posix == prefix or relative_posix.startswith(f"{prefix}/")
        for prefix in copied
    )


def _copied_python_files(copied: set[str]) -> list[Path]:
    files: list[Path] = []
    for target in sorted(copied):
        path = BACKEND_DIR / target
        if path.is_file() and path.suffix == ".py":
            files.append(path)
        elif path.is_dir():
            files.extend(sorted(path.rglob("*.py")))
    return files


def _local_module_path(module_name: str) -> Path | None:
    if not module_name:
        return None
    candidate = BACKEND_DIR.joinpath(*module_name.split("."))
    module_file = candidate.with_suffix(".py")
    package_init = candidate / "__init__.py"
    if module_file.is_file():
        return module_file
    if package_init.is_file():
        return package_init
    return None


def _relative_import_base(py_file: Path, level: int) -> Path:
    base = py_file.parent
    for _ in range(level - 1):
        base = base.parent
    return base


def _resolve_relative_module(py_file: Path, level: int, module: str | None) -> Path | None:
    base = _relative_import_base(py_file, level)
    if module:
        candidate = base.joinpath(*module.split("."))
    else:
        candidate = base
    try:
        candidate.relative_to(BACKEND_DIR)
    except ValueError:
        return None
    module_file = candidate.with_suffix(".py")
    package_init = candidate / "__init__.py"
    if module_file.is_file():
        return module_file
    if package_init.is_file():
        return package_init
    return None


def _imported_backend_modules(py_file: Path) -> set[Path]:
    tree = ast.parse(py_file.read_text(), filename=str(py_file))
    found: set[Path] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                path = _local_module_path(alias.name)
                if path is not None:
                    found.add(path)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                path = _resolve_relative_module(py_file, node.level, node.module)
                if path is not None:
                    found.add(path)
                if node.module:
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    path = _resolve_relative_module(py_file, node.level, alias.name)
                    if path is not None:
                        found.add(path)
                continue
            if not node.module:
                continue
            path = _local_module_path(node.module)
            if path is not None:
                found.add(path)
            for alias in node.names:
                if alias.name == "*":
                    continue
                path = _local_module_path(f"{node.module}.{alias.name}")
                if path is not None:
                    found.add(path)
    return found


def test_dockerfile_copies_imported_backend_modules() -> None:
    copied = _dockerfile_backend_copies()
    missing: list[str] = []
    for py_file in _copied_python_files(copied):
        for imported in sorted(_imported_backend_modules(py_file)):
            relative = imported.relative_to(BACKEND_DIR).as_posix()
            if not _is_copied(relative, copied):
                source = py_file.relative_to(BACKEND_DIR).as_posix()
                missing.append(f"{source} imports {relative}")
    assert missing == [], (
        "Dockerfile is missing COPY lines for backend modules imported by "
        "the served app:\n  " + "\n  ".join(missing)
    )
