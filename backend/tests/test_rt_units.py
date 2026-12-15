"""Unit checks for the real-time helpers that need no database."""

from app.workers.jobs.tdx_fetch import lane_speed


def test_rt_001_detector_speed_is_the_average_of_plausible_lanes():
    live = {"VDID": "VD-1", "LinkFlows": [{"Lanes": [{"Speed": 20}, {"Speed": 40}, {"Speed": -99}, {"Speed": 0}]}]}
    assert lane_speed(live) == 30
    assert lane_speed({"VDID": "VD-2", "LinkFlows": []}) is None
