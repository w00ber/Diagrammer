"""Diagrams that name a retired amplifier open on its replacement, AMPG1.

AMP1a, AMPG1a and AMPGrot1a were removed once AMPG1 (G as a label) made
them redundant. A saved diagram that still names one must come back with
the part on the same terminals, the baked G shown as AMPG1's name label,
and any label the user had switched on reading and sitting as before.
"""

from __future__ import annotations

import json
import math

import pytest

AMPS = "circuits/µwave/AMPS"

#: Old part -> (viewBox size, {port: local position}).
OLD = {
    "AMP1a": ((120, 100), {"1": (0, 50), "2": (120, 50)}),
    "AMPG1a": ((120, 100), {"1": (0, 50), "2": (120, 50)}),
    "AMPGrot1a": ((100, 120), {"1": (50, 120), "2": (50, 0)}),
}


def _old_scene(pos, size, local, rotation, flip_h, flip_v):
    """Where the old part put *local*: the item transform is
    translate(c) * scale(flip) * rotate(angle) * translate(-c)."""
    cx, cy = size[0] / 2, size[1] / 2
    x, y = local[0] - cx, local[1] - cy
    a = math.radians(rotation)
    x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    x, y = (-x if flip_h else x), (-y if flip_v else y)
    return pos[0] + cx + x, pos[1] + cy + y


def _load(tmp_path, library, components):
    from diagrammer.canvas.scene import DiagramScene
    from diagrammer.io.serializer import DiagramSerializer

    path = tmp_path / "old.dgm"
    path.write_text(json.dumps({"version": "1.0", "components": components}))
    scene = DiagramScene(library=library)
    fallback = DiagramSerializer.load(scene, path, library=library)
    return scene, fallback


def _component(scene, cid):
    from diagrammer.items.component_item import ComponentItem
    return next(i for i in scene.items()
                if isinstance(i, ComponentItem) and i.instance_id == cid)


@pytest.mark.parametrize("lib", ["PAPER_2pt", "SLIDES_3pt"])
@pytest.mark.parametrize("old", sorted(OLD))
@pytest.mark.parametrize("rotation,flip_h,flip_v",
                         [(0, False, False), (90, False, False),
                          (180, True, False), (270, False, True)])
def test_retired_amp_keeps_its_terminals(tmp_path, library, lib, old,
                                          rotation, flip_h, flip_v):
    assert library.get(f"{lib}/{AMPS}/{old}") is None, "part not retired"
    size, ports = OLD[old]
    pos = (100.0, 200.0)
    scene, fallback = _load(tmp_path, library, [{
        "id": "a", "def_key": f"{lib}/{AMPS}/{old}", "pos": list(pos),
        "rotation": rotation, "flip_h": flip_h, "flip_v": flip_v}])
    assert fallback == []
    item = _component(scene, "a")
    assert item.library_key == f"{lib}/{AMPS}/AMPG1"
    for port in item.ports:
        want = _old_scene(pos, size, ports[port.port_name],
                          rotation, flip_h, flip_v)
        got = port.scene_center()
        assert (got.x(), got.y()) == pytest.approx(want, abs=1e-6), port.port_name
    # The G the old part drew is AMPG1's name label, on; the plain amp's off.
    name = item.label_state("name")
    assert name.shown == (old != "AMP1a")
    assert name.text is None


@pytest.mark.parametrize("lib,size", [("PAPER_2pt", 10), ("SLIDES_3pt", 14)])
def test_shown_labels_keep_their_text_and_place(tmp_path, library, lib, size):
    pad = 0.4 if lib == "PAPER_2pt" else 0.8
    scene, _ = _load(tmp_path, library, [
        {"id": "flat", "def_key": f"{lib}/{AMPS}/AMP1a", "pos": [0, 0],
         "labels": {"name": {"shown": True},
                    "value": {"shown": True, "offset": [5, 7]}}},
        {"id": "up", "def_key": f"{lib}/{AMPS}/AMPGrot1a", "pos": [300, 0],
         "labels": {"value": {"shown": True, "text": "G = 30 dB"}}},
    ])
    flat = _component(scene, "flat")
    for slot, text, anchor in (("name", "AMP", (60, -pad)),
                               ("value", "G = 20 dB", (65, 100 + pad + 7))):
        st = flat.label_state(slot)
        assert st.shown and st.text == text and st.size == size
        got = flat.mapToScene(flat.labels[slot]._anchor_local())
        assert (got.x(), got.y()) == pytest.approx(anchor, abs=1e-6)

    up = _component(scene, "up")
    st = up.label_state("value")
    assert st.shown and st.text == "G = 30 dB" and st.size == size
    got = up.mapToScene(up.labels["value"]._anchor_local())
    assert (got.x(), got.y()) == pytest.approx((300 - pad, 60), abs=1e-6)
    assert up.label_state("name").shown  # the G


def test_a_fork_of_the_old_part_still_wins(tmp_path, library):
    from diagrammer.io.retired_parts import migrate_component

    class Lib:
        def get(self, key):
            return object()  # every key resolves: the old part is present

    cd = {"def_key": f"PAPER_2pt/{AMPS}/AMPG1a", "pos": [0, 0]}
    assert migrate_component(cd, Lib()) is cd
    assert migrate_component(
        {"def_key": f"PAPER_2pt/{AMPS}/AMPG1", "pos": [0, 0]}, library
    )["def_key"].endswith("/AMPG1")
