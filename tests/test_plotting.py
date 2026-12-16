import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

import geopandas
import matplotlib.image
import matplotlib.pyplot
import numpy
import pandas
import pytest
import shapely
from matplotlib.colors import to_hex, to_rgba
from shapely.geometry import Polygon, box

from hazard_digest.layers import Layer
from hazard_digest.plotting import (
    SEA_COLOUR,
    output_path,
    plot_hazard,
    plot_hazards,
    select_for_view,
)
from hazard_digest.processing import LEVELS, ProcessedData, ProcessingReport
from hazard_digest.regions import fit_view, get_region
from hazard_digest.sources.thinkhazard_layers import (
    LEVEL_COLOURS,
    NO_DATA_COLOUR,
    level_categories,
    thinkhazard_layers,
)

SNAPSHOT = "20261215T074943Z"
SNAPSHOTS = Path("data/thinkhazard")


def make_frame(geoms: list[Polygon], levels: list[str | None]) -> geopandas.GeoDataFrame:
    n = len(geoms)
    return geopandas.GeoDataFrame(
        {
            "division_code": [str(i) for i in range(n)],
            "level": pandas.Categorical(levels, categories=list(LEVELS), ordered=True),
            "draw_order": numpy.arange(n),
        },
        geometry=geopandas.GeoSeries(geoms, crs="EPSG:4326"),
    )


def processed(frame: geopandas.GeoDataFrame, *hazards: str) -> ProcessedData:
    report = ProcessingReport(0, (), (), {}, {})
    return ProcessedData({h: frame for h in hazards}, report, {"snapshot_id": SNAPSHOT})


def layer(frame: geopandas.GeoDataFrame, hazard: str = "FL") -> Layer:
    return thinkhazard_layers(processed(frame, hazard), [hazard])[0]


def layers(frame: geopandas.GeoDataFrame, *hazards: str) -> list[Layer]:
    return thinkhazard_layers(processed(frame, *hazards), hazards)


def level_colours(levels: Iterable[object]) -> list[str]:
    colours = dict(LEVEL_COLOURS, **{"no-data": NO_DATA_COLOUR})
    return [colours[c] for c in level_categories(levels)]


@pytest.fixture
def frame() -> geopandas.GeoDataFrame:
    return make_frame(
        [box(10, 10, 20, 20), box(0, 0, 5, 5), box(30, -10, 35, -5), box(-60, 10, -50, 20)],
        ["HIG", None, "LOW", "VLO"],
    )


def test_colours_follow_the_levels() -> None:
    colours = level_colours(["VLO", "LOW", "MED", "HIG"])
    assert len(set(colours)) == 4
    assert colours == [LEVEL_COLOURS[k] for k in LEVELS]
    lightness = [sum(to_rgba(c)[:3]) for c in colours]
    assert lightness == sorted(lightness, reverse=True)
    assert level_colours([None, float("nan"), pandas.NA]) == [NO_DATA_COLOUR] * 3
    assert NO_DATA_COLOUR not in colours


def test_select_keeps_everything_and_leaves_input_alone() -> None:
    frame = make_frame([box(-175, 0, -170, 5), box(150, 0, 155, 5), box(100, 40, 110, 45)], ["LOW"] * 3)
    before = frame.geometry.to_wkt().tolist()
    view = fit_view(get_region("oceania"))
    selected = select_for_view(frame, view)
    assert frame.geometry.to_wkt().tolist() == before
    assert list(selected["division_code"]) == ["0", "1", "2"]
    # -175 is drawn at 185 for a map centred on 150 degrees east
    assert selected.geometry.iloc[0].bounds[0] == pytest.approx(185)
    assert selected.geometry.iloc[1].bounds == (150, 0, 155, 5)


def test_division_on_the_seam_is_clipped_not_smeared() -> None:
    # centred on 150, the seam is at -30 (= 330): this box straddles it.
    # Equirectangular keeps the projected sizes easy to read.
    straddling = make_frame([box(-40, 0, -20, 10)], ["HIG"])
    view = fit_view(get_region("oceania"), "+proj=eqc +lon_0=150")
    assert view.window == (-30.0, 330.0)
    selected = select_for_view(straddling, view)
    assert len(selected) == 2
    widths = [g.bounds[2] - g.bounds[0] for g in selected.geometry]
    assert sum(widths) == pytest.approx(20)
    spans = [g.bounds[2] - g.bounds[0] for g in selected.to_crs(view.crs).geometry]
    smeared = straddling.to_crs(view.crs).geometry.iloc[0].bounds
    assert max(spans) < 0.1 * (smeared[2] - smeared[0])


@pytest.mark.parametrize(
    ("region_id", "antipode_box"),
    [
        ("ar6:SEA", box(-66, -15, -46, 5)),  # centre 124E 4.75N
        ("ar6:GIC", box(-180, -90, 180, -80)),  # polar: the antipode is the South Pole
    ],
)
def test_division_over_the_antipode_does_not_cover_the_map(
    region_id: str, antipode_box: Polygon
) -> None:
    view = fit_view(get_region(region_id))
    selected = select_for_view(make_frame([shapely.segmentize(antipode_box, 1.0)], ["HIG"]), view).to_crs(view.crs)
    assert len(selected) > 0  # the rest of the division is kept
    xmin, ymin, xmax, ymax = view.extent
    assert not selected.intersects(box(xmin, ymin, xmax, ymax)).any()


@pytest.mark.parametrize("region_id", ["globe", "africa", "ar6:SEA"])
def test_sea_is_drawn_under_the_divisions(frame: geopandas.GeoDataFrame, region_id: str) -> None:
    region = get_region(region_id)
    figure = plot_hazard(layer(frame, "FL"), region, fit_view(region))
    (sea,) = figure.axes[0].patches
    assert to_hex(sea.get_facecolor()) == SEA_COLOUR
    assert sea.get_zorder() < figure.axes[0].collections[0].get_zorder()


def test_globe_selection_is_a_plain_copy(frame: geopandas.GeoDataFrame) -> None:
    selected = select_for_view(frame, fit_view(get_region("globe")))
    assert selected is not frame
    assert selected.geometry.equals(frame.geometry)


def test_draw_order_is_row_order(frame: geopandas.GeoDataFrame) -> None:
    region = get_region("africa")
    figure = plot_hazard(layer(frame, "FL"), region, fit_view(region))
    (collection,) = figure.axes[0].collections
    faces = [to_hex(cast(Any, c)) for c in collection.get_facecolor()]
    assert faces == level_colours(frame["level"].astype(object))


def test_legend_title_and_annotation(frame: geopandas.GeoDataFrame) -> None:
    region = get_region("africa")
    figure = plot_hazard(layer(frame, "FL"), region, fit_view(region))
    (legend,) = figure.legends
    assert [t.get_text() for t in legend.get_texts()] == ["Very low", "Low", "Medium", "High", "No data"]
    assert legend.get_title().get_text() == "Hazard level"
    title = figure.axes[0].get_title()
    assert "River flood" in title and "Africa" in title
    text = " ".join(t.get_text() for t in figure.texts)
    assert SNAPSHOT in text and "ThinkHazard!" in text
    assert "CC BY" not in text


def test_ar6_map_carries_attribution_and_outline(frame: geopandas.GeoDataFrame) -> None:
    region = get_region("ar6:SAH")
    figure = plot_hazard(layer(frame, "EQ"), region, fit_view(region))
    assert "Sahara (SAH)" in figure.axes[0].get_title()
    assert "CC BY 4.0" in " ".join(t.get_text() for t in figure.texts)
    assert len(figure.axes[0].collections) == 2  # divisions and outline


def test_output_path() -> None:
    path = output_path(Path("out"), SNAPSHOT, get_region("ar6:SAH"), "FL")
    assert path == Path("out") / SNAPSHOT / "ar6-sah" / "FL.png"


def test_plot_hazards_writes_pngs(tmp_path: Path, frame: geopandas.GeoDataFrame) -> None:
    files = plot_hazards(layers(frame, "FL"), ["globe", "ar6:sah"], out_dir=tmp_path, dpi=50)
    assert files == [
        tmp_path / SNAPSHOT / "globe" / "FL.png",
        tmp_path / SNAPSHOT / "ar6-sah" / "FL.png",
    ]
    for file, width in zip(files, (12, 10), strict=True):
        image = matplotlib.image.imread(file)
        assert 0.8 * width * 50 <= image.shape[1] <= 1.15 * width * 50
        assert image.shape[0] > 100
    assert matplotlib.pyplot.get_fignums() == []
    assert len(plot_hazards(layers(frame, "FL", "EQ"), out_dir=tmp_path, dpi=50)) == 2


def test_invalid_input_writes_nothing(tmp_path: Path, frame: geopandas.GeoDataFrame) -> None:
    drawn = layers(frame, "FL")
    with pytest.raises(ValueError, match="Unknown region"):
        plot_hazards(drawn, ["globe", "atlantis"], out_dir=tmp_path)
    with pytest.raises(ValueError, match="ocean"):
        plot_hazards(drawn, ["ar6:SOO"], out_dir=tmp_path)
    with pytest.raises(ValueError, match="hazard types"):
        thinkhazard_layers(processed(frame, "FL"), ["XX"])
    with pytest.raises(ValueError, match="hazard types"):
        thinkhazard_layers(processed(frame, "FL"), ["EQ"])  # not in `processed`
    with pytest.raises(ValueError, match="Invalid projection"):
        plot_hazards(drawn, ["globe"], projection="nope", out_dir=tmp_path)
    assert not any(tmp_path.iterdir())


def test_empty_selection_still_draws(tmp_path: Path) -> None:
    empty = make_frame([], [])
    files = plot_hazards(layers(empty, "FL"), ["africa"], out_dir=tmp_path, dpi=40)
    assert files[0].is_file()


@pytest.mark.skipif(not any(SNAPSHOTS.glob("*")), reason="no stored snapshot")
def test_real_snapshot_renders(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    from hazard_digest.processing import process_thinkhazard
    from hazard_digest.sources.thinkhazard_snapshot import load_thinkhazard

    caplog.set_level(logging.ERROR)
    data = process_thinkhazard(load_thinkhazard(hazard_types=["FL"]))
    regions = ["globe", "africa", "oceania", "ar6:RAR", "antarctica"]
    files = plot_hazards(thinkhazard_layers(data, ["FL"]), regions, out_dir=tmp_path, dpi=40)
    assert len(files) == 5
    for file in files:
        image = matplotlib.image.imread(file)[..., :3]
        blank = (image > 0.95).all(axis=-1)
        sea = numpy.isclose(image, to_rgba(SEA_COLOUR)[:3], atol=0.01).all(axis=-1)
        assert (~blank & ~sea).mean() > 0.05, file  # land is drawn
