from app.services.overlay import diff_layer, merge_layers
from app.utils.markdown import INTRO_KEY


def test_diff_and_merge_round_trip() -> None:
    inherited: dict[str, str | None] = {"A": "a", "B": "b", "C": "c"}
    wanted = {"A": "a", "B": "changed", "D": "d"}

    layer = diff_layer({"A": "a", "B": "b", "C": "c"}, wanted)

    assert layer == {"B": "changed", "D": "d", "C": None}
    assert merge_layers([inherited, layer]) == wanted


def test_intro_added_by_a_branch_comes_first() -> None:
    assert list(merge_layers([{"A": "a"}, {INTRO_KEY: "# T"}])) == [INTRO_KEY, "A"]
