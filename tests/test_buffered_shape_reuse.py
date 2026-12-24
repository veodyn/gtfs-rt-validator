from __future__ import annotations

import gtfs_rt_validator.geometry.buffer as buffer_module
from test_static_context import context_from, stop_time, trip
from test_static_context_geometry import FOUR_POINTS, two_shape_tables


def count_curves_built(monkeypatch):
    built = []
    real = buffer_module._buffer_curve

    def counting(shape, distance):
        built.append(shape)
        return real(shape, distance)

    monkeypatch.setattr(buffer_module, "_buffer_curve", counting)
    return built


def test_repeated_containment_queries_build_the_offset_curve_once(tmp_path, monkeypatch):
    built = count_curves_built(monkeypatch)
    ctx = context_from(tmp_path, two_shape_tables(FOUR_POINTS))

    answers = [
        ctx.buffered_trip_shape("T1").contains(lon, lat)
        for lon, lat in [(-82.45, 27.95), (0.0, 0.0), (-82.44, 27.96)]
    ]

    assert answers == [True, False, True]
    assert built == [((-82.45, 27.95), (-82.43, 27.97))]


def test_trips_on_one_shape_share_its_offset_curve_and_other_shapes_do_not(tmp_path, monkeypatch):
    built = count_curves_built(monkeypatch)
    tables = two_shape_tables(FOUR_POINTS)
    tables["trips.txt"].append(dict(trip("T3"), shape_id="SH1"))
    tables["stop_times.txt"].append(stop_time("T3", "S1", "1"))
    ctx = context_from(tmp_path, tables)

    on_first_shape = (-82.45, 27.95)
    answers = {t: ctx.buffered_trip_shape(t).contains(*on_first_shape) for t in ("T1", "T2", "T3")}

    assert answers == {"T1": True, "T2": False, "T3": True}
    assert built == [ctx.trip_shapes["T1"], ctx.trip_shapes["T2"]]
