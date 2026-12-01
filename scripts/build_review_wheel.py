"""Build the React review client and the standalone Scarlight review wheel."""

import argparse
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    web = ROOT / "web"
    npm = shutil.which("npm")
    uv = shutil.which("uv")
    if not npm or not uv:
        parser.exit(1, "The release build needs npm and uv on PATH.\n")
    if not (web / "node_modules").is_dir():
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=web, check=True)
    subprocess.run([npm, "run", "build:review"], cwd=web, check=True)
    package = ROOT / "scarlight_review"
    if not (package / "web_dist" / "index.html").is_file():
        parser.exit(1, "Dashboard build did not produce the release entry point.\n")
    with tempfile.TemporaryDirectory(prefix="scarlight-review-build-") as directory:
        stage = Path(directory)
        with (ROOT / "pyproject.toml").open("rb") as metadata:
            release_version = tomllib.load(metadata)["project"]["version"]
        (stage / "VERSION").write_text(release_version + "\n", encoding="ascii")
        shutil.copyfile(ROOT / "packaging/review/pyproject.toml", stage / "pyproject.toml")
        for filename in ("LICENSE", "NOTICE"):
            shutil.copyfile(ROOT / filename, stage / filename)
        shutil.copytree(package, stage / "scarlight_review",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        subprocess.run([uv, "build", "--wheel", "--out-dir", str(args.out_dir.resolve()), str(stage)],
                       cwd=stage, check=True)


if __name__ == "__main__":
    main()
