from pathlib import Path

import pytest
from nuclear_segmentation.export_naming import allocate, readable
from nuclear_segmentation.export_plan import Option, plan


def test_portable_stems_stable_across_order_and_collisions():
    names = dict(a="Sox", b="sox.", c="Sox_02", d="É", e="E\u0301", f="A/B", g="A:B",
                 h="界" * 40 + "a", i="界" * 40 + "b")
    result = allocate(names)
    assert result == allocate(dict(reversed(list(names.items()))))
    assert list(result.values())[:3] == ["Sox", "sox_03", "Sox_02"]
    assert (result["e"], result["g"]) == ("É_02", "A_B_02")
    assert result["i"].endswith("_02") and len(result["i"].encode()) < 70
    assert readable("Nuclear → Sox + gfp") == "Nuclear_to_Sox_and_gfp"
    assert readable("NUL.txt") == "_NUL.txt"


@pytest.mark.parametrize("name,bundle,members,other", [
    ("Table", True, ("A.csv", "a.csv"), "image.tif"),
    ("Table", True, (), "table/sub.tif"),
    ("image.tif", False, ("image.json",), "IMAGE.json"),
    ("export_manifest.json", False, (), "image.tif"),
])
def test_collision_checks_include_package_members(name, bundle, members, other):
    def option(k, filename):
        path = Path(filename)
        return Option(("session", "source", k), "Owner", "", k, "", path.parent, path.name, "", {}, (), None)
    first, second = option("a", name), option("b", other)
    first.bundle, first.files = bundle, members
    catalog = {o.key: o for o in (first, second)}
    with pytest.raises(ValueError):
        plan(catalog, catalog, "project", {})
