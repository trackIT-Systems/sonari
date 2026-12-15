r"""Generate the bat part of ``catalogs/species.json`` from the bat taxonomy.

The taxonomy is published in tsmodels (``taxonomy/bats/<version>.yaml``).
Sonari keeps a byte-exact copy in ``catalogs/taxonomy/bats/`` and merges in
``catalogs/bats_sonari.json``: old names that stored tags still use. Birds,
amphibians and Orthoptera stay as they are.

    python -m sonari.cli.generate_bat_catalog            # regenerate from the copy
    python -m sonari.cli.generate_bat_catalog --check    # fail if species.json is out of date
    python -m sonari.cli.generate_bat_catalog --fetch 2027.2   # copy a new version from tsmodels first

``--fetch`` uses the GitHub CLI (``gh``) to read the file from
trackIT-Systems/tsmodels.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

CATALOG_DIR = Path(__file__).parent.parent / "catalogs"
CATALOG_PATH = CATALOG_DIR / "species.json"
OVERLAY_PATH = CATALOG_DIR / "bats_sonari.json"
TAXONOMY_DIR = CATALOG_DIR / "taxonomy" / "bats"
TSMODELS_REPO = "trackIT-Systems/tsmodels"
BAT_GROUP = "Bat"


def git_blob_sha(data: bytes) -> str:
    """The git blob id of ``data``: the same id tsmodels' git history shows for the file."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def taxonomy_path(version: str) -> Path:
    return TAXONOMY_DIR / f"{version}.yaml"


def latest_version() -> str:
    """The newest taxonomy version copied into ``catalogs/taxonomy/bats``."""
    versions = sorted(
        (p.stem for p in TAXONOMY_DIR.glob("*.yaml")),
        key=lambda v: tuple(int(part) for part in v.split(".")),
    )
    if not versions:
        raise SystemExit(f"No taxonomy in {TAXONOMY_DIR}")
    return versions[-1]


def _unique(names: list[str], exclude: set[str]) -> list[str]:
    seen = set(exclude)
    out = []
    for name in names:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out


def build_bat_entries(taxonomy: dict[str, Any], overlay: dict[str, Any]) -> list[dict[str, Any]]:
    """Catalog entries for every taxon of ``taxonomy``, plus the overlay's legacy names."""
    taxa: dict[str, dict[str, Any]] = taxonomy["taxa"]
    extra_aliases: dict[str, list[str]] = overlay.get("aliases", {})
    unknown = sorted(set(extra_aliases) - set(taxa))
    if unknown:
        raise ValueError(f"bats_sonari.json names codes the taxonomy doesn't have: {', '.join(unknown)}")

    entries = []
    for code, taxon in taxa.items():
        names = taxon.get("names") or {}
        entry: dict[str, Any] = {
            "code": code,
            "scientific": taxon["scientific"],
            "de": names.get("de", ""),
            "en": names.get("en", ""),
            "group": BAT_GROUP,
            "aliases": _unique(
                [*taxon.get("aliases", []), *extra_aliases.get(code, [])],
                exclude={code, taxon["scientific"]},
            ),
        }
        if taxon.get("members"):
            entry["members"] = list(taxon["members"])
        entries.append(entry)
    for legacy in overlay.get("legacy", []):
        entries.append(
            {
                "scientific": legacy["scientific"],
                "de": legacy.get("de", ""),
                "en": legacy.get("en", ""),
                "group": BAT_GROUP,
                "aliases": list(legacy.get("aliases", [])),
                "legacy": True,
            }
        )
    return sorted(entries, key=lambda e: e["scientific"].casefold())


def generate(catalog: dict[str, Any], version: str) -> dict[str, Any]:
    """``catalog`` with its bat entries rebuilt from taxonomy ``version``."""
    data = taxonomy_path(version).read_bytes()
    taxonomy = yaml.safe_load(data)
    overlay = json.loads(OVERLAY_PATH.read_text(encoding="utf-8"))
    bats = build_bat_entries(taxonomy, overlay)

    species = catalog["species"]
    first_bat = next((i for i, e in enumerate(species) if e["group"] == BAT_GROUP), len(species))
    others = [e for e in species if e["group"] != BAT_GROUP]
    insert_at = sum(1 for e in species[:first_bat] if e["group"] != BAT_GROUP)

    out = {k: v for k, v in catalog.items() if k != "species"}
    out["taxonomies"] = {
        **catalog.get("taxonomies", {}),
        "bats": {
            "version": version,
            "source": f"{TSMODELS_REPO} taxonomy/bats/{version}.yaml",
            "git_blob": git_blob_sha(data),
            "call_types": list(taxonomy.get("call_types", [])),
        },
    }
    out["species"] = others[:insert_at] + bats + others[insert_at:]
    return out


def dump(catalog: dict[str, Any]) -> str:
    return json.dumps(catalog, indent=1, ensure_ascii=False) + "\n"


def fetch(version: str, ref: str) -> None:
    """Copy ``taxonomy/bats/<version>.yaml`` from tsmodels at ``ref`` into ``catalogs/taxonomy/bats``."""
    path = f"repos/{TSMODELS_REPO}/contents/taxonomy/bats/{version}.yaml?ref={ref}"
    response = json.loads(subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout)
    data = base64.b64decode(response["content"])
    if git_blob_sha(data) != response["sha"]:
        raise SystemExit("Downloaded taxonomy doesn't match its git blob id")
    TAXONOMY_DIR.mkdir(parents=True, exist_ok=True)
    taxonomy_path(version).write_bytes(data)
    print(f"Copied {TSMODELS_REPO}@{ref} taxonomy/bats/{version}.yaml ({response['sha']})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", help="taxonomy version (default: the newest copy)")
    parser.add_argument("--check", action="store_true", help="fail if species.json differs from the generated one")
    parser.add_argument("--fetch", metavar="VERSION", help="copy this taxonomy version from tsmodels first")
    parser.add_argument("--ref", default="main", help="tsmodels git ref for --fetch (default: main)")
    args = parser.parse_args(argv)

    if args.fetch:
        fetch(args.fetch, args.ref)
    version = args.version or args.fetch or latest_version()

    current = CATALOG_PATH.read_text(encoding="utf-8")
    generated = dump(generate(json.loads(current), version))
    if args.check:
        if generated != current:
            print(f"{CATALOG_PATH} is out of date; run python -m sonari.cli.generate_bat_catalog", file=sys.stderr)
            return 1
        return 0
    CATALOG_PATH.write_text(generated, encoding="utf-8")
    print(f"Wrote bat taxonomy {version} into {CATALOG_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
