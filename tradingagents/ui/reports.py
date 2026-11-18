"""List and read generated reports from final_reports_dir."""
from __future__ import annotations

import re
from pathlib import Path

_DATE_RE = re.compile(r"_(\d{4}-\d{2}-\d{2})_")


def report_type(name: str) -> str:
    if name.startswith("DAILY-") and "-morning_" in name:
        return "morning"
    if name.startswith("DAILY-") and "-evening_" in name:
        return "evening"
    stem = name.removesuffix(".md")
    if re.match(r"^[A-Z0-9]+_\d{4}-", stem) and "." not in stem.split("_")[0]:
        return "ranking"
    if re.match(r"^[A-Z0-9]+\.[A-Z]+_\d{4}-", name):
        return "research"
    return "other"


def _parse_report(name: str, is_dir: bool) -> dict:
    rtype = report_type(name)
    m = _DATE_RE.search(name)
    date = m.group(1) if m else ""
    ticker = None
    basket = None
    if rtype in ("morning", "evening"):
        parts = name.split("-")
        if len(parts) >= 3:
            basket = parts[1]
    elif rtype == "ranking":
        basket = name.split("_")[0]
    elif rtype == "research":
        ticker = name.split("_")[0]
    return {"name": name, "filename": name, "type": rtype, "date": date,
            "ticker": ticker, "basket": basket, "is_dir": is_dir}


def list_reports(config: dict) -> list[dict]:
    folder = config.get("final_reports_dir")
    if not folder:
        return []
    p = Path(folder).expanduser()
    if not p.is_dir():
        return []
    items = []
    for f in p.iterdir():
        if f.is_dir() and (f / "_index.md").exists():
            items.append(_parse_report(f.name, True))
        elif f.is_file() and f.suffix == ".md":
            items.append(_parse_report(f.name, False))
    items.sort(key=lambda r: (r["date"], r["name"]), reverse=True)
    return items


def _check_name(name: str) -> None:
    if ".." in name or "/" in name:
        raise ValueError(f"invalid name: {name}")


def report_tree(config: dict, name: str) -> list[dict]:
    _check_name(name)
    folder = config.get("final_reports_dir")
    if not folder:
        raise FileNotFoundError(name)
    root = Path(folder).expanduser() / name
    if not root.is_dir():
        raise FileNotFoundError(name)

    def walk(d: Path, prefix: str) -> list[dict]:
        nodes = []
        for child in sorted(d.iterdir()):
            rel = f"{prefix}/{child.name}" if prefix else child.name
            if child.is_dir():
                nodes.append({"type": "dir", "name": child.name, "path": rel,
                               "children": walk(child, rel)})
            elif child.is_file():
                nodes.append({"type": "file", "name": child.name, "path": rel})
        return nodes

    return walk(root, "")


def read_report_file(config: dict, name: str, path: str) -> str:
    _check_name(name)
    if ".." in path:
        raise ValueError(f"invalid path: {path}")
    folder = config.get("final_reports_dir")
    if not folder:
        raise FileNotFoundError(name)
    target = Path(folder).expanduser() / name / path
    return target.read_text(encoding="utf-8")


_LINK_RE = re.compile(r"^- \[([^\]]+)\]\(([^)]+)\)\s*$")


def read_report_full(config: dict, name: str) -> str:
    """Expand ``_index.md``: replace each ``- [label](path)`` link with the
    file's content while keeping inline sections untouched."""
    _check_name(name)
    folder = config.get("final_reports_dir")
    if not folder:
        raise FileNotFoundError(name)
    root = Path(folder).expanduser() / name
    if not root.is_dir():
        raise FileNotFoundError(name)
    index = root / "_index.md"
    if not index.exists():
        raise FileNotFoundError(name)
    lines: list[str] = []
    for line in index.read_text(encoding="utf-8").splitlines():
        m = _LINK_RE.match(line)
        if m:
            target = root / m.group(2)
            if target.is_file():
                lines.append(target.read_text(encoding="utf-8").rstrip())
            else:
                lines.append(line)
        else:
            lines.append(line)
    return "\n".join(lines)


def read_report(config: dict, filename: str) -> str:
    if ".." in filename:
        raise ValueError(f"invalid filename: {filename}")
    folder = config.get("final_reports_dir")
    if not folder:
        raise FileNotFoundError(filename)
    p = Path(folder).expanduser() / filename
    if p.is_dir():
        return (p / "_index.md").read_text(encoding="utf-8")
    if "/" in filename:
        raise ValueError(f"invalid filename: {filename}")
    return p.read_text(encoding="utf-8")
