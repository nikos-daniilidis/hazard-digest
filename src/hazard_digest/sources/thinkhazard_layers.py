"""ThinkHazard! adapter: ADM1 hazard levels as map layers."""

import logging
from collections.abc import Iterable, Sequence
from pathlib import Path

from hazard_digest.layers import Layer, LegendEntry
from hazard_digest.processing import ProcessedData, process_thinkhazard
from hazard_digest.sources.thinkhazard_snapshot import load_thinkhazard
from hazard_digest.vocabulary import hazard_names, level_names, no_data

logger = logging.getLogger(__name__)

# ColorBrewer YlOrRd, 4 classes, for VLO..HIG; light grey for no data.
LEVEL_COLOURS = dict(zip(level_names(), ("#ffffb2", "#fecc5c", "#fd8d3c", "#e31a1c"), strict=True))
NO_DATA_COLOUR = "#d0d0d0"
SOURCE_TEXT = "Source: ThinkHazard! (GFDRR), ADM1 hazard levels"
LEGEND_TITLE = "Hazard level"
OUTLINE_TEXT = "Lines: ADM1 divisions, ThinkHazard! (GFDRR)"


def level_categories(levels: Iterable[object]) -> list[str]:
    """Legend category per level code; missing or unknown levels become no-data."""
    missing = no_data()[0]
    return [
        level if isinstance(level, str) and level in LEVEL_COLOURS else missing
        for level in levels
    ]


def thinkhazard_layers(processed: ProcessedData, hazard_types: Iterable[str]) -> list[Layer]:
    """One layer per hazard type.

    Args:
        processed: Output of `process_thinkhazard`; its `source_info` must hold
            `snapshot_id`. Not modified.
        hazard_types: Hazard codes.

    Returns:
        The layers, in the order of `hazard_types`.

    Raises:
        ValueError: A hazard type is unknown or not in `processed`.
    """
    names = hazard_names()
    wanted = list(dict.fromkeys(hazard_types))
    unknown = [h for h in wanted if h not in names or h not in processed.hazards]
    if unknown:
        raise ValueError(f"Unknown or unavailable hazard types: {', '.join(unknown)}")
    snapshot_id = str(processed.source_info["snapshot_id"])
    legend = tuple(
        LegendEntry(code, level_names()[code], colour) for code, colour in LEVEL_COLOURS.items()
    ) + (LegendEntry(*no_data(), NO_DATA_COLOUR),)

    layers = []
    for hazard_type in wanted:
        frame = processed.hazards[hazard_type]
        frame = frame.assign(category=level_categories(frame["level"].astype(object)))
        layers.append(
            Layer(
                source="thinkhazard",
                hazard=hazard_type,
                frame=frame,
                legend=legend,
                title=f"{names[hazard_type]} hazard level",
                legend_title=LEGEND_TITLE,
                notes=(f"{SOURCE_TEXT} · snapshot {snapshot_id}",),
                version=snapshot_id,
                outline_note=OUTLINE_TEXT,
            )
        )
    return layers


def load_thinkhazard_layers(
    hazard_types: Sequence[str], data_dir: Path, snapshot_id: str | None = None
) -> list[Layer]:
    """Load a snapshot, process it and return its layers."""
    data = load_thinkhazard(data_dir, snapshot_id=snapshot_id, hazard_types=hazard_types)
    processed = process_thinkhazard(data)
    report = processed.report
    logger.info(
        "processing: %d geometries repaired, %d hazard types with dropped rows",
        report.repaired_geometries,
        len(report.dropped_boundaries) + len(report.dropped_levels),
    )
    return thinkhazard_layers(processed, hazard_types)
