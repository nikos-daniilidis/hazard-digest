from pathlib import Path

import geopandas
import pytest
from matplotlib.colors import to_rgba
from shapely.geometry import box

from hazard_digest import cli
from hazard_digest.layers import Layer, LegendEntry
from hazard_digest.plotting import plot_comparison, plot_comparisons
from hazard_digest.regions import fit_view, get_region
from hazard_digest.sources.adapters import ADAPTERS
from hazard_digest.sources.ar6_cid import load_ar6_cid
from hazard_digest.sources.ar6_layers import ar6_layers
from hazard_digest.vocabulary import hazard_matches, hazard_names, load_reference

ASSETS = Path(__file__).parents[1] / "data" / "assets"
DATA = load_ar6_cid(ASSETS)


def divisions(hazard: str = "FL") -> Layer:
    """A stand-in for a ThinkHazard! layer with two divisions in Africa."""
    frame = geopandas.GeoDataFrame(
        {"category": ["HIG", "HIG"]},
        geometry=[box(0, 0, 10, 10), box(10, 0, 20, 10)],
        crs="EPSG:4326",
    )
    return Layer(
        source="thinkhazard",
        hazard=hazard,
        frame=frame,
        legend=(LegendEntry("HIG", "High", "#e31a1c"),),
        title="River flood hazard level",
        legend_title="Hazard level",
        notes=("Source: ThinkHazard!",),
        version="20260101T000000Z",
        outline_note="Lines: ADM1 divisions",
    )


def ar6_layer() -> Layer:
    (layer,) = ar6_layers(DATA, ["river-flood"])
    return layer


def test_matches_use_known_codes_once() -> None:
    entries = load_reference("hazard_matches.toml")["match"]
    for source in ("thinkhazard", "ar6"):
        codes = [code for entry in entries for code in entry[source]]
        assert len(codes) == len(set(codes))
        assert set(codes) <= set(hazard_names(source))


def test_matches_take_the_second_source_default() -> None:
    forward = hazard_matches("thinkhazard", "ar6")
    assert list(forward) == ["FL", "UF", "CF", "LS", "CY", "DG", "EH", "WF"]
    assert forward["DG"] == "hydrological-drought"
    backward = hazard_matches("ar6", "thinkhazard")
    assert len(backward) == 10
    assert backward["aridity"] == backward["agricultural-drought"] == "DG"


@pytest.mark.parametrize("ar6_first", [True, False])
def test_first_source_outlines_are_on_both_panels(ar6_first: bool) -> None:
    pair = [ar6_layer(), divisions()]
    first, second = pair if ar6_first else pair[::-1]
    region = get_region("africa")
    figure = plot_comparison(first, second, region, fit_view(region))

    left, right = figure.axes
    assert left.get_xlim() == right.get_xlim() and left.get_ylim() == right.get_ylim()
    for ax in figure.axes:
        lines = [
            c for c in ax.collections
            if list(c.get_linewidths()) == [first.outline_width]
            and tuple(c.get_edgecolors()[0]) == to_rgba("black")
        ]
        assert len(lines) == 1
    assert left.get_title() == f"{first.title}: Africa"
    assert right.get_title() == f"{second.title}: Africa"
    assert [legend.get_title().get_text() for legend in figure.legends] == [
        first.legend_title,
        second.legend_title,
    ]
    notes = [text.get_text() for text in figure.texts]
    assert first.outline_note is not None
    assert first.outline_note not in notes[0]
    assert first.outline_note in notes[1]


def test_output_path_holds_the_snapshot_of_either_source(tmp_path: Path) -> None:
    for pair, name in (((ar6_layer(), divisions()), "river-flood"), ((divisions(), ar6_layer()), "FL")):
        files = plot_comparisons([pair], ["africa"], out_dir=tmp_path, dpi=20)
        assert files == [tmp_path / "20260101T000000Z" / "africa" / f"{name}.png"]
        assert files[0].is_file()


def test_ocean_region_is_rejected_before_writing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ocean"):
        plot_comparisons([(ar6_layer(), divisions())], ["africa", "ar6:SPO"], out_dir=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.fixture
def sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Real AR6 files and a fake ThinkHazard! adapter."""
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "assets").symlink_to(ASSETS)
    monkeypatch.chdir(tmp_path)
    fake = ADAPTERS["thinkhazard"]
    monkeypatch.setitem(
        ADAPTERS,
        "thinkhazard",
        type(fake)(
            fake.hazard_codes,
            False,
            lambda codes, data_dir, snapshot: [divisions(c) for c in codes],
            versioned=True,
        ),
    )


@pytest.mark.usefixtures("sources")
def test_cli_compare(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["compare", "ar6", "thinkhazard", "--hazard", "aridity", "hydrological-drought"]
    assert cli.main([*args, "--region", "africa", "--dpi", "20"]) == 0
    root = "outputs/compare/ar6-vs-thinkhazard/20260101T000000Z/africa"
    assert capsys.readouterr().out.split() == [
        f"{root}/aridity.png",
        f"{root}/hydrological-drought.png",
    ]


@pytest.mark.usefixtures("sources")
def test_cli_compare_default_draws_every_match(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["compare", "thinkhazard", "ar6", "--region", "africa", "--dpi", "20"]) == 0
    assert len(capsys.readouterr().out.split()) == 8


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["thinkhazard", "ar6", "--hazard", "FL", "EQ"], "No match in ar6 for: EQ"),
        (["thinkhazard", "ar6", "--hazard", "river-flood"], "Unknown or unavailable"),
        (["ar6", "ar6"], "two different sources"),
        (["ar6", "atlas"], "atlas"),
    ],
)
@pytest.mark.usefixtures("sources")
def test_cli_compare_errors(
    args: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["compare", *args]) == 1
    assert message in capsys.readouterr().err
    assert not Path("outputs").exists()
