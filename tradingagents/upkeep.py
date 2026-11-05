"""Upkeep: clearing what can be rebuilt, and backing up what cannot.

- **housekeeping**: the HTML report pages (``results_dir/reports``; each run's markdown in
  ``final_reports_dir`` stays, for DocGraph) and the data cache older than so many days.
  It lists what it would delete unless told to delete it.
- **backup**: one dated ``.tar.gz`` of everything that cannot be rebuilt: the journal, the
  paper account, the rankings and every run's logs (``results_dir``, its report pages left
  out), the final reports, the research notes, the memory log, the warehouse and the
  collected market data. Never the
  TCBS sign-in, the cache, locks or temp files.
"""

from __future__ import annotations

import shutil
import sqlite3
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

_SKIP_SUFFIXES = (".lock", ".tmp")
_SKIP_NAMES = {"tcbs-auth.json", ".DS_Store"}


def _age_days(path: Path) -> float:
    return (time.time() - path.stat().st_mtime) / 86_400


def _size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def housekeeping(config: dict, reports_days: int = 60, cache_days: int = 30, apply: bool = False) -> list[tuple[Path, int]]:
    """``(path, bytes)`` of each report page folder and cache file older than its limit, deleted
    when ``apply``."""
    found: list[tuple[Path, int]] = []
    reports = Path(config["results_dir"]).expanduser() / "reports"
    if reports.is_dir():
        found += [(p, _size(p)) for p in sorted(reports.iterdir()) if p.is_dir() and _age_days(p) > reports_days]
    cache = Path(config.get("data_cache_dir") or "").expanduser() if config.get("data_cache_dir") else None
    if cache and cache.is_dir():
        found += [(p, p.stat().st_size) for p in sorted(cache.rglob("*")) if p.is_file() and _age_days(p) > cache_days]
    if apply:
        for path, _bytes in found:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
    return found


def _keep(path: Path) -> bool:
    return path.is_file() and path.name not in _SKIP_NAMES and not path.name.endswith(_SKIP_SUFFIXES)


def backup(config: dict, dest: str | Path) -> Path:
    """Write the backup to ``dest`` (a folder) and return its path."""
    dest = Path(dest).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"tradingagents-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.tar.gz"
    results = Path(config["results_dir"]).expanduser()
    sources = [("logs", results, lambda p: "reports" not in p.relative_to(results).parts[:1])]
    for name, key in (("final_reports", "final_reports_dir"), ("research", "research_dir")):
        if config.get(key):
            sources.append((name, Path(config[key]).expanduser(), lambda p: True))
    if config.get("memory_log_path"):
        memory = Path(config["memory_log_path"]).expanduser().parent
        sources.append(("memory", memory, lambda p: True))
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(target, "w:gz") as tar:
        for name, root, wanted in sources:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if _keep(path) and wanted(path) and path.suffix != ".db":
                    tar.add(path, arcname=f"{name}/{path.relative_to(root)}")
        from tradingagents import collect, warehouse

        for db in (warehouse.db_path(config), collect.db_path(config)):
            if db.exists():
                # A consistent copy, even while another process writes to it.
                copy = Path(tmp) / db.name
                with sqlite3.connect(db) as src, sqlite3.connect(copy) as out:
                    src.backup(out)
                tar.add(copy, arcname=f"data/{db.name}")
    return target
