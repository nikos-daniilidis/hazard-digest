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

## Credentials

Credentials are read from environment variables, falling back to a gitignored `.env` file. Never put them in `hazard_digest.toml`.

| Source | Variables |
|---|---|
| ThinkHazard! | none |
