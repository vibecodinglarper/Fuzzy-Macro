import os
from unittest import mock

from hypothesis import example, given, strategies as st

from modules.misc import settingsManager

token_lists = st.text(alphabet="abcdefg,_ ", max_size=20)


def _load(entry):
    with mock.patch.object(settingsManager, "loadFuzzyAITokenRankings", lambda: {"sunflower": entry}):
        return settingsManager.loadFuzzyAITokenRanking("sunflower")


@given(preferred=token_lists, ignored=token_lists)
@example(preferred="", ignored="a,b")
@example(preferred="a,b", ignored="")
def test_token_ranking_keeps_one_empty_list(preferred, ignored):
    """Saving every token in one list leaves the other empty, and loading must not refill it from defaults."""
    result = _load({"preferred_tokens": preferred, "ignored_tokens": ignored})
    if preferred == "" and ignored == "":
        assert result == settingsManager._tokenRankingDefaults()
    else:
        assert result == {"preferred_tokens": preferred, "ignored_tokens": ignored}


@given(bad=st.one_of(st.none(), st.integers(), st.lists(st.text()), st.booleans()))
def test_token_ranking_non_string_values_fall_back_to_defaults(bad):
    """A corrupt ranking file never crashes the load and always yields the default two strings."""
    result = _load({"preferred_tokens": bad, "ignored_tokens": bad})
    assert result == settingsManager._tokenRankingDefaults()


@given(st.integers(min_value=0, max_value=10**6), st.integers(min_value=0, max_value=10**6))
def test_field_normalization_converts_numeric_strings(a, b):
    """Numeric strings in a saved field stayed text instead of becoming numbers."""
    out = settingsManager.normalizeFieldSettings(
        "pine tree",
        {"shape": "lines", "distance": str(a), "width": str(b)},
        {"pine tree": {"shape": "lines", "distance": 1, "width": 4}},
    )
    assert out["distance"] == a
    assert out["width"] == b
    assert out["shape"] == "lines"


@given(st.text(alphabet="ab= \t\n1.'", max_size=60))
@example("   \n")
@example("novalue\n")
@example("=5\n")
def test_read_settings_file_never_crashes_on_junk_lines(tmp_path_factory, raw):
    """Blank, whitespace-only or '='-less lines in a settings file raised ValueError."""
    path = tmp_path_factory.mktemp("s") / "timings.txt"
    path.write_text(raw)
    out = settingsManager._readSettingsFileUncached(str(path), {})
    assert all(isinstance(k, str) and k for k in out)


@given(st.dictionaries(st.from_regex(r"[a-z][a-z_]{0,8}", fullmatch=True).filter(lambda k: k != "max_convert_time"),
                       st.integers(-1000, 1000), max_size=6),
       st.lists(st.sampled_from(["", "   ", "garbage", "=oops"]), max_size=4))


def test_read_settings_file_keeps_good_lines_among_bad_ones(tmp_path_factory, good, junk):
    """Malformed lines are skipped and valid key=value lines still come back."""
    lines = [f"{k}={v}" for k, v in good.items()] + junk
    path = tmp_path_factory.mktemp("s") / "timings.txt"
    path.write_text("\n".join(lines))
    assert settingsManager._readSettingsFileUncached(str(path), {}) == good


def test_a_newer_built_in_pattern_replaces_the_copy_in_use(tmp_path, monkeypatch):
    """A git pull skips the updater, so the macro went on running the AI pattern it first copied."""
    shipped, used = tmp_path / "defaults" / "patterns", tmp_path / "patterns"
    shipped.mkdir(parents=True)
    used.mkdir()
    monkeypatch.setattr(settingsManager, "getSettingsDir", lambda: str(tmp_path))
    monkeypatch.setattr(settingsManager, "getPatternsDir", lambda: str(used))
    for name, shipped_at, used_at in (("fuzzy_ai_gather.py", 200, 100), ("blooms_ai.py", 100, 200), ("lines.py", 200, 100)):
        for folder, text, at in ((shipped, "shipped", shipped_at), (used, "in use", used_at)):
            (folder / name).write_text(text)
            os.utime(folder / name, (at, at))
    settingsManager.ensureDefaultPatterns()
    # an edit made after the last shipped change stays, and so does everything that isn't built in
    assert {path.name: path.read_text() for path in used.iterdir()} == {
        "fuzzy_ai_gather.py": "shipped", "blooms_ai.py": "in use", "lines.py": "in use"}
