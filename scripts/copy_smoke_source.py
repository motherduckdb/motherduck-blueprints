"""Copy the working sources, including uncommitted changes, into an isolated smoke test."""

import shutil
import sys
from pathlib import Path


def copy_source(root: Path, destination: Path) -> None:
    ignore_local = shutil.ignore_patterns(
        ".git", ".venv", "node_modules", ".env", ".env.*", "__pycache__", "*.py[co]",
        ".mypy_cache", ".ruff_cache", ".pytest_cache", "*.egg-info", ".DS_Store", "*.log",
    )

    def ignore(directory: str, names: list[str]) -> set[str]:
        ignored = set(ignore_local(directory, names))
        ignored.discard(".env.example")
        relative = Path(directory).relative_to(root)
        # A package may itself be named build, dist or notes.
        if relative == Path("."):
            ignored.update({"build", "dist", "notes", ".imports"})
        elif relative == Path(".dive-preview"):
            ignored.add("dist")
        elif relative == Path(".dive-preview/src"):
            ignored.add("dive.tsx")
        return ignored

    shutil.copytree(root, destination, symlinks=True, ignore=ignore)


if __name__ == "__main__":
    copy_source(Path(sys.argv[1]), Path(sys.argv[2]))
