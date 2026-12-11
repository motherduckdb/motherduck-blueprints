from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from md_blueprints import __version__
from md_blueprints.init import run_init
from md_blueprints.project import Project


REPO_ROOT = Path(__file__).resolve().parents[1]
ACTION_PIN = re.compile(r"motherduckdb/motherduck-blueprints(?:\.git|/\.github/workflows/[^/@\s]+\.ya?ml)?@v(\d+\.\d+\.\d+)")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def _customer_docs() -> list[Path]:
    mapping = json.loads((REPO_ROOT / "src/md_blueprints/asset-map.json").read_text(encoding="utf-8"))
    shipped = [REPO_ROOT / source for destination, source in mapping.items() if destination.startswith("template_repo/") and source.endswith(".md")]
    template = REPO_ROOT / "src/md_blueprints/template_repo"
    return shipped + sorted(template.glob("*.md"))


def test_documented_action_pins_match_package_version() -> None:
    documents = [REPO_ROOT / "README.md", *_customer_docs()]
    stale = {
        f"{path.relative_to(REPO_ROOT)}@v{version}"
        for path in documents
        for version in ACTION_PIN.findall(path.read_text(encoding="utf-8"))
        if version != __version__
    }
    assert not stale, f"Update documented action pins to v{__version__}: {sorted(stale)}"


def _heading_ids(path: Path) -> set[str]:
    headings = re.findall(r"^#{1,6} (.+)$", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    return {re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-") for heading in headings}


def test_readme_and_shipped_links_resolve_in_their_actual_repositories(tmp_path: Path) -> None:
    # Validate the shipped tree. A link to a package's src/ is valid, a link to
    # the tooling repository's src/, tests/ or MAINTAINING.md cannot resolve.
    run_init(tmp_path)
    failures = []
    for root, paths in ((REPO_ROOT, [REPO_ROOT / "README.md"]), (tmp_path, list(tmp_path.rglob("*.md")))):
        for path in paths:
            text = path.read_text(encoding="utf-8")
            # Syntax examples and shell expressions in code are not Markdown links.
            prose = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.DOTALL)
            for link in LINK.findall(prose):
                if link.startswith(("http://", "https://", "mailto:")):
                    continue
                filename, _, anchor = link.partition("#")
                target = (path.parent / filename).resolve() if filename else path
                if not target.is_relative_to(root) or not target.exists():
                    failures.append(f"{path.relative_to(root)} -> {link}")
                elif anchor and target.suffix == ".md" and anchor not in _heading_ids(target):
                    failures.append(f"{path.relative_to(root)} -> {link}")
    assert not failures, failures


def test_reviewer_instructions_only_grant_preview_access(tmp_path: Path) -> None:
    run_init(tmp_path)
    text = (tmp_path / "docs/setup-your-repository.md").read_text(encoding="utf-8")
    section = text.split("### Let a reviewer open the preview", 1)[1].split("## 3.", 1)[0]
    blocks = re.findall(r"```yaml\n(.*?)```", section, flags=re.DOTALL)
    assert len(blocks) == 2
    before = Project(tmp_path).render_all("prod")
    for package, group, block in (
        ("flights/wikipedia-pageviews-ingest", "shares", blocks[0]),
        ("dives/wikipedia-pageviews", "dives", blocks[1]),
    ):
        path = tmp_path / package / "blueprint.yml"
        manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
        manifest["resources"][group]["pageviews"]["targets"].update(yaml.safe_load(block))
        path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    rendered = Project(tmp_path).validated_targets(branch="try-pageviews")
    assert before == rendered["prod"]
    producer, consumer = rendered["preview"]
    share, dive = producer.shares["pageviews"], consumer.dives["pageviews"]
    assert share["access"] == "RESTRICTED" and share["name"] == "wikipedia_pageviews_preview_try_pageviews"
    assert share["grants"] == {"users": ["alex"], "roles": [], "mode": "additive"}
    assert dive["grants"] == {"users": ["alex"], "roles": [], "organization": False, "mode": "additive"}


def test_breaking_change_pointers_name_existing_entries() -> None:
    doc = (REPO_ROOT / "docs/breaking-changes.md").read_text(encoding="utf-8")
    entries = set(re.findall(r"^### ([a-z0-9-]+)$", doc, flags=re.MULTILINE))
    referenced = {
        entry
        for path in (REPO_ROOT / "src/md_blueprints").glob("*.py")
        for entry in re.findall(r'breaking_change\("([^"]+)"\)', path.read_text(encoding="utf-8"))
    }
    assert referenced, "expected errors that point at docs/breaking-changes.md"
    assert referenced <= entries, sorted(referenced - entries)
    mapping = json.loads((REPO_ROOT / "src/md_blueprints/asset-map.json").read_text(encoding="utf-8"))
    assert mapping.get("template_repo/docs/breaking-changes.md") == "docs/breaking-changes.md"
