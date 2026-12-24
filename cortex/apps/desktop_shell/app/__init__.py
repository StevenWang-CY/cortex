"""The program: it runs the daemon and shows its windows.

=====================  ===============================================================
:mod:`~.life`          From its first moment to its last.
:mod:`~.engine`        The daemon, in a thread of its own, and the line to it.
:mod:`~.trouble`       Which failure it is that keeps it from being there.
:mod:`~.presenter`     Every letter there is: whom it goes to, and what is said back.
:mod:`~.windows`       Which windows there are, and what makes each of them come.
:mod:`~.pages`         The places of the main window, and what Today is joined to.
:mod:`~.days`          What Days is joined to.
:mod:`~.settings`      What each page of Settings is joined to.
:mod:`~.request`       What a request to Claude is joined to, wherever somebody reads it.
:mod:`~.export`        Everything of all days, for a file.
:mod:`~.over_http`     What is asked of Cortex that takes longer than a letter may.
:mod:`~.mac`           What macOS asks of the program itself, and its menus.
:mod:`~.at_login`      Whether macOS opens it when somebody logs in.
:mod:`~.elsewhere`     What it opens outside its own windows.
=====================  ===============================================================

The windows below ``views`` speak in documents and acts, and know nothing of all this. The
daemon knows this program only as a client like any other.

One part that fails takes no other with it: :mod:`cortex.apps.desktop_shell.mistakes`.
"""

# Before Qt. PySide looks into the source of whatever is loaded after it. That takes time, and while
# pydantic is loaded one part at a time, such a look can end in an ImportError.
import cortex.libs.config.settings
import cortex.libs.schemas.realtime
import cortex.libs.schemas.settings
import cortex.libs.schemas.views  # noqa: F401
