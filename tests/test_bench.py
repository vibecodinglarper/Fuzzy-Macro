"""The replay bench: geometry, Fuzzy's picker lifted from the pattern, profiles and the simulator."""

import json
import math

import pytest

from bench.replay import __main__ as cli
from bench.replay import geometry, sim
from bench.replay.load import Session, find_sessions
from bench.replay.pickers import Candidate, FuzzyPicker, ProfilePicker, load_pattern_picker
from bench.replay.profile import load_profile, load_values
from bench.replay.synth import make_session
from modules.misc import ai_gather_common as agc


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    path = make_session(tmp_path_factory.mktemp("synth"), seconds=40.0, seed=7)
    return Session(path)


def test_offset_box_round_trip():
    capture = {"width": agc.ROBLOX_VIEWPORT_WIDTH, "height": agc.ROBLOX_VIEWPORT_HEIGHT}
    runtime = {
        "token_crop": agc.token_crop_for_capture(capture)["rect"],
        "homography": agc.compute_homography(capture["width"], capture["height"]),
    }
    for tx, ty in [(0.0, 0.0), (2.5, -1.0), (-4.0, 3.0), (1.0, 5.0)]:
        box = geometry.offset_to_box(runtime, tx, ty)
        assert geometry.box_offset(runtime, box) == pytest.approx((tx, ty), abs=1e-3)


def test_synthetic_runtime_maps_field_offsets():
    runtime = geometry.synthetic_runtime(1.5, -2.0, {})
    box = geometry.synthetic_box(4.0, 1.0)
    assert geometry.box_offset(runtime, box) == pytest.approx((2.5, 3.0), abs=1e-6)


def test_fuzzy_picker_is_lifted_from_the_pattern():
    code, constants = load_pattern_picker()
    assert "LABELS_TOKENS" in constants and len(constants["LABELS_TOKENS"]) >= 100
    picker = FuzzyPicker({"width": 5, "size": 1.0})
    near = Candidate("Haste", None, 0.9, 1.0, 0.0)
    far = Candidate("Haste", None, 0.9, 4.0, 0.0)
    assert picker.pick([far, near], (0.0, 0.0)) is near


def test_missing_picker_function_is_reported(tmp_path):
    pattern = tmp_path / "pattern.py"
    pattern.write_text("def _find_best_token(runtime, detections):\n    return None\n")
    with pytest.raises(RuntimeError, match="no longer defines"):
        load_pattern_picker(pattern)


def test_profile_picker_weights_and_ignore():
    profile = load_profile("blue")
    boost = Candidate("Blue Boost", None, 0.9, 3.0, 0.0)
    treat = Candidate("Treat", None, 0.9, 1.0, 0.0)
    assert ProfilePicker(profile, {"width": 5}).pick([treat, boost], (0.0, 0.0)) is boost
    assert FuzzyPicker({"width": 5}).pick([treat, boost], (0.0, 0.0)) is treat
    ignoring = ProfilePicker(profile, {"width": 5, "IGNORED_TOKENS": ["Blue Boost"]})
    assert ignoring.pick([treat, boost], (0.0, 0.0)) is treat
    assert ignoring.pick([Candidate("Treat", None, 0.9, 0.0, 9.5)], (0.0, 0.0)) is None  # past the hard leash


BLUE_FLOWER = {"width": 5, "FIELD_DRIFT_COMPENSATION": True, "FIELD_DIMENSIONS": [2750, 750], "pattern_field_center": [0.0, 0.0]}


@pytest.mark.parametrize("center, whole, reachable", [
    ([0.0, 0.0], False, False),  # the usual circle is 2.7 tiles
    ([0.0, 0.0], True, True),
    (None, True, False),  # with the camera turned the field's sides aren't known, so the circle stays
])
def test_whole_field_reaches_along_the_long_side(center, whole, reachable):
    picker = FuzzyPicker({**BLUE_FLOWER, "pattern_field_center": center}, WHOLE_FIELD=whole)
    assert bool(picker.pick([Candidate("Focus", None, 0.9, 0.0, 5.0)], (0.0, 0.0))) is reachable


def test_whole_field_never_goes_nearer_the_close_edges():
    # started 1 tile right of the middle, so the right edge's limit is 1.7 tiles away and the left one's 3.7
    picker = FuzzyPicker({**BLUE_FLOWER, "pattern_field_center": [-1.0, 0.0]}, WHOLE_FIELD=True)
    reach = {x: bool(picker.pick([Candidate("Focus", None, 0.9, x, 0.0)], (0.0, 0.0))) for x in (1.6, 1.8, -3.6, -3.8)}
    assert reach == {1.6: True, 1.8: False, -3.6: True, -3.8: False}


def test_the_blue_picker_drops_the_preferred_order():
    """A preferred token normally takes over from a target already being walked to."""
    settings = {"PREFERRED_TOKENS": {"Haste": 100}, "PREFERRED_TOKEN_RANKS": {"Haste": 0}, "width": 5}
    near, far = Candidate("Focus", None, 0.9, 0.5, 0.0), Candidate("Haste", None, 0.9, 4.0, 0.0)
    assert FuzzyPicker(settings).pick([near, far], (0.0, 0.0)) is far
    blue = ProfilePicker(load_profile("blue"), settings)
    assert blue.pick([near, far], (0.0, 0.0)) is near
    runtime = {**geometry.synthetic_runtime(0.0, 0.0, blue.labels), "token_labels": blue.labels}
    detections = [(geometry.synthetic_box(c.tx, c.ty), blue.class_ids[c.name], 0.9) for c in (near, far)]
    blue._find_best(runtime, detections)
    assert {target["priority_rank"] for target in runtime["latest_targets"]} == {0}


def test_the_settings_reach_the_pattern():
    from modules.macro.gather import GatherMixin
    from modules.misc.settings_defaults import DEFAULT_GENERAL_SETTINGS

    class Macro(GatherMixin):
        setdat = {**DEFAULT_GENERAL_SETTINGS, "ai_gather_whole_field": True}

    variables = Macro().aiGatherPatternVariables("pine tree", {})
    assert variables["pattern_whole_field"] is True and variables["pattern_blue_token_picker"] is False
    source = load_pattern_picker.__globals__["DEFAULT_PATTERN"].read_text(encoding="utf-8")
    assert all(f'"{name}"' in source for name in ("pattern_whole_field", "pattern_blue_token_picker"))


def test_fuzzy_decision_replay_matches_recording(synthetic):
    result = sim.decision_replay(synthetic, FuzzyPicker(synthetic.meta["pattern"]))
    assert result["scans"] > 100
    assert result["agree"] == result["scans"]


def test_recorded_estimate_close_to_truth(synthetic):
    truth = json.loads((synthetic.path / "synthetic_truth.json").read_text())["collected"]
    values = load_values("values_blue")
    estimate = sim.recorded_estimate(synthetic, sim.build_tracks(synthetic), values)
    assert abs(estimate["collected"] - len(truth)) <= max(3, 0.2 * len(truth))


def test_simulation_runs_every_policy(synthetic):
    values = load_values("values_blue")
    tracks = sim.build_tracks(synthetic)
    for picker in (FuzzyPicker(synthetic.meta["pattern"]), ProfilePicker(load_profile("blue")), ProfilePicker(load_profile("blue-greedy"))):
        row = sim.simulate(synthetic, picker, values, tracks=tracks)
        assert row["collected"] > 0
        assert row["walked"] > 0 and row["wasted"] <= row["walked"]
        assert math.isfinite(row["value"])


def test_sim_experiments_only_lower_collection(synthetic):
    # Not a law of the sim (fewer options can, in principle, pick better); a fixed-seed check
    # that both experiments take tokens away from the optimistic default as intended.
    values = load_values("values_blue")
    tracks = sim.build_tracks(synthetic)
    picker = FuzzyPicker(synthetic.meta["pattern"])
    base = sim.simulate(synthetic, picker, values, tracks=tracks)
    visible = sim.simulate(synthetic, picker, values, tracks=tracks, params={"visible_only": True})
    paused = sim.simulate(synthetic, picker, values, tracks=tracks, params={"move_overhead_s": 1.0})
    auto = sim.simulate(synthetic, picker, values, tracks=tracks, params={"move_overhead_s": "auto"})
    assert visible["collected"] <= base["collected"]
    assert paused["collected"] <= base["collected"]
    assert paused["walked"] <= base["walked"]
    assert auto["collected"] >= 0
    assert sim.measured_move_overhead(synthetic) >= 0.0


def test_committed_moves_pay_for_every_pause(synthetic):
    values = load_values("values_blue")
    tracks = sim.build_tracks(synthetic)
    picker = FuzzyPicker(synthetic.meta["pattern"])
    run = {pause: sim.simulate(synthetic, picker, values, tracks=tracks, params={"commit_moves": True, "move_overhead_s": pause})
           for pause in (0.0, 0.2, 1.0)}
    assert run[0.0]["walked"] > run[0.2]["walked"] > run[1.0]["walked"] > 0
    assert run[0.0]["collected"] > run[1.0]["collected"] > 0


def test_cli_compares_profiles(synthetic, capsys):
    cli.main([str(synthetic.path), "--profile", "blue", "--profile", "blue-greedy"])
    out = capsys.readouterr().out
    for name in ("recorded run", "fuzzy", "blue", "blue-greedy", "sim bias"):
        assert name in out
    assert find_sessions(synthetic.path.parent) == [synthetic.path]


def test_stations_are_stood_in_not_collected():
    from types import SimpleNamespace

    from bench.replay import sim

    scans = [{"t": i * 0.1, "pos": [0.0, 0.0], "detections": []} for i in range(101)]
    session = SimpleNamespace(scans=scans, moves=[], meta={})
    station = sim.Track(0, "Honey Mark Station", 85, 0.9, 2.0, 0.0, 0.0)
    token = sim.Track(1, "Blue Boost", 7, 0.9, -3.0, 0.0, 0.0)
    for tr in (station, token):
        tr.last = tr.expires = 10.0
    assert station.station and not token.station

    class StationFirst:
        name = "station-first"

        def pick(self, candidates, pos):
            return next((c for c in candidates if c.track.station), candidates[0])

    values = {"default": 1.0, "stations_per_s": {"Honey Mark Station": 2.0}}
    result = sim.simulate(session, StationFirst(), values, tracks=[station, token], params={"speed_tiles_per_s": 5.0})
    assert result["collected"] == 0  # the station stays; the token was never chosen
    assert 9.0 < result["station_s"] <= 10.0  # walked 1 tile into its radius, then stood
    assert math.isclose(result["value"], 2.0 * result["station_s"], rel_tol=1e-6)
    assert result["walked"] < 1.5
