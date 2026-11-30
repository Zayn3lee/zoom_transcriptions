# Zoom Transcriptions

Automate downloading Zoom transcription recordings from D2L Brightspace.

## Setup

1. Install dependencies:

```bash
uv sync
uv run playwright install chromium
```

2. Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp src/zoom_transcriptions/.env.example src/zoom_transcriptions/.env
```

3. Copy `config.example.json` to `config.json` and configure your modules:

```bash
cp src/zoom_transcriptions/config.example.json src/zoom_transcriptions/config.json
```

## Configuration

### .env file

```
D2L_EMAIL=your_email@singaporetech.edu.sg
D2L_PASSWORD=your_password
```

### config.json file

```json
{
  "output_dir": "transcriptions",
  "modules": {
    "INF2004": {
      "url": "https://xsite.singaporetech.edu.sg/d2l/common/dialogs/quickLink/quickLink.d2l?ou=YOUR_OU&type=lti&rcode=YOUR_RCODE&srcou=YOUR_SRCOU&launchFramed=1&framedName=Zoom+Meeting",
      "output_dir": "C:\\path\\to\\module\\folder",
      "folder_name": "transcriptions"
    }
  }
}
```

- `output_dir` (top-level): fallback directory used when a module has no `output_dir`.
- `output_dir` (per-module): absolute path to the module's folder; transcripts go into `<output_dir>/<folder_name>`.
- `folder_name`: subfolder name inside the module folder (defaults to the module code if omitted).

To find the URL for your module:

1. Go to your D2L course page
2. Navigate to Communications > Zoom Meeting
3. Copy the URL from your browser's address bar

## Usage

```bash
uv run zoom-transcriptions                      # all modules
uv run zoom-transcriptions --module INF2004     # specific module
uv run zoom-transcriptions --latest             # latest transcript only
uv run zoom-transcriptions --no-skip-existing   # re-download all
uv run zoom-transcriptions --list               # list saved transcripts (no login)
uv run zoom-transcriptions --headed             # show Chromium (e.g. to solve a CAPTCHA)
```

### Interactive menu

```bash
./run.sh                              # or: uv run zoom-transcriptions --menu
```

`run.sh` is a bootstrap launcher: it checks that `uv` is installed, performs the one-time
dependency + Chromium setup when `.venv` is missing, then starts the menu.

The screen clears when you pick an option, so the menu never competes with the output:

1. **Download recordings** — all / latest / one module / re-download everything, with an
   optional headed browser window for solving a CAPTCHA.
2. **List saved transcripts** — the same view as `--list`.
3. **Manage modules** — add, edit, delete one or many (`1,3-4`), or batch-update a field
   across several entries in `config.json`. A `config.json.bak` backup is written before
   every save.
4. **Edit credentials** — update `D2L_EMAIL`, `D2L_PASSWORD`, or `D2L_BASE_URL` in `.env`
   (the password is masked while typing, and comments in the file are preserved).

## Viewing saved transcripts

`--list` (or `-l`) reads only the directories already declared in `config.json` — no D2L
login, no network access. It extracts the `YYYY-MM-DD` date from each filename with a
regex and buckets files into weeks relative to that module's earliest transcript (the
first file is week 1, seven days later is week 2, and so on).

```bash
uv run zoom-transcriptions --list
uv run zoom-transcriptions --list --module INF2004
```

```
────────────────── 🗂️  Saved Transcriptions ──────────────────

───────── 📚 INF2004 — INF2004 Embedded Systems Programming ─────────
   7 transcript(s) · 2026-08-31 → 2026-09-28
   ~\Desktop\SIT\Y2T1\INF2004 Embedded Systems Programming\transcriptions
 Wk    Date        Recording
 Wk 1  2026-08-31  Group_Project_Briefing_2026-08-31.md
 Wk 1  2026-08-31  [INF2004]_LECTURE_2026-08-31.md
 Wk 2  2026-09-07  [INF2004]_LECTURE_2026-09-07.md
 Wk 3  —           no recording found

───────── Total: 3 transcript(s) across 1 module(s), 1 missing week(s) ─────────
```

- Each module gets its own ruled heading and table, so it is obvious which recordings
  belong to which module.
- Transcript filenames are printed exactly as saved — never shortened or stripped. Long
  names wrap under the Recording column instead of being cut off.
- Long folder paths are abbreviated with `~` and cropped with an ellipsis instead of
  wrapping across lines.
- Weeks with no recording are listed so missed downloads stand out.
- Files without a date in their name fall back to their file timestamp and are marked `?`.

## How it works

1. Logs into D2L via ADFS SAML authentication
2. Navigates to the Zoom LTI page for each module
3. Clicks the "Cloud Recordings" tab
4. Loads course announcements from Brightspace
5. For each recording:
   - Clicks the recording link to open details
   - Clicks the video play button
   - Intercepts the Zoom API responses to get the play URL and password
   - Downloads the transcript inside the persistent Chromium session
6. Saves announcements and transcripts as Markdown files in the configured output directory

## Output

Each module writes to its own configured folder (per-module `output_dir` + `folder_name`):

```
C:\path\to\module\folder\
  transcriptions/
    announcements.md
    INF2004_LECTURE_2026-09-14.md
    INF2004_LECTURE_2026-09-07.md
    Group_Project_Briefing_2026-08-31.md
```

If a module has no `output_dir`, the top-level `output_dir` is used (relative paths resolve
against the current working directory — prefer absolute per-module paths).
