from pathlib import Path

import pytest

from hazard_digest import cli
from hazard_digest.plotting import plot_hazard, plot_hazards
from hazard_digest.regions import fit_view, get_region, list_regions
from hazard_digest.sources.adapters import ADAPTERS
from hazard_digest.sources.ar6_cid import CATEGORIES, load_ar6_cid
from hazard_digest.sources.ar6_layers import ar6_layers
from hazard_digest.vocabulary import hazard_names

ASSETS = Path(__file__).parents[1] / "data" / "assets"
DATA = load_ar6_cid(ASSETS)


def test_hazard_codes_cover_the_table_drivers() -> None:
    names = list(hazard_names("ar6").values())
    assert names == list(dict.fromkeys(DATA.table["Climatic impact-driver"]))
    assert ADAPTERS["ar6"].hazard_codes == tuple(hazard_names("ar6"))
    assert ADAPTERS["ar6"].covers_ocean and not ADAPTERS["thinkhazard"].covers_ocean


def test_land_driver() -> None:
    (layer,) = ar6_layers(DATA, ["river-flood"])
    assert len(layer.frame) == 46
    assert [e.label for e in layer.legend] == list(CATEGORIES)
    assert layer.version is None
    notes = "\n".join(layer.notes)
    for text in ("mid-21st century", "RCP4.5", "Table TS.5", "CC BY-NC-ND 4.0", "do not share"):
        assert text in notes
    assert "CC BY 4.0" in notes  # region outlines
    assert "Not shown, no region outline: North Africa, Pacific" in notes


def test_ocean_driver_leaves_land_to_the_coastline() -> None:
    (layer,) = ar6_layers(DATA, ["sea-ice"])
    assert len(layer.frame) == 12
    assert layer.land
    assert [e.label for e in layer.legend] == list(CATEGORIES)
    notes = "\n".join(layer.notes)
    assert "Land is not assessed for this driver" in notes
    assert "Natural Earth" in notes
    assert not any("Not shown" in note for note in layer.notes)


def test_marine_heatwave_colours_land_and_ocean() -> None:
    (layer,) = ar6_layers(DATA, ["marine-heatwave"])
    assert len(layer.frame) == 58
    assert "Land is not assessed" not in "\n".join(layer.notes)


def test_unknown_hazard() -> None:
    with pytest.raises(ValueError, match="hazard types"):
        ar6_layers(DATA, ["FL"])


def test_ocean_regions_are_for_ar6_only() -> None:
    assert len(list_regions("ar6")) == len(list_regions()) + 12
    assert get_region("ar6:spo", "ar6").ocean
    with pytest.raises(ValueError, match="ocean"):
        get_region("ar6:SPO")
    # cut at 180 degrees in the source file, viewed as one piece
    west, _, east, _ = get_region("ar6:SPO", "ar6").view.bounds
    assert (west, east) == pytest.approx((155, 285.4))


def test_legend_and_hatching() -> None:
    (layer,) = ar6_layers(DATA, ["river-flood"])
    region = get_region("africa")
    figure = plot_hazard(layer, region, fit_view(region))
    (legend,) = figure.legends
    assert [t.get_text() for t in legend.get_texts()] == list(CATEGORIES)
    assert any(c.get_hatch() for c in figure.axes[0].collections)


def test_plot_hazards_output_path(tmp_path: Path) -> None:
    files = plot_hazards(ar6_layers(DATA, ["sea-ice"]), ["ar6:SOO"], out_dir=tmp_path, dpi=40)
    assert files == [tmp_path / "ar6-soo" / "sea-ice.png"]
    assert files[0].is_file()


@pytest.fixture
def assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "assets").symlink_to(ASSETS)
    monkeypatch.chdir(tmp_path)


@pytest.mark.usefixtures("assets")
def test_cli_plot(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["plot", "--source", "ar6", "--hazard", "river-flood", "--region", "africa", "--dpi", "40"]
    assert cli.main(args) == 0
    assert capsys.readouterr().out.split() == ["outputs/ar6/africa/river-flood.png"]
    assert cli.main(["plot", "--source", "ar6", "--snapshot", "x"]) == 1
    assert "no snapshots" in capsys.readouterr().err


@pytest.mark.usefixtures("assets")
def test_cli_default_run_draws_every_driver(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["plot", "--source", "ar6", "--dpi", "20"]) == 0
    assert len(capsys.readouterr().out.split()) == 35


def test_cli_lists_ar6(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["hazards", "--source", "ar6"]) == 0
    assert "river-flood\tRiver flood" in capsys.readouterr().out.splitlines()
    assert cli.main(["regions", "--source", "ar6"]) == 0
    assert "ar6:SOO\tSouthern Ocean\tar6" in capsys.readouterr().out.splitlines()
