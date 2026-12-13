# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

`hazard-digest` is a lean tool for downloading natural hazard data from external sources, storing and post processing the data snapshots, and producing visualizations. Examples of external sources in use are:

- IPCC Atlas.
- Copernicus Climate Atlas.
- ThinkHazard!

## Architecture

This tool consists of the following components:

- Data download
- Data processing
- Data storage
- Data visualization

See README.md and the specification documents under @docs/specifications for more information.

## Commands

```bash
# Install dependencies
pip install -e .

# Run tests
python -m pytest tests/ -v


```

## git etiquette

Avoid committing code, creating new, and deleting existing branches, unless explicitly requested by the user. It is ok to ask for permission to perform these operations.

## Python Environment

This project uses a virtual environment at `.venv/` (gitignored). **Never use the
bare `pip` or `python` commands** — they resolve to the global pyenv environment.
Always use `.venv/bin/pip` and `.venv/bin/python` (or activate the venv first with
`source .venv/bin/activate`).

## Core Coding Rules

- TBD

## Development Conventions

- **Temporary files:** use `./tmp`, not `/tmp` or other system directories
- **Configuration:** TOML (`tomllib`, stdlib in Python 3.11+)

## Session Scope

Long sessions accumulate context (error traces, test runs, design discussions) and compress judgment. Keep sessions short and focused to avoid drift.

**One letter-group per session.** Each spec group (A, B, C, …) is its own session: implementation + tests + spec checkbox update, then stop. Do not roll into the next group in the same session.

**Design checkpoint before writing any code.** Read the relevant spec section first. Identify any implementation detail in the spec that looks wrong or that would be worth questioning before following it (e.g. a file placement, a data structure choice, an API shape). Raise it with the user before starting.

**Update the spec when it contains mistakes.** If a spec detail is wrong architecture, fix the spec before implementing — don't let "the spec said so" justify a bad decision.                                            