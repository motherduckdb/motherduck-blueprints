"""Run explicitly with make journey-smoke; requires Node and npm for the README builds."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from md_blueprints.init import run_init
from md_blueprints.project import Project


def test_generated_readme_journey(tmp_path: Path) -> None:
    run_init(tmp_path)
    cli = Path(sys.executable).parent / "md-blueprints"

    marker = "smoke-environment-marker"
    env = {**os.environ, "VITE_MOTHERDUCK_TOKEN": marker}

    def run(*args: str) -> str:
        return subprocess.check_output(args, cwd=tmp_path, env=env, text=True, stderr=subprocess.STDOUT)

    project = Project(tmp_path)
    starter = ["wikipedia-pageviews-ingest", "wikipedia-pageviews"]
    assert project.all_blueprint_names() == starter
    assert (tmp_path / "examples/ncs-field-recovery/blueprint.yml").is_file()
    assert not (tmp_path / "projects/ncs-field-recovery").exists()

    run("git", "init", "-b", "main")
    run("git", "config", "user.name", "Journey Test")
    run("git", "config", "user.email", "journey@example.test")
    run("git", "add", ".")
    run("git", "commit", "-m", "initial starter")
    base = run("git", "rev-parse", "HEAD").strip()

    # Execute README commands using the candidate CLI instead of downloading a released version.
    readme = (tmp_path / "README.md").read_text()
    fence = chr(96) * 3
    blocks = re.findall(fence + r"bash\n(.*?)" + fence, readme, flags=re.DOTALL)
    commands = [line for block in blocks for line in block.splitlines() if line.strip()]
    assert commands == [
        "make list", "make validate", "make render-preview wikipedia-pageviews",
        "make preview-smoke wikipedia-pageviews", "make new-project revenue", "make validate",
    ]
    outputs = [run("make", f"CLI={cli}", *shlex.split(command)[1:]) for command in commands]
    assert "Depends on: wikipedia-pageviews-ingest" in outputs[0]
    assert "Validation passed for 2 blueprint(s)." in outputs[1]
    assert "wikipedia_pageviews_preview_feature_local" in outputs[2]
    assert "Validation passed for 3 blueprint(s)." in outputs[-1]
    dist = tmp_path / ".dive-preview/dist"
    assert (dist / "index.html").is_file()
    assert any(dist.rglob("*.js"))
    assert not any(marker.encode() in p.read_bytes() for p in dist.rglob("*") if p.is_file())

    run("git", "switch", "-c", "test/first-preview")
    manifest = tmp_path / "flights/wikipedia-pageviews-ingest/blueprint.yml"
    assert "flights/wikipedia-pageviews-ingest/blueprint.yml" in readme
    manifest.write_text(re.sub(r"^description:.*$", "description: My first deployment", manifest.read_text(), flags=re.M))
    run("git", "add", str(manifest))
    run("git", "commit", "-m", "customize starter")
    project = Project(tmp_path)
    changed = project.changed_blueprints(base=base, head="HEAD")
    assert changed == ["wikipedia-pageviews-ingest"]
    for target in ("preview", "prod"):
        assert project.deployment_blueprint_names(target, changed) == starter
        project.validate(targets=[target], branch="test/first-preview")
