"""The place "Days", and what it is joined to."""

from __future__ import annotations

from functools import partial

from cortex.apps.desktop_shell.app import over_http
from cortex.apps.desktop_shell.app.export import Export
from cortex.apps.desktop_shell.app.pages import Shared, say_when_it_is_seen
from cortex.apps.desktop_shell.app.presenter import NoAnswer
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.libs.schemas.realtime import SessionsReply
from cortex.libs.schemas.views import DaysView
from cortex.services.keeping.local_time import this_mac


def days(shared: Shared) -> DaysPage:
    cortex, page = shared.cortex, DaysPage(calendar=this_mac, clock=shared.clock)
    export = Export(cortex, shared.errands, this_mac, page)

    # Whether Cortex is there at all the page hears before that, and asks anew once it is.
    def take_days(answer: DaysView | NoAnswer) -> None:
        if isinstance(answer, DaysView):
            page.apply_days(answer)
        elif answer is NoAnswer.FAILED:
            page.apply_no_days()

    def take_report(day: str, answer: SessionsReply | NoAnswer) -> None:
        if answer is NoAnswer.FAILED or isinstance(answer, SessionsReply) and answer.error:
            page.apply_day_report(day, None)
        elif isinstance(answer, SessionsReply):
            page.apply_day_report(
                day, tuple(answer.sessions), unreadable=answer.unreadable,
                elsewhere=tuple(answer.elsewhere), erasing=answer.erasing,
            )  # fmt: skip

    def erase(day: str) -> None:
        shared.errands.run(
            page, partial(over_http.erase_a_day, shared.config, day), partial(page.apply_erased, day),
            lambda error: page.apply_erased(day, trouble=over_http.why(error)),
        )

    page.days_wanted.connect(lambda before: cortex.ask_for_days(before, take_days))
    page.said.connect(cortex.say_how_it_was)
    page.report_wanted.connect(lambda day: cortex.ask_for_sessions(day, partial(take_report, day)))
    page.export_wanted.connect(export.save)
    page.erase_wanted.connect(erase)
    page.remedy_wanted.connect(shared.remedy)
    export.done.connect(page.apply_export)
    cortex.standing.follow(lambda now: page.apply_away(now.away))
    cortex.day.follow(page.apply_day)
    cortex.days.follow(page.apply_days)
    say_when_it_is_seen(shared, page, "days")
    return page


__all__ = ["days"]
