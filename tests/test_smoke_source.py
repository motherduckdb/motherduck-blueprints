"""Maintainer smoke tests should never consume local state or skip real package inputs."""

from pathlib import Path
import subprocess
import sys


def test_smoke_copy_excludes_local_state_and_preserves_packages(tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts/copy_smoke_source.py"
    source, destination = tmp_path / "source", tmp_path / "clean copy"
    keep = {
        "pyproject.toml", ".dive-preview/.env.example", ".github/workflows/ci.yaml",
        "dives/dist/src/dive.tsx", "flights/build/blueprint.yml", "guides/notes/guide.md",
        "src/md_blueprints/template_repo/.gitignore", "scripts/new-untracked-script.sh",
    }
    skip = {
        "build/old.py", "dist/old.whl", ".venv/bin/python", ".git/config", ".imports/temp",
        ".dive-preview/.env", ".dive-preview/.env.local", ".dive-preview/dist/index.html",
        ".dive-preview/src/dive.tsx", ".dive-preview/node_modules/vite/index.js",
        ".mypy_cache/cache.db-wal", ".pytest_cache/data", "src/md_blueprints.egg-info/SOURCES.txt",
        "tests/__pycache__/test.pyc", "src/untracked.pyc", "notes/local.md",
    }
    for name in keep | skip:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")
    subprocess.run([sys.executable, str(script), str(source), str(destination)], check=True)
    assert {str(p.relative_to(destination)) for p in destination.rglob("*") if p.is_file()} == keep
    for name in keep | skip:
        assert (source / name).read_text(encoding="utf-8") == name
