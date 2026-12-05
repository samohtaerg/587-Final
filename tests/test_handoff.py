"""The handoff zip: code at git HEAD, results without raw outputs, raw files listed with sha256."""
import hashlib
import subprocess
import zipfile

import pytest
import yaml

from rlvr_audit.cli import main
from rlvr_audit.handoff import build_handoff


def _project(tmp_path, with_git):
    root = tmp_path / "proj"
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "a.py").write_text("x = 1\n")
    (root / "docs").mkdir()
    (root / "docs" / "HANDOFF.md").write_text("# Handoff\n")
    (root / "configs").mkdir()
    for label in ("one", "two"):
        art = root / f"artifacts_{label}"
        (art / "figures").mkdir(parents=True)
        (art / "generations" / "audit").mkdir(parents=True)
        (art / "report.md").write_text(f"report {label}\n")
        (art / "figures" / "f.png").write_bytes(b"\x89PNG fake")
        (art / "generations" / "audit" / "base.jsonl").write_text('{"a": 1}\n{"a": 2}\n')
        (art / "physical_costs.json.tmp").write_text("partial")
        (art / ".manifest.lock").mkdir()
        (art / "preflight").mkdir()
        (art / "preflight" / "preflight.md").write_text("checks\n")
        (root / "configs" / f"frozen_{label}.yaml").write_text(yaml.safe_dump(
            {"paths": {"artifacts": f"artifacts_{label}"}, "models": {"base": {"model_id": "b"}, "rlvr": {"model_id": "r"}}}))
    (root / "logs").mkdir()
    (root / "logs" / "rlvr_collect_1.out").write_text("link 1\n")
    (root / "logs" / "handoff.log").write_text("in progress\n")
    if with_git:
        (root / ".gitignore").write_text("artifacts_*/\nlogs/\n")
        for cmd in (["init", "-q"], ["add", "-A"],
                    ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"]):
            subprocess.run(["git", "-C", str(root), *cmd], check=True)
        (root / "src" / "pkg" / "a.py").write_text("x = 2  # uncommitted\n")
    return root


@pytest.mark.parametrize("with_git", [True, False])
def test_handoff_zip(tmp_path, with_git):
    root = _project(tmp_path, with_git)
    out = tmp_path / "h.zip"
    s = build_handoff(root, {"exp_one": root / "configs" / "frozen_one.yaml",
                             "exp_two": "configs/frozen_two.yaml"}, out)
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert {"HANDOFF.md", "MANIFEST.txt", "code/src/pkg/a.py", "results/exp_one/report.md",
                "results/exp_one/figures/f.png", "results/exp_one/frozen_config.yaml",
                "results/exp_two/RAW_DATA.tsv"} <= names
        assert not any("generations/" in n for n in names)               # raw outputs stay on the cluster
        assert not any("preflight" in n for n in names) and not any(n.startswith("logs/") for n in names)
        assert not any(n.endswith(".tmp") or "/." in n for n in names if n.startswith("results/"))
        assert "logs/handoff.log" not in names
        raw = z.read("results/exp_one/RAW_DATA.tsv").decode().splitlines()
        sha = hashlib.sha256(b'{"a": 1}\n{"a": 2}\n').hexdigest()
        assert raw[1] == f"generations/audit/base.jsonl\t18\t2\t{sha}"
        code = z.read("code/src/pkg/a.py").decode()
        manifest = z.read("MANIFEST.txt").decode()
    if with_git:
        assert code == "x = 1\n" and s["code"]["uncommitted_changes"] is True   # HEAD, not the edit
        assert "git archive HEAD" in manifest
    else:
        assert code == "x = 1\n" and s["code"]["source"] == "working tree (no git)"
    assert hashlib.sha256(b"report one\n").hexdigest() in manifest
    assert s["experiments"]["exp_two"]["raw_files_listed"] == 1


def test_handoff_cli(tmp_path):
    root = _project(tmp_path, with_git=False)
    out = tmp_path / "cli.zip"
    assert main(["handoff", "--out", str(out), "--project-root", str(root),
                 "--experiment", "exp_one=configs/frozen_one.yaml", "--with-logs"]) == 0
    with zipfile.ZipFile(out) as z:
        assert "logs/rlvr_collect_1.out" in z.namelist() and "logs/handoff.log" not in z.namelist()
    assert main(["handoff", "--out", str(out), "--project-root", str(root), "--experiment", "nolabel"]) == 2


def test_export_results_writes_the_same_files_as_the_zip(tmp_path):
    from rlvr_audit.handoff import export_results
    root = _project(tmp_path, with_git=False)
    out = root / "results"
    (out / "exp_one" / "stale.md").parent.mkdir(parents=True)
    (out / "exp_one" / "stale.md").write_text("old")               # replaced as a whole
    s = export_results(root, {"exp_one": "configs/frozen_one.yaml"}, out)
    got = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert got == ["exp_one/RAW_DATA.tsv", "exp_one/figures/f.png", "exp_one/frozen_config.yaml",
                   "exp_one/report.md"]
    assert s["exp_one"]["raw_files_listed"] == 1
    zip_out = tmp_path / "z.zip"
    build_handoff(root, {"exp_one": "configs/frozen_one.yaml"}, zip_out)
    with zipfile.ZipFile(zip_out) as z:
        zipped = sorted(n[len("results/"):] for n in z.namelist() if n.startswith("results/"))
    assert zipped == got
