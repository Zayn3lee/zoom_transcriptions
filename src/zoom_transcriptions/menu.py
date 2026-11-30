"""Interactive terminal menu for zoom-transcriptions."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .viewer import ensure_utf8_output, list_transcriptions, shorten_path

PACKAGE_DIR = Path(__file__).parent
CONFIG_PATH = PACKAGE_DIR / "config.json"
ENV_PATH = PACKAGE_DIR / ".env"
DEFAULT_BASE_URL = "https://xsite.singaporetech.edu.sg"

MAIN_MENU = [
    ("1", "Download recordings"),
    ("2", "List saved transcripts"),
    ("3", "Manage modules (config.json)"),
    ("4", "Edit credentials (.env)"),
    ("0", "Exit"),
]

DOWNLOAD_MODES = [
    ("1", "All recordings (skip existing)", []),
    ("2", "Latest recording only", ["--latest"]),
    ("3", "Specific module", None),
    ("4", "Re-download all (overwrite existing)", ["--no-skip-existing"]),
]

MODULE_FIELDS = {
    "1": ("url", "D2L URL"),
    "2": ("output_dir", "Output base folder"),
    "3": ("folder_name", "Subfolder name"),
}


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def _clear(console: Console) -> None:
    if console.is_terminal:
        console.clear()


def _make_console() -> Console:
    """Create a console; MinTTY reports its pty as a pipe to native Windows Python."""
    force_terminal = True if os.environ.get("MSYSTEM") else None
    return Console(force_terminal=force_terminal)


def _pause(console: Console) -> None:
    Prompt.ask("Press Enter to return", default="")


def _load_config() -> dict:
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return {}


def _save_config(config: dict) -> None:
    if CONFIG_PATH.exists():
        shutil.copy2(CONFIG_PATH, CONFIG_PATH.with_name(CONFIG_PATH.name + ".bak"))
    tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    tmp.write_text(json.dumps(config, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(CONFIG_PATH)


def _read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if not ENV_PATH.exists():
        return values
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _write_env(updates: dict[str, str]) -> None:
    lines = (
        ENV_PATH.read_text(encoding="utf-8").splitlines()
        if ENV_PATH.exists()
        else ["# D2L Brightspace credentials"]
    )
    remaining = dict(updates)
    result = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                result.append(f"{key}={remaining.pop(key)}")
                continue
        result.append(line)
    for key, value in remaining.items():
        result.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(result).rstrip("\n") + "\n", encoding="utf-8")


def _mask_email(email: str) -> str:
    if not email:
        return "not set"
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    keep = local[:2] if len(local) > 2 else local[:1]
    return f"{keep}***@{domain}"


def _validate_url(url: str) -> str | None:
    """Return a human-readable problem with the URL, or None if it looks valid."""
    if not url:
        return "A D2L LTI URL is required"
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return "URL must start with http:// or https://"
    org_units = parse_qs(parsed.query).get("ou", [])
    if not org_units or not org_units[0].isdigit():
        return "URL is missing a numeric 'ou=' course id (use the D2L LTI quickLink URL)"
    return None


def _parse_selection(raw: str, count: int) -> list[int] | None:
    """Parse '1,3-5' into 1-based indexes. Returns None when invalid."""
    picks: set[int] = set()
    for part in raw.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            start, _, end = part.partition("-")
            if not (start.isdigit() and end.isdigit()):
                return None
            low, high = int(start), int(end)
            if low > high:
                return None
            picks.update(range(low, high + 1))
        elif part.isdigit():
            picks.add(int(part))
        else:
            return None
    if not picks or min(picks) < 1 or max(picks) > count:
        return None
    return sorted(picks)


def _selected_codes(console: Console, modules: dict, raw: str) -> list[str] | None:
    indexes = _parse_selection(raw, len(modules))
    if indexes is None:
        console.print(Text("Invalid selection", style="red"))
        return None
    codes = list(modules)
    return [codes[index - 1] for index in indexes]


# --------------------------------------------------------------------------- #
# Downloading
# --------------------------------------------------------------------------- #


def _run_cli(console: Console, args: list[str]) -> int:
    """Run a download in a child process and stream its output into this console."""
    command = [sys.executable, "-u", "-m", "zoom_transcriptions", *args]
    console.print(
        Text(
            "⏳ Starting the downloader: importing Playwright, launching Chromium, "
            "then checking the D2L session…",
            style="dim",
        )
    )
    console.print()
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
    except OSError as exc:
        console.print(Text(f"❌ Could not start the downloader: {exc}", style="red"))
        return 1
    assert process.stdout is not None
    for line in process.stdout:
        console.print(Text(line.rstrip("\n")))
    return process.wait()


def _pick_module(console: Console) -> str | None:
    config = _load_config()
    modules = config.get("modules", {})
    if not modules:
        console.print(Text("❌ No modules configured.", style="red"))
        _pause(console)
        return None

    table = Table(show_header=False, box=None, pad_edge=False, padding=(0, 1))
    output_width = max(18, console.width - 3 - 10 - 6)
    table.add_column("#", width=3, no_wrap=True)
    table.add_column("Code", width=10, no_wrap=True)
    table.add_column("Output folder", width=output_width, no_wrap=True, overflow="ellipsis")
    for index, (code, module_config) in enumerate(modules.items(), start=1):
        base = module_config.get("output_dir") or config.get("output_dir", "")
        folder = module_config.get("folder_name") or code
        location = shorten_path(Path(base) / folder) if base else folder
        table.add_row(
            str(index),
            Text(code, style="bold cyan"),
            Text(location, style="dim"),
        )
    console.print(table)
    console.print()

    raw = (Prompt.ask("Module number (blank to cancel)", default="") or "").strip()
    if not raw:
        return None
    if raw.isdigit() and 1 <= int(raw) <= len(modules):
        return list(modules)[int(raw) - 1]
    console.print(Text("Invalid module number", style="red"))
    return None


def _download_screen(console: Console) -> None:
    while True:
        _clear(console)
        console.print(Rule(Text("Download recordings", style="bold cyan"), style="cyan"))
        for key, label, _ in DOWNLOAD_MODES:
            console.print(f"  [bold cyan]{key}[/]  {label}")
        console.print("  [bold cyan]0[/]  Back")
        console.print()

        choice = (Prompt.ask("Select option", default="0") or "0").strip()
        if choice == "0":
            return

        mode = next((mode for mode in DOWNLOAD_MODES if mode[0] == choice), None)
        if mode is None:
            console.print(Text("Invalid option", style="red"))
            _pause(console)
            continue

        args = list(mode[2] or [])
        label = mode[1]
        if mode[2] is None:
            code = _pick_module(console)
            if code is None:
                continue
            args = ["--module", code]
            label = f"Module {code}"

        if Confirm.ask("Show browser window (only needed to solve a CAPTCHA)", default=False):
            args.append("--headed")

        _clear(console)
        console.print(Rule(Text(f"Download · {label}", style="bold cyan"), style="cyan"))
        console.print()
        exit_code = _run_cli(console, args)
        console.print()
        if exit_code == 0:
            console.print(Text("✅ Finished", style="green"))
        else:
            console.print(Text(f"❌ Exited with code {exit_code}", style="red"))
        _pause(console)
        return


# --------------------------------------------------------------------------- #
# Module manager
# --------------------------------------------------------------------------- #


def _ou_label(url: str) -> str:
    """Compact identifier for a D2L LTI URL (the URL is only distinguishable by ou)."""
    org_units = parse_qs(urlparse(url).query).get("ou", [])
    if org_units and org_units[0].isdigit():
        return f"ou={org_units[0]}"
    return "—"


def _render_modules(console: Console, config: dict, modules: dict) -> None:
    if not modules:
        console.print(Text("  No modules configured yet.", style="dim"))
        return
    output_width = max(18, console.width - 3 - 10 - 12 - 8)
    table = Table(
        show_header=True, header_style="dim", box=None, pad_edge=False, padding=(0, 1)
    )
    table.add_column("#", width=3, no_wrap=True)
    table.add_column("Code", width=10, no_wrap=True)
    table.add_column("Output folder", width=output_width, no_wrap=True, overflow="ellipsis")
    table.add_column("D2L", width=12, no_wrap=True)
    for index, (code, module_config) in enumerate(modules.items(), start=1):
        base = module_config.get("output_dir") or config.get("output_dir", "")
        folder = module_config.get("folder_name") or code
        location = shorten_path(Path(base) / folder) if base else folder
        table.add_row(
            str(index),
            Text(code, style="bold cyan"),
            Text(location, style="dim"),
            Text(_ou_label(module_config.get("url", ""))),
        )
    console.print(table)


def _number_modules(console: Console, modules: dict) -> None:
    for index, code in enumerate(modules, start=1):
        console.print(
            Text.assemble(("  ", ""), (str(index), "bold cyan"), ("  ", ""), (code, ""))
        )


def _pick_index(console: Console, modules: dict) -> int | None:
    raw = (Prompt.ask("Module number (blank to cancel)", default="") or "").strip()
    if not raw:
        return None
    if raw.isdigit() and 1 <= int(raw) <= len(modules):
        return int(raw) - 1
    console.print(Text("Invalid module number", style="red"))
    return None


def _add_module(console: Console, config: dict, modules: dict) -> None:
    console.print()
    code = (Prompt.ask("Module code (e.g. INF2005)") or "").strip().upper()
    if not code:
        return
    if code in modules:
        console.print(Text(f"Module {code} already exists", style="red"))
        _pause(console)
        return

    url = (Prompt.ask("D2L Zoom LTI URL") or "").strip()
    problem = _validate_url(url)
    if problem:
        console.print(Text(f"⚠️  {problem}", style="yellow"))
        if not Confirm.ask("Save this URL anyway?", default=False):
            return

    base = (Prompt.ask("Output base folder (blank = top-level output_dir)", default="") or "").strip()
    folder = (Prompt.ask("Subfolder name", default="transcriptions") or "transcriptions").strip()

    entry: dict[str, str] = {"url": url}
    if base:
        entry["output_dir"] = base
    entry["folder_name"] = folder or "transcriptions"
    modules[code] = entry
    _save_config(config)
    console.print(Text(f"✅ Added {code}", style="green"))
    _pause(console)


def _edit_module(console: Console, config: dict, modules: dict) -> None:
    if not modules:
        console.print(Text("No modules to edit", style="yellow"))
        _pause(console)
        return
    console.print()
    _number_modules(console, modules)
    index = _pick_index(console, modules)
    if index is None:
        return

    code = list(modules)[index]
    entry = modules[code]
    console.print(Text(f"Editing {code} (press Enter to keep the current value)", style="dim"))

    new_code = (Prompt.ask("Code", default=code) or code).strip().upper()
    url = (Prompt.ask("D2L URL", default=entry.get("url", "")) or entry.get("url", "")).strip()
    base = (
        Prompt.ask("Output base folder", default=entry.get("output_dir", ""))
        or entry.get("output_dir", "")
    ).strip()
    folder = (
        Prompt.ask("Subfolder name", default=entry.get("folder_name") or code)
        or entry.get("folder_name")
        or code
    ).strip()

    updated: dict[str, str] = {"url": url}
    if base:
        updated["output_dir"] = base
    if folder:
        updated["folder_name"] = folder

    if new_code and new_code != code:
        if new_code in modules:
            console.print(Text(f"Module {new_code} already exists", style="red"))
            _pause(console)
            return
        modules[new_code] = updated
        del modules[code]
    else:
        modules[code] = updated

    _save_config(config)
    console.print(Text(f"✅ Saved {new_code or code}", style="green"))
    _pause(console)


def _delete_modules(console: Console, config: dict, modules: dict) -> None:
    if not modules:
        console.print(Text("No modules to delete", style="yellow"))
        _pause(console)
        return
    console.print()
    _number_modules(console, modules)
    raw = (Prompt.ask("Modules to delete (e.g. 1,3-4; blank to cancel)", default="") or "").strip()
    if not raw:
        return
    targets = _selected_codes(console, modules, raw)
    if targets is None:
        _pause(console)
        return

    pretty = ", ".join(targets)
    if not Confirm.ask(f"Delete {pretty}?", default=False):
        return
    for target in targets:
        del modules[target]
    _save_config(config)
    console.print(Text(f"🗑️  Deleted {pretty}", style="green"))
    _pause(console)


def _batch_update(console: Console, config: dict, modules: dict) -> None:
    if not modules:
        console.print(Text("No modules to update", style="yellow"))
        _pause(console)
        return
    console.print()
    _number_modules(console, modules)
    raw = (Prompt.ask("Modules to update (e.g. 1,3-4; blank to cancel)", default="") or "").strip()
    if not raw:
        return
    targets = _selected_codes(console, modules, raw)
    if targets is None:
        _pause(console)
        return

    console.print()
    for key, (_, label) in MODULE_FIELDS.items():
        console.print(f"  [bold cyan]{key}[/]  {label}")
    field_choice = (Prompt.ask("Field to update", default="") or "").strip()
    if field_choice not in MODULE_FIELDS:
        console.print(Text("Invalid field", style="red"))
        _pause(console)
        return
    field, label = MODULE_FIELDS[field_choice]
    value = (Prompt.ask(f"New {label}") or "").strip()
    if not value:
        return
    if field == "url":
        problem = _validate_url(value)
        if problem:
            console.print(Text(f"⚠️  {problem}", style="yellow"))
            if not Confirm.ask("Use this URL anyway?", default=False):
                return

    for target in targets:
        modules[target][field] = value
    _save_config(config)
    console.print(Text(f"✅ Updated {label} for {', '.join(targets)}", style="green"))
    _pause(console)


def _manage_modules(console: Console) -> None:
    while True:
        config = _load_config()
        modules = config.setdefault("modules", {})
        _clear(console)
        console.print(Rule(Text("Manage modules (config.json)", style="bold cyan"), style="cyan"))
        _render_modules(console, config, modules)
        console.print()
        console.print(
            "  [bold cyan]A[/]dd   [bold cyan]E[/]dit   [bold cyan]D[/]elete   "
            "[bold cyan]U[/]pdate multiple   [bold cyan]B[/]ack"
        )
        action = (Prompt.ask("Action", default="B") or "B").strip().upper()
        if action == "A":
            _add_module(console, config, modules)
        elif action == "E":
            _edit_module(console, config, modules)
        elif action == "D":
            _delete_modules(console, config, modules)
        elif action == "U":
            _batch_update(console, config, modules)
        elif action == "B":
            return
        else:
            console.print(Text("Unknown action", style="red"))
            _pause(console)


# --------------------------------------------------------------------------- #
# Credentials
# --------------------------------------------------------------------------- #


def _edit_credentials(console: Console) -> None:
    while True:
        values = _read_env()
        email = values.get("D2L_EMAIL", "")
        password = values.get("D2L_PASSWORD", "")
        base_url = values.get("D2L_BASE_URL", "") or DEFAULT_BASE_URL

        _clear(console)
        console.print(Rule(Text("Credentials (.env)", style="bold cyan"), style="cyan"))
        file_line = Text.assemble(("  File:      ", "dim"), (shorten_path(ENV_PATH), "dim"))
        file_line.truncate(console.width, overflow="ellipsis")
        console.print(file_line)
        console.print(
            Text.assemble(
                ("  Email:     ", "bold"),
                (_mask_email(email), "green" if email else "red"),
            )
        )
        console.print(
            Text.assemble(
                ("  Password:  ", "bold"),
                ("set (hidden)" if password else "not set", "green" if password else "red"),
            )
        )
        console.print(Text.assemble(("  Base URL:  ", "bold"), (base_url, "")))
        console.print()
        console.print(
            "  [bold cyan]E[/]  Email   [bold cyan]P[/]  Password   "
            "[bold cyan]U[/]  Base URL   [bold cyan]B[/]  Back"
        )
        action = (Prompt.ask("Action", default="B") or "B").strip().upper()

        if action == "E":
            new_email = (Prompt.ask("New email", default=email) or email).strip()
            if new_email:
                _write_env({"D2L_EMAIL": new_email})
                console.print(Text("✅ Email updated", style="green"))
            _pause(console)
        elif action == "P":
            new_password = Prompt.ask("New password", password=True)
            if new_password:
                _write_env({"D2L_PASSWORD": new_password})
                console.print(Text("✅ Password updated", style="green"))
            _pause(console)
        elif action == "U":
            new_url = (Prompt.ask("New base URL", default=base_url) or base_url).strip()
            if new_url:
                _write_env({"D2L_BASE_URL": new_url})
                console.print(Text("✅ Base URL updated", style="green"))
            _pause(console)
        elif action == "B":
            return


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def _print_main_menu(console: Console) -> None:
    console.print(Rule(Text("Zoom Transcriptions", style="bold cyan"), style="cyan"))
    console.print(Text("  Automate Zoom transcript downloads from D2L", style="dim"))
    console.print()
    for key, label in MAIN_MENU:
        console.print(f"  [bold cyan]{key}[/]  {label}")
    console.print()


def run_menu() -> int:
    """Interactive menu loop. Returns a process exit code."""
    ensure_utf8_output()
    console = _make_console()

    try:
        while True:
            _clear(console)
            _print_main_menu(console)
            choice = (Prompt.ask("Select option", default="1") or "1").strip()

            if choice == "0":
                _clear(console)
                console.print(Text("Bye 👋"))
                return 0
            if choice == "1":
                _download_screen(console)
            elif choice == "2":
                _clear(console)
                config = _load_config()
                list_transcriptions(config.get("modules", {}), config, console=console)
                _pause(console)
            elif choice == "3":
                _manage_modules(console)
            elif choice == "4":
                _edit_credentials(console)
            else:
                console.print(Text("Invalid option", style="red"))
                _pause(console)
    except (KeyboardInterrupt, EOFError):
        console.print()
        console.print(Text("Cancelled.", style="dim"))
        return 0
