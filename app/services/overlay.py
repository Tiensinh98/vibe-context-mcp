"""Combine document sections across a chain of branches."""

from collections.abc import Mapping, Sequence

from app.utils.markdown import INTRO_KEY


def merge_layers[T](layers: Sequence[Mapping[str, T | None]]) -> dict[str, T]:
    """Combine layers into one document.

    Args:
        layers: Section maps from the default branch to the current one. `None` hides a section.

    Returns:
        The visible sections. An intro always comes first.
    """
    merged: dict[str, T] = {}

    for layer in layers:
        for key, value in layer.items():
            if value is None:
                merged.pop(key, None)
            else:
                merged[key] = value

    if INTRO_KEY in merged:
        merged = {INTRO_KEY: merged[INTRO_KEY]} | merged

    return merged


def diff_layer(inherited: Mapping[str, str], wanted: Mapping[str, str]) -> dict[str, str | None]:
    """Return the smallest layer that turns `inherited` into `wanted`.

    Args:
        inherited: What the branch sees without its own changes.
        wanted: What the branch should see.

    Returns:
        Changed and new sections, and `None` for removed ones. Order changes are not kept.
    """
    layer: dict[str, str | None] = {
        key: text for key, text in wanted.items() if inherited.get(key) != text
    }
    layer.update({key: None for key in inherited if key not in wanted})

    return layer
