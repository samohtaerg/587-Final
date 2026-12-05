"""Build one handoff zip: the code at git HEAD plus each experiment's results.

Layout of the zip
  HANDOFF.md                     docs/HANDOFF.md: what the project is, results, how to reproduce
  MANIFEST.txt                   build info, git commit, frozen-config hashes, sha256 of every member
  code/                          `git archive HEAD` (tracked files only; uncommitted edits are not in it)
  results/<label>/               one folder per experiment: the artifacts folder without raw outputs
                                 and without the preflight checks, plus frozen_config.yaml and RAW_DATA.tsv
  logs/                          only with include_logs=True: the project's logs/ folder, files <= 20 MB

Raw generations (artifacts*/generations/, several GB) stay on the cluster. RAW_DATA.tsv lists every
raw file with its size, line count and sha256, so a copy can be checked against the handoff.
"""
from __future__ import annotations

import hashlib
import io
import subprocess
import tarfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

RAW_DIR = "generations"
SKIP_DIRS = ("preflight",)          # environment checks, not results
SKIP_SUFFIXES = (".tmp",)
MAX_LOG_BYTES = 20 * 1024 * 1024
FALLBACK_CODE = ("src", "tests", "scripts", "configs", "docs", "README.md", "STATUS.md", "pyproject.toml",
                 ".gitignore", ".gitattributes")


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(p: Path) -> tuple[str, int]:
    h, lines = hashlib.sha256(), 0
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
            lines += block.count(b"\n")
    return h.hexdigest(), lines


def _git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)
        return r.stdout.decode()
    except (OSError, subprocess.CalledProcessError):
        return None


def _code_members(root: Path) -> tuple[list[tuple[str, bytes]], dict]:
    """(path, bytes) of the code at git HEAD; without git, the project's code folders as they are."""
    commit = (_git(root, "rev-parse", "HEAD") or "").strip() or None
    info = {"git_commit": commit, "uncommitted_changes": None, "source": None}
    if commit:
        status = _git(root, "status", "--porcelain", "--untracked-files=no") or ""
        info["uncommitted_changes"] = bool(status.strip())
        r = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", "HEAD"], capture_output=True, check=True)
        members = []
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
            for m in tar.getmembers():
                if m.isfile():
                    members.append((m.name, tar.extractfile(m).read()))
        info["source"] = "git archive HEAD"
        return members, info
    members = []
    for name in FALLBACK_CODE:
        p = root / name
        files = [p] if p.is_file() else sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else []
        for q in files:
            if "__pycache__" in q.parts or q.suffix == ".pyc":
                continue
            members.append((q.relative_to(root).as_posix(), q.read_bytes()))
    info["source"] = "working tree (no git)"
    return members, info


def result_files(project_root: Path, label: str, cfg_path: Path) -> tuple[list[tuple[str, bytes]], dict]:
    """(path inside results/<label>/, bytes) for one experiment, and a summary. Raw outputs are left
    out and listed in RAW_DATA.tsv with size, line count and sha256; preflight checks and temporary
    or lock files are left out."""
    root = Path(project_root).resolve()
    cfg_path = Path(cfg_path)
    if not cfg_path.is_absolute():
        cfg_path = root / cfg_path
    raw_cfg = cfg_path.read_bytes()
    cfg = yaml.safe_load(raw_cfg)
    art = Path(cfg["paths"]["artifacts"])
    art = art if art.is_absolute() else root / art
    files: list[tuple[str, bytes]] = [("frozen_config.yaml", raw_cfg)]
    raw_lines, n_bytes = ["path\tbytes\tlines\tsha256"], 0
    for p in sorted(q for q in art.rglob("*") if q.is_file()):
        rel = p.relative_to(art)
        if rel.parts[0] == RAW_DIR:
            sha, lines = _sha256_file(p)
            raw_lines.append(f"{rel.as_posix()}\t{p.stat().st_size}\t{lines}\t{sha}")
            continue
        if (p.name.endswith(SKIP_SUFFIXES) or rel.parts[0] in SKIP_DIRS
                or any(part.startswith(".") for part in rel.parts)):
            continue
        data = p.read_bytes()
        files.append((rel.as_posix(), data))
        n_bytes += len(data)
    files.append(("RAW_DATA.tsv", ("\n".join(raw_lines) + "\n").encode()))
    summary = {
        "frozen_config": str(cfg_path.relative_to(root)) if cfg_path.is_relative_to(root) else str(cfg_path),
        "frozen_config_sha256": _sha256_bytes(raw_cfg), "artifacts": str(art),
        "result_files": len(files) - 2, "result_bytes": n_bytes, "raw_files_listed": len(raw_lines) - 1,
        "models": {r: (cfg.get("models", {}).get(r) or {}).get("model_id") for r in ("base", "rlvr")}}
    return files, summary


def export_results(project_root: Path, experiments: dict[str, Path], out_dir: Path) -> dict:
    """Write results/<label>/... to disk (e.g. into the repository, to commit and push from the cluster).
    Each experiment folder is replaced as a whole, so files removed upstream do not linger."""
    import shutil
    out_dir = Path(out_dir)
    summary = {}
    for label, cfg_path in experiments.items():
        files, info = result_files(project_root, label, cfg_path)
        target = out_dir / label
        if target.exists():
            shutil.rmtree(target)
        for rel, data in files:
            f = target / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        summary[label] = info
    return summary


def build_handoff(project_root: Path, experiments: dict[str, Path], out: Path,
                  handoff_doc: Path | None = None, include_logs: bool = False) -> dict:
    """experiments: label -> frozen config path. Returns a summary (also written to MANIFEST.txt)."""
    root = Path(project_root).resolve()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[str, str, int]] = []           # (zip path, sha256, bytes)
    summary = {"built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "experiments": {}}

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        def put(arc: str, data: bytes) -> None:
            z.writestr(arc, data)
            rows.append((arc, _sha256_bytes(data), len(data)))

        doc = Path(handoff_doc) if handoff_doc else root / "docs" / "HANDOFF.md"
        if doc.exists():
            put("HANDOFF.md", doc.read_bytes())

        code, code_info = _code_members(root)
        summary["code"] = {**code_info, "files": len(code)}
        for name, data in code:
            put(f"code/{name}", data)

        for label, cfg_path in experiments.items():
            files, info = result_files(root, label, cfg_path)
            for rel, data in files:
                put(f"results/{label}/{rel}", data)
            summary["experiments"][label] = info

        logs = root / "logs"
        n_logs = 0
        if include_logs and logs.is_dir():
            for p in sorted(q for q in logs.rglob("*") if q.is_file()):
                if p.name in (".gitkeep", "handoff.log") or p.stat().st_size > MAX_LOG_BYTES:
                    continue
                put(f"logs/{p.relative_to(logs).as_posix()}", p.read_bytes())
                n_logs += 1
        summary["logs"] = n_logs

        lines = [f"rlvr-audit handoff, built {summary['built']}",
                 f"code: {code_info['source']}, git commit {code_info['git_commit']}, "
                 f"uncommitted changes at build time: {code_info['uncommitted_changes']}"]
        for label, e in summary["experiments"].items():
            lines.append(f"{label}: {e['models']['base']} -> {e['models']['rlvr']}; frozen config "
                         f"{e['frozen_config']} sha256 {e['frozen_config_sha256']}; {e['result_files']} result files; "
                         f"{e['raw_files_listed']} raw files listed in RAW_DATA.tsv (kept on the cluster at {e['artifacts']})")
        lines += ["", "sha256\tbytes\tpath"] + [f"{sha}\t{size}\t{arc}" for arc, sha, size in rows]
        z.writestr("MANIFEST.txt", "\n".join(lines) + "\n")

    summary["zip"] = str(out)
    summary["zip_bytes"] = out.stat().st_size
    summary["members"] = len(rows) + 1
    return summary
