"""The plottable sources, by name."""

from hazard_digest.layers import Adapter
from hazard_digest.sources.ar6_layers import load_ar6_layers
from hazard_digest.sources.thinkhazard_layers import load_thinkhazard_layers
from hazard_digest.vocabulary import OCEAN_SOURCES, check_source, hazard_names

VERSIONED_SOURCES = frozenset({"thinkhazard"})
_LOADERS = {"thinkhazard": load_thinkhazard_layers, "ar6": load_ar6_layers}
ADAPTERS: dict[str, Adapter] = {
    source: Adapter(
        tuple(hazard_names(source)),
        source in OCEAN_SOURCES,
        load,
        versioned=source in VERSIONED_SOURCES,
    )
    for source, load in _LOADERS.items()
}


def get_adapter(source: str) -> Adapter:
    """Look up the adapter of a source.

    Raises:
        ValueError: If the source is unknown.
    """
    return ADAPTERS[check_source(source)]
