"""Rescore paired, recorded reviews offline, or reproduce them with a named provider."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
from datetime import datetime, timezone
from importlib.resources import files
from pathlib import Path

from . import provider, report

VERSIONS = ("v1", "v2")


def _resource(name):
    return files("scarlight_review").joinpath("data", name)


def _read(name):
    return json.loads(_resource(name).read_text(encoding="utf-8"))


def _digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def record(profile, output: Path, model_digest: str | None = None):
    """Make seven model calls on synthetic data. Preserve raw decoded drafts."""
    if Path(output).exists():
        raise FileExistsError(f"Recording path already exists: {output}")
    cases = _read("cases.json")
    skills = {v: provider.skill_text(v) for v in VERSIONS}
    record = {
        "provider": profile.name, "model": profile.model, "model_digest": model_digest,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "settings": {**provider.SETTINGS, "response_format": {"type": "json_object"}},
        "prompts_sha256": _digest({"skills": skills, "format": provider.FORMAT}),
        "cases_sha256": _digest(cases),
        "demo": provider.generate(profile, cases["demo"]["sources"], "v2"),
        "cases": {},
    }
    for case in cases["cases"]:
        record["cases"][case["id"]] = {
            v: provider.generate(profile, case["sources"], v) for v in VERSIONS
        }
    with Path(output).open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def demo_excerpts() -> dict[str, str]:
    return _read("cases.json")["demo"]["sources"]


def demo_report() -> dict:
    run = _read("recordings.json")
    return report.build_report("sample-access-logging", demo_excerpts(), run["demo"],
                               provider=run["provider"], model=run["model"], skill_version="v2")


def _counts(case, output, labels, run, version):
    if labels["output_sha256"] != _digest(output):
        raise ValueError(f"Recorded output for {case['id']}/{version} needs fresh adjudication.")
    reviewed = report.build_report(case["id"], case["sources"], output, provider=run["provider"],
                                   model=run["model"], skill_version=version)
    classes = labels["classification"]
    if len(classes) != len(reviewed["findings"]):
        raise ValueError("Every recorded finding requires an adjudication.")
    hits = {label for label in classes if label is not None}
    if not hits <= set(case["expected"]):
        raise ValueError("A finding label is absent from the expected findings.")
    references = [ref for key in ("findings", "counterevidence")
                  for item in reviewed[key] for ref in item["citations"]]
    return {
        "correct": len(hits), "expected": len(case["expected"]),
        "unsupported": classes.count(None),
        "citations_matched": sum(ref["status"] == "citation matched" for ref in references),
        "citations_total": len(references),
    }


def score_recordings() -> dict:
    cases = _read("cases.json")
    run = _read("recordings.json")
    labels = _read("adjudication.json")
    skills = {v: provider.skill_text(v) for v in VERSIONS}
    if run["cases_sha256"] != _digest(cases) or run["prompts_sha256"] != _digest(
        {"skills": skills, "format": provider.FORMAT}
    ):
        raise ValueError("The case inputs or skill prompts have changed since this recording.")
    totals = {v: dict.fromkeys(("correct", "expected", "unsupported", "citations_matched", "citations_total"), 0)
              for v in VERSIONS}
    results = []
    for case in cases["cases"]:
        versions = {}
        for v in VERSIONS:
            output = run["cases"][case["id"]][v]
            labels_v = labels[case["id"]][v]
            counts = _counts(case, output, labels_v, run, v)
            for key, count in counts.items():
                totals[v][key] += count
            versions[v] = {"output": output, **counts, "adjudication": labels_v}
        results.append({**case, "versions": versions})
    diff = difflib.unified_diff(skills["v1"].splitlines(), skills["v2"].splitlines(),
                                fromfile="v1.md", tofile="v2.md", lineterm="")
    return {"model": run["model"], "provider": run["provider"], "model_digest": run["model_digest"],
            "settings": run["settings"], "skill_diff": "\n".join(diff),
            "cases": results, "totals": totals}


def render_scores(scores: dict) -> str:
    lines = [f"Recorded review comparison on {scores['model']}", "",
             "Case / skill | Findings recovered | Unsupported | Citations matched",
             "--- | --- | --- | ---"]
    rows = [(case["id"], case["versions"]) for case in scores["cases"]]
    rows.append(("Total", scores["totals"]))
    for label, versions in rows:
        for version in VERSIONS:
            row = versions[version]
            lines.append(f"{label} / {version} | {row['correct']}/{row['expected']} | "
                         f"{row['unsupported']} | {row['citations_matched']}/{row['citations_total']}")
    lines.extend(["", "Recovery and unsupported counts use the published finding labels. "
                  "Citation matches are checked against the exact recorded text.",
                  "", "Skill diff", scores["skill_diff"]])
    for case in scores["cases"]:
        lines += ["", f"Recorded drafts for {case['id']}"]
        for version in VERSIONS:
            result = case["versions"][version]
            lines += [version, json.dumps(result["output"], ensure_ascii=False, indent=2)]
    return "\n".join(lines)


if __name__ == "__main__":
    from .paths import review_home

    parser = argparse.ArgumentParser(description="Record fresh reviews of the bundled synthetic cases.")
    parser.add_argument("--provider", required=True, help="Named chat-completions provider from config.yaml")
    parser.add_argument("--output", required=True, type=Path, help="New recording file")
    parser.add_argument("--model-digest", help="Provider-reported model digest for provenance")
    args = parser.parse_args()
    record(provider.get_profile(review_home(), args.provider), args.output, args.model_digest)
