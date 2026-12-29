# acu-report-skill

An Agent Skill for profiling HGGC kernels with Asight Compute on ZW-M890. Covers the full workflow: build a standalone harness, run `acu`, parse reports with the Python API, walk through six analysis dimensions, match patterns to a diagnosis playbook, and write an evidence-backed optimization report.

The skill follows the standard `SKILL.md` Agent Skill format and works with any agent that supports it — including Qoder IDE, Qwen Code CLI, and OpenCode CLI. It is self-contained: reference docs, reusable helper scripts (harness template, safetensors loader, report-analysis Python), an installer that downloads `acu_report` from the official release site, and a companion ZW-M890 programming reference all ship in this repo.

---

## Quick start (one sentence)

No manual installation or environment setup is required. Enter the following prompt in your agent (Qoder, Qwen Code, OpenCode, etc.) to begin the analysis:

```text
Use https://github.com/flytiger-eco/acu-report-skill/ to analyze <report_name>.acurep, identify performance bottlenecks, and propose optimizations.
```

The agent follows the `SKILL.md` in that repo to run the analysis. This references the skill for the current session only; it does not install the skill into the agent. For long-term use (visible in the skill list, automatic invocation), ask the agent to install it directly:

```text
Install the skill at https://github.com/flytiger-eco/acu-report-skill/
```

If that fails, follow the Installation section below manually.

---

## What's in this repo

```text
.
├── SKILL.md                          ← skill entry point (with YAML frontmatter)
├── quick-start.md                    ← condensed quick-start guide (Chinese)
├── helpers/                          ← reusable code
│   ├── install_acu_report.py         ← installer for acu_report (downloads the wheel for this OS)
│   ├── harness_template.cu           ← standalone profiling harness template
│   ├── safetensors_loader.h          ← header-only safetensors reader (no deps)
│   ├── list_flashinfer_workloads.py  ← browse flashinfer-trace datasets
│   ├── analyze_reports.py            ← extract + compare key metrics from .acurep files
│   ├── extract_stall_hotspots.py     ← per-line stall aggregation (full reports with -lineinfo)
│   ├── plot_timeline.py              ← ASCII PM-sampling timeline plots (reveals tail effects)
│   ├── acu_utils.py                  ← shared Python helpers, PPU-compatible key metric list
│   └── README.md
├── reference/                        ← detailed reference docs
│   ├── 00-directory-layout.md        ← profile/ directory conventions (read first)
│   ├── 01-workflow.md                ← end-to-end profiling checklist
│   ├── 02-harness-guide.md           ← how to build a standalone profiling harness
│   ├── 03-collection.md              ← acu command recipes
│   ├── 04-python-api.md              ← acu_report Python API patterns
│   ├── 05-analysis-dimensions.md     ← six analysis dimensions
│   ├── 06-diagnosis-playbook.md      ← pattern → cause → fix
│   ├── 07-report-template.md         ← final report structure
│   ├── 08-ppu-metric-names.md        ← PPU metric name reference
│   └── 09-common-issues.md           ← PM sampling, JIT toolchains, etc.
└── ppu-programming.md                ← companion reference: PPU programming principles
```

---

## Installation

Install the **complete skill package** — `SKILL.md` plus `helpers/`, `reference/`, and the top-level docs. The workflow references helper scripts by paths relative to the skill directory, so installing `SKILL.md` alone will break it.

Start by cloning the repo somewhere stable:

```bash
git clone "https://github.com/flytiger-eco/acu-report-skill.git" ~/workspace/acu-report-skill
```

### Qoder IDE

Two ways to install: place the skill directory yourself, or import it through the IDE.

**Option A — Directory install**

Put the complete skill folder at one of these locations:

- `~/.qoder/skills/acu-report-skill/` — **user-level**, available in every project
- `<repo>/.qoder/skills/acu-report-skill/` — **project-level**, scoped to one repo

```bash
# User-level install
mkdir -p ~/.qoder/skills
cp -r ~/workspace/acu-report-skill ~/.qoder/skills/acu-report-skill

# Or project-level install
cd /path/to/other-repo
mkdir -p .qoder/skills
cp -r ~/workspace/acu-report-skill .qoder/skills/acu-report-skill
```

After installing, restart Qoder IDE, then type `/` in the chat input — `acu-report-skill` should appear in the loaded skills list.

**Option B — Import through the IDE**

Use Qoder's skills & commands import entry to import the complete skill package (the folder containing `SKILL.md`, `helpers/`, and `reference/`). The import creates a static copy: when the repo is updated, re-import the package to refresh the installed skill.

### Qwen Code CLI

Copy or symlink the complete skill folder into one of these locations:

- `~/.qwen/skills/acu-report-skill/` — **personal**, available in every project
- `<repo>/.qwen/skills/acu-report-skill/` — **project-level**, can be checked into git and shared with teammates

```bash
# Personal install via symlink — edits in the clone are picked up automatically
mkdir -p ~/.qwen/skills
ln -s ~/workspace/acu-report-skill ~/.qwen/skills/acu-report-skill

# Or project-level install
cd /path/to/other-repo
mkdir -p .qwen/skills
ln -s ~/workspace/acu-report-skill .qwen/skills/acu-report-skill
```

A plain copy (`cp -r ~/workspace/acu-report-skill ~/.qwen/skills/acu-report-skill`) works too if you prefer a static install.

Skills in these directories are discovered automatically in normal sessions. Verify with `/skills` (opens the skills panel), or invoke the skill directly with `/acu-report-skill`.

### OpenCode CLI

OpenCode discovers skills in:

- `~/.config/opencode/skills/acu-report-skill/` — **global**, available in every project
- `<repo>/.opencode/skills/acu-report-skill/` — **project-level**, scoped to one repo

Clone or copy the complete skill package into place (use a real directory; symlink support is not guaranteed):

```bash
# Global install: clone directly into the skills directory
mkdir -p ~/.config/opencode/skills
git clone "https://github.com/flytiger-eco/acu-report-skill.git" \
    ~/.config/opencode/skills/acu-report-skill

# Or project-level install
cd /path/to/other-repo
mkdir -p .opencode/skills
cp -r ~/workspace/acu-report-skill .opencode/skills/acu-report-skill
```

The directory name determines the skill ID — keep it `acu-report-skill`. The agent loads the skill automatically when relevant; to load it explicitly, mention `@acu-report-skill` in your prompt. Start a new session after installing and verify the skill is available there.

---

## How the agent uses this skill

Once installed, the agent will:

1. Advertise the skill's name + description so it can be triggered automatically when the conversation matches the `description` (profiling a kernel, diagnosing bottlenecks, reading an `acu` report, writing an optimization plan).
2. Let the user invoke it manually — `/acu-report-skill` in Qoder IDE and Qwen Code, `@acu-report-skill` in OpenCode.

When invoked, the agent reads `SKILL.md`, follows its workflow (phases 0 → 6 in `reference/01-workflow.md`), and uses the helper scripts in `helpers/` as needed. The helpers are invoked by the agent within the skill workflow, not as standalone user-facing entry points.

---

## Requirements

- SAIL SDK with `nvcc`
- Asight Compute CLI `acu`
- The `acu_report` Python module, obtained via either:
  - The installer `helpers/install_acu_report.py` — downloads and installs the wheel for the current OS (macOS / Linux / Windows) from the official release site, pure stdlib
  - `$PPU_SDK/asight/extras/python/` (if SAIL SDK is installed and includes Asight)
  - `$ASIGHT_HOME/extras/python/` (if Asight Compute is installed standalone)
- A PPU that the current user can access (confirm with `ppu-smi -L`)

The skill is optimized for ZW-M890 metric names. The workflow and helpers work on any PPU GPU that Asight Compute supports. See `reference/08-ppu-metric-names.md` for metric name guidance.

---

## Running the tests

The tests in `tests/` run on a regular workstation (no PPU, no `acu_report` install): the analysis helpers are exercised against a fake `acu_report` module. They use only the Python standard library.

```bash
python -m unittest discover -s tests -v
```

GitHub Actions runs the same tests on Ubuntu for every push and pull request (`.github/workflows/ci.yml`). Profiling on a real PPU is not covered by these tests and is verified manually.

---

## License

This project is licensed under the MIT License. The full license text is available in the LICENSE file in this repository.

Copyright (c) 2026 hanlab
Copyright © 2026 Zhejiang Runhe Cloud Intelligence Technology Co., Ltd.

This project is developed by adapting a publicly available companion SDK.

If this project includes third-party open source components, their license notices are provided in the corresponding component directory.

This software is provided "AS IS", without warranty of any kind. See the LICENSE file for the full disclaimer and limitation of liability.
