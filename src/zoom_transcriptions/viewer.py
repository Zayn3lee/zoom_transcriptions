"""List saved transcripts grouped by estimated week (read-only, no network)."""

import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def ensure_utf8_output():
    """Windows consoles may default to cp1252, which cannot encode emoji."""
    encoding = getattr(sys.stdout, "encoding", None)
    if not encoding or encoding.lower().replace("-", "") == "utf8":
        return
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass


def extract_date(path: Path) -> tuple[date, bool]:
    """Extract the recording date from a transcript filename, falling back to mtime."""
    match = DATE_RE.search(path.name)
    if match:
        return date.fromisoformat(match.group(1)), True
    modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).astimezone()
    return modified.date(), False


def bucket_by_week(records: list[dict]) -> dict[int, list[dict]]:
    """Group records into weeks relative to the earliest date (earliest = week 1)."""
    if not records:
        return {}
    anchor = records[0]["date"]
    weeks: dict[int, list[dict]] = {}
    for record in records:
        week = (record["date"] - anchor).days // 7 + 1
        weeks.setdefault(week, []).append(record)
    for members in weeks.values():
        members.sort(key=lambda r: (r["date"], r["path"].name))
    return weeks


def collect_transcripts(directory: Path) -> list[dict]:
    """Gather dated transcript files from a module directory."""
    if not directory.is_dir():
        return []
    records = []
    for path in directory.glob("*.md"):
        if path.name == "announcements.md":
            continue
        recording_date, exact = extract_date(path)
        records.append({"path": path, "date": recording_date, "exact": exact})
    records.sort(key=lambda r: (r["date"], r["path"].name))
    return records


def format_week(week: int, members: list[dict]) -> list[str]:
    """Render one week; multiple recordings in a week are grouped under a heading."""
    dates = [m["date"] for m in members]
    first, last = min(dates), max(dates)
    uncertain = "" if all(m["exact"] for m in members) else "?"

    if len(members) == 1:
        flag = "⚠️ " if not members[0]["exact"] else ""
        return [f"   Wk {week:<3} {first.isoformat()}{uncertain}   {flag}{members[0]['path'].name}"]

    if first == last:
        span = f"{first.isoformat()}{uncertain}"
    else:
        span = f"{first.isoformat()} → {last.isoformat()}"
    lines = [f"   Wk {week:<3} {span}   ({len(members)} recordings)"]
    lines.extend(f"            · {m['path'].name}" for m in members)
    return lines


def format_module(module_code: str, module_config: dict, config: dict, output_dir_override: str | None) -> tuple[list[str], int, int]:
    """Render one module's transcript listing. Returns (lines, transcript count, gap count)."""
    directory = resolve_module_dir(config, module_code, module_config, output_dir_override)
    title = module_code if output_dir_override else (directory.parent.name or module_code)

    records = collect_transcripts(directory)
    if not records:
        return (
            [
                "",
                f"📚 {module_code} — {title}",
                "   (no transcripts yet)",
                f"   looked in: {directory}",
            ],
            0,
            0,
        )

    weeks = bucket_by_week(records)
    first, last = min(r["date"] for r in records), max(r["date"] for r in records)
    lines = [
        "",
        f"📚 {module_code} — {title}",
        f"   {len(records)} transcript(s) · {first.isoformat()} → {last.isoformat()}",
        f"   {directory}",
        "-" * 60,
    ]

    gaps = 0
    for week in range(min(weeks), max(weeks) + 1):
        if week in weeks:
            lines.extend(format_week(week, weeks[week]))
        else:
            gaps += 1
            lines.append(f"   Wk {week:<3} ⚠️ no recording found")

    return lines, len(records), gaps


def resolve_module_dir(config: dict, module_code: str, module_config: dict, output_dir_override: str | None) -> Path:
    """Resolve a module's transcript directory the same way the downloader does."""
    if output_dir_override:
        base = Path(output_dir_override)
    elif module_config.get("output_dir"):
        base = Path(module_config["output_dir"])
    else:
        base = Path(config.get("output_dir", "transcriptions"))
    return base / (module_config.get("folder_name") or module_code)


def list_transcriptions(modules: dict, config: dict, output_dir_override: str | None = None) -> int:
    """Print every configured module's saved transcripts grouped by estimated week."""
    ensure_utf8_output()

    if not modules:
        print("❌ No modules configured.")
        return 1

    print("=" * 60)
    print("🗂️  Saved Transcriptions")
    print("=" * 60)

    total_transcripts = 0
    total_gaps = 0
    for module_code, module_config in modules.items():
        lines, count, gaps = format_module(module_code, module_config, config, output_dir_override)
        print("\n".join(lines))
        total_transcripts += count
        total_gaps += gaps

    print()
    print("=" * 60)
    print(
        f"📊 Total: {total_transcripts} transcript(s) across {len(modules)} module(s)"
        + (f", {total_gaps} missing week(s)" if total_gaps else "")
    )
    print("=" * 60)
    return 0
