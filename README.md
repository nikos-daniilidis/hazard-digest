# Hazard Digest

Tools to download, open, postprocess, save, and visualize natural hazard data.

## Architecture

This package consists of the following components:

### Data download

Download data from external APIs, files in github repos, and files stored locally.

### Data processing

Process the data (select, filter, aggregate, align).

### Data storage

Store the data locally in files using a versioned format. 

### Data visualization

Create static and interactive visualizations of the data for particular hazards, hazard trends, etc., with an emphasis on geographic visualizations.

## Downloading ThinkHazard! data

There is no `fetch` command yet (it comes with stage B), so the download is launched from Python. A full download covers every country, makes about 3,700 requests and takes roughly 35 to 95 minutes.

Run this from the repository root, which is where `hazard_digest.toml` and `data/` are looked up:

```bash
.venv/bin/pip install -e .
mkdir -p tmp
.venv/bin/python -c '
import logging
from hazard_digest.config import load_config
from hazard_digest.sources.thinkhazard import fetch_thinkhazard

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
result = fetch_thinkhazard(load_config(), update=True)
if result.complete:
    boundaries = result.data.boundaries
    print("countries:", result.data.source_info["country_count"])
    print("divisions:", len(boundaries))
    print("null geometries:", boundaries.geometry.isna().sum())
' 2>&1 | tee -a tmp/full_download.log
```

The data is returned in memory and not saved as a snapshot yet. The downloaded responses are kept in `data/partial/thinkhazard/`:

- With `update=True`, running the command again requests only what is missing, so it resumes an interrupted or incomplete download. After a complete download, it reloads the stored responses without requesting anything.
- With `update=False`, the stored responses are discarded and everything is downloaded again.

To try it on a few countries first, set `countries` in `hazard_digest.toml`, for example `countries = ["97"]` for Greece. Changing `countries` prevents resuming, so switch back with `update=False`.

## Credentials

Credentials are read from environment variables, falling back to a gitignored `.env` file. Never put them in `hazard_digest.toml`.

| Source | Variables |
|---|---|
| ThinkHazard! | none |
