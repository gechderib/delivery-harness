"""A scheduled job the mold names differently from how it is delivered still reaches the app."""
import types

from harness.live.apphost import AppVersion


def av(*kinds):
    return AppVersion("1.0.0", types.ModuleType("m"), {}, kinds=tuple(kinds))


def test_the_only_scheduled_kind_takes_an_unnamed_schedule_delivery():
    assert av("ticket.created", "schedule.daily").known_kind("schedule.daily_summary") == "schedule.daily"


def test_a_named_kind_is_left_alone():
    assert av("schedule.daily", "schedule.daily_summary").known_kind("schedule.daily_summary") == "schedule.daily_summary"


def test_several_jobs_need_a_matching_name():
    a = av("schedule.daily", "schedule.weekly_report")
    assert a.known_kind("schedule.daily_summary") == "schedule.daily"
    assert a.known_kind("schedule.restock") == "schedule.restock"


def test_other_families_are_never_renamed():
    assert av("ticket.created").known_kind("ticket.updated") == "ticket.updated"


def test_no_scheduled_kind_in_the_mold():
    assert av("ticket.created").known_kind("schedule.daily_summary") == "schedule.daily_summary"
