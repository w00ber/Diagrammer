"""Geometry of the routable-cable renderer (items/cable_render.py).

These pin the numbers the design rests on: true-arc fillets, the fitted twist,
which strand is in front at each crossing, the crossing gaps, the amplitude
taper that keeps a strand from folding in a tight bend, and the coax end caps
and ports matching COAX1_MED.
"""
from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath

from diagrammer.items import cable_render as cr
from diagrammer.items.cable_render import (
    END_BACK,
    END_CUT,
    END_FACE,
    PAPER_COAX,
    PAPER_TWISTED_PAIR,
    coax_geometry,
    filleted_path,
    sample_path,
    twist_layout,
    twisted_pair_geometry,
)


def _pts(*xy):
    return [QPointF(x, y) for x, y in xy]


def _straight(length=200.0):
    return filleted_path(_pts((0, 0), (length, 0)), 0)


def _turn90(radius, leg=150.0):
    return filleted_path(_pts((0, 0), (leg, 0), (leg, leg)), radius)


# ---------------------------------------------------------------------------
# Centre path
# ---------------------------------------------------------------------------

def test_fillet_is_a_true_arc():
    r, leg = 20.0, 150.0
    path = _turn90(r, leg)
    # Two straights shortened by r each, joined by a quarter circle.
    assert path.length() == pytest.approx(2 * (leg - r) + math.pi * r / 2, abs=0.05)
    radii = sorted(1 / k for k in sample_path(path).curvature() if k > 0.5 / r)
    assert radii[len(radii) // 2] == pytest.approx(r, rel=0.03)
    assert radii[0] == pytest.approx(r, rel=0.05)


def test_fillet_zero_radius_is_the_polyline():
    path = _turn90(0)
    assert path.length() == pytest.approx(300.0)


def test_fillet_shrinks_to_fit_a_short_leg():
    # Legs of 20: the arc may use at most half of each, so r = 10 at 90 deg.
    path = filleted_path(_pts((0, 0), (20, 0), (20, 20)), 50)
    assert path.length() == pytest.approx(2 * 10 + math.pi * 10 / 2, abs=0.05)


def test_samples_are_by_arclength_with_left_normals():
    smp = sample_path(_straight(100), 0.5)
    assert smp.length == pytest.approx(100)
    assert smp.s[1] - smp.s[0] == pytest.approx(0.5, abs=0.01)
    # Travelling +x on screen (y down), left of travel is up: -y.
    assert smp.normal(10) == pytest.approx((0.0, -1.0))


# ---------------------------------------------------------------------------
# Twist layout
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("length", [130.0, 200.0, 333.0, 517.0])
def test_twist_is_fitted_between_the_tails(length):
    spec = PAPER_TWISTED_PAIR
    lay = twist_layout(length, spec)
    cr_ = lay.crossings()
    assert cr_[0] == pytest.approx(lay.tail)
    assert cr_[-1] == pytest.approx(length - lay.tail)
    # The fitted half period is within 1/(2n) of the nominal one.
    nominal = spec.period / 2
    assert abs(lay.pitch - nominal) / nominal <= 1 / (2 * lay.n) + 1e-9
    for s in cr_:
        assert lay.offset(s) == pytest.approx(0.0, abs=1e-9)


def test_short_cable_still_gets_a_crossing():
    lay = twist_layout(30.0, PAPER_TWISTED_PAIR)
    assert lay.n >= 1 and lay.tail == pytest.approx(10.0)


def test_strands_land_on_the_port_pair():
    lay = twist_layout(200.0, PAPER_TWISTED_PAIR)
    h = PAPER_TWISTED_PAIR.port_half_spacing
    assert lay.offset(0.0) == pytest.approx(h)
    assert lay.offset(200.0) == pytest.approx(lay.end_sign * h)


def test_front_strand_is_the_one_heading_left():
    lay = twist_layout(300.0, PAPER_TWISTED_PAIR)
    eps = 0.01
    seen = set()
    for j, s in enumerate(lay.crossings()):
        slope_a = (lay.offset(s + eps) - lay.offset(s - eps)) / (2 * eps)
        assert lay.a_in_front(j) == (slope_a > 0)
        seen.add(lay.a_in_front(j))
    assert seen == {True, False}        # they take turns


def test_end_sign_follows_the_last_crossing():
    for length in (150.0, 170.0, 190.0, 210.0):
        lay = twist_layout(length, PAPER_TWISTED_PAIR)
        s = lay.crossings()[-1]
        rising = lay.offset(s + 0.01) > lay.offset(s - 0.01)
        assert lay.end_sign == (1 if rising else -1)


def test_crossing_gap_matches_the_hand_drawn_tile():
    spec = PAPER_TWISTED_PAIR
    hg = cr.crossing_half_gap(spec, spec.amplitude, spec.period / 2)
    assert hg == pytest.approx(2.3, abs=0.15)


# ---------------------------------------------------------------------------
# Twisted pair geometry
# ---------------------------------------------------------------------------

def _all_points(runs):
    return [p for run in runs for p in run]


def test_strand_behind_is_broken_at_each_crossing():
    geo = twisted_pair_geometry(_straight(200))
    lay = geo.layout
    for j, s in enumerate(lay.crossings()):
        behind = 1 if lay.a_in_front(j) else 0
        front = 1 - behind
        assert any(abs(p.x() - s) < 0.6 for p in _all_points(geo.strands[front]))
        assert not any(abs(p.x() - s) < 0.6 for p in _all_points(geo.strands[behind]))


def test_pair_ports_are_20_apart_across_the_ends():
    geo = twisted_pair_geometry(_turn90(20))
    (a0, b0), (a1, b1) = geo.ports
    assert math.dist((a0.x(), a0.y()), (b0.x(), b0.y())) == pytest.approx(20.0)
    assert math.dist((a1.x(), a1.y()), (b1.x(), b1.y())) == pytest.approx(20.0)
    # Start runs along +x: the pair sits across it, at x = 0.
    assert a0.x() == pytest.approx(0.0, abs=0.01) and b0.x() == pytest.approx(0.0, abs=0.01)
    # End runs along +y: the pair sits across it, at y = 150.
    assert a1.y() == pytest.approx(150.0, abs=0.01) and b1.y() == pytest.approx(150.0, abs=0.01)


def _worst_fold(path, tapered: bool) -> float:
    """max |d| * k over the cable: an offset d folds where it reaches 1,
    since the offset curve's speed is 1 - k d."""
    smp = sample_path(path)
    lay = twist_layout(smp.length, PAPER_TWISTED_PAIR)
    amp = (cr.tapered_amplitude(smp, PAPER_TWISTED_PAIR.amplitude) if tapered
           else [PAPER_TWISTED_PAIR.amplitude] * len(smp))
    return max(abs(lay.offset(s, a)) * k
               for s, a, k in zip(smp.s, amp, smp.curvature()))


@pytest.mark.parametrize("radius", [0.0, 3.0])
def test_tight_bend_tapers_instead_of_looping(radius):
    """On this route a crest of the twist lands on the bend, so the untapered
    strand would fold (k d > 1, the offset curve running backwards); the
    tapered one stays at k d <= TAPER."""
    path = _turn90(radius, 110)
    assert _worst_fold(path, tapered=False) > 1.0
    assert _worst_fold(path, tapered=True) <= cr.TAPER + 1e-6


def test_taper_limits_amplitude_to_the_bend():
    path = _turn90(3.0, 120)
    smp = sample_path(path)
    amp = cr.tapered_amplitude(smp, PAPER_TWISTED_PAIR.amplitude)
    kap = smp.curvature()
    for a, k in zip(amp, kap):
        if k > 1e-6:
            assert a <= cr.TAPER / k + 1e-9
    assert max(amp) == pytest.approx(PAPER_TWISTED_PAIR.amplitude)   # recovers on the legs


def test_pair_break_cuts_both_strands_and_adds_dots():
    geo = twisted_pair_geometry(_straight(300), breaks=(0.5,))
    gap = PAPER_TWISTED_PAIR.break_gap
    for runs in geo.strands:
        assert not any(abs(p.x() - 150) < gap / 2 - 0.6 for p in _all_points(runs))
    assert [round(d.x(), 1) for d in geo.dots] == pytest.approx(
        [150 - PAPER_TWISTED_PAIR.dot_pitch, 150, 150 + PAPER_TWISTED_PAIR.dot_pitch], abs=0.3)


def test_pair_follows_a_curve():
    curve = QPainterPath(QPointF(0, 100))
    curve.cubicTo(QPointF(120, 100), QPointF(120, 0), QPointF(240, 0))
    geo = twisted_pair_geometry(curve)
    assert all(geo.strands) and geo.layout.n > 4


# ---------------------------------------------------------------------------
# Coax
# ---------------------------------------------------------------------------

def test_coax_ports_match_coax1_med():
    """COAX1_MED: back edge 7 behind the cap centre, port 2.5 beyond it; face
    port 6.5 ahead of the face centre."""
    geo = coax_geometry(_straight(100), ends=(END_BACK, END_FACE))
    back, face = geo.ports
    assert (back.x(), back.y()) == pytest.approx((-9.5, 0.0))
    assert (face.x(), face.y()) == pytest.approx((106.5, 0.0))
    assert len(geo.faces) == 1 and len(geo.backs) == 1


def test_swapping_ends_swaps_caps_not_the_route():
    a = coax_geometry(_straight(100), ends=(END_BACK, END_FACE))
    b = coax_geometry(_straight(100), ends=(END_FACE, END_BACK))
    assert b.ports[0].x() == pytest.approx(-6.5)
    assert b.ports[1].x() == pytest.approx(109.5)
    assert a.body.boundingRect() == b.body.boundingRect()


def test_coax_body_is_the_diameter_wide():
    """The outline is centred on the diameter, as the SVG strokes the end
    ellipse, so the body is exactly as tall as the face."""
    geo = coax_geometry(_straight(100))
    ow = PAPER_COAX.outline_width
    r = geo.body.boundingRect()
    assert r.height() == pytest.approx(PAPER_COAX.diameter - ow, abs=0.01)
    r = geo.outline.boundingRect()
    assert r.height() == pytest.approx(PAPER_COAX.diameter + ow, abs=0.01)


def test_coax_sharp_corner_is_filled():
    geo = coax_geometry(_turn90(0))
    # The outer corner is covered, the inner corner is a point of the outline.
    assert geo.body.contains(QPointF(150 + 8, -8))   # inside the round join
    assert not geo.body.contains(QPointF(150 - 20, 20))


def test_cut_end_has_no_port_and_stops_at_the_wave():
    geo = coax_geometry(_straight(100), ends=(END_CUT, END_FACE))
    assert geo.ports[0] is None and geo.ports[1] is not None
    amp = PAPER_COAX.cut_amplitude * PAPER_COAX.diameter
    assert geo.body.boundingRect().left() >= -amp - 0.05
    assert geo.body.boundingRect().left() <= amp


def test_coax_break_splits_the_body_and_adds_dots():
    w = PAPER_COAX.diameter
    geo = coax_geometry(_straight(300), breaks=(0.5,))
    assert len(geo.body_parts) == 2
    gap = PAPER_COAX.break_gap * w
    amp = PAPER_COAX.cut_amplitude * w
    assert not geo.body.contains(QPointF(150 - gap / 2 + amp + 0.5, 0))
    assert geo.body.contains(QPointF(150 - gap / 2 - amp - 0.5, 0))
    assert [d.x() for d in geo.dots] == pytest.approx(
        [150 - PAPER_COAX.dot_pitch * w, 150, 150 + PAPER_COAX.dot_pitch * w], abs=0.3)


def test_break_is_kept_clear_of_the_ends():
    w = PAPER_COAX.diameter
    geo = coax_geometry(_straight(300), breaks=(0.0,))
    gap = PAPER_COAX.break_gap * w
    assert geo.dots[1].x() == pytest.approx(gap / 2 + PAPER_COAX.cap_rx + w / 2, abs=0.3)


def test_overlapping_breaks_collapse_to_one():
    geo = coax_geometry(_straight(400), breaks=(0.5, 0.52))
    assert len(geo.dots) == 3


def test_coax_on_a_curve_keeps_its_width():
    curve = QPainterPath(QPointF(0, 150))
    curve.cubicTo(QPointF(150, 150), QPointF(150, 0), QPointF(300, 0))
    geo = coax_geometry(curve)
    # Every centre sample sits mid-body: the point half a diameter out along
    # the normal is on the edge, a little further is outside.
    smp = sample_path(curve, 5.0)
    for i in range(2, len(smp) - 2):
        ow = PAPER_COAX.outline_width
        inside = smp.offset_point(i, PAPER_COAX.diameter / 2 - ow / 2 - 0.5)
        outside = smp.offset_point(i, PAPER_COAX.diameter / 2 + ow / 2 + 0.5)
        assert geo.body.contains(inside)
        assert not geo.outline.contains(outside)


def test_unknown_end_style_is_refused():
    with pytest.raises(ValueError):
        coax_geometry(_straight(), ends=("plug", END_FACE))


def test_zero_length_path_is_empty_not_an_error():
    p = QPainterPath(QPointF(5, 5))
    assert coax_geometry(p).body.isEmpty()
    assert twisted_pair_geometry(p).ports is None


def test_coax_survives_a_short_s_jog():
    """Two close opposite fillets (an ortho-45 jog of 20) once made Qt's
    simplified() drop almost the whole body: the stroke is now built from
    the sampled polyline, never from the arcs."""
    pts = [QPointF(120, 269.5), QPointF(120, 530), QPointF(140, 550), QPointF(140, 813.5)]
    centre = cr.filleted_path(pts, 30)
    geo = cr.coax_geometry(centre, cr.PAPER_COAX, ends=(cr.END_BACK, cr.END_FACE))
    for path in (geo.outline, geo.body):
        assert path.boundingRect().height() > 540
        for p in (QPointF(120, 400), QPointF(130, 540), QPointF(140, 700)):
            assert path.contains(p)


def test_back_lead_starts_outside_the_jacket():
    """Joe, 2026-12-17: a nub of the back lead showed inside the jacket.
    It now starts square at the outline's outer edge."""
    geo = coax_geometry(_straight(100), ends=(END_BACK, END_FACE))
    (back, round_start), (_pin, pin_round) = geo.leads
    a, b = back[0], back[-1]
    assert not round_start and pin_round
    # The path starts at x=0 heading +x, so the back bulges toward -x.
    edge = PAPER_COAX.cap_rx + PAPER_COAX.outline_width / 2
    assert a.x() == pytest.approx(-edge)
    assert b.x() == pytest.approx(-(PAPER_COAX.cap_rx + PAPER_COAX.back_port))


def test_long_curved_coax_with_a_break_is_fast_and_whole():
    """A break used to run path booleans on the whole cable: seconds per
    rebuild on a long curve, and the outline lost most of its length."""
    import time
    path = QPainterPath(QPointF(0, 0))
    path.cubicTo(QPointF(800, -200), QPointF(1200, 300), QPointF(2200, 80))
    t = time.perf_counter()
    geo = coax_geometry(path, breaks=(0.1,))
    assert time.perf_counter() - t < 2.0
    # The outline covers the whole run past the break, out to the far end.
    right = geo.outline.boundingRect().right()
    assert right > 2200 - PAPER_COAX.diameter
    end = path.pointAtPercent(0.97)
    assert geo.outline.contains(end) and geo.body.contains(end)
