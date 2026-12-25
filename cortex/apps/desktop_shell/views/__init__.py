"""What a person sees: one folder for each place and each window.

A view draws documents and says what was pressed. It knows neither the daemon nor who
brings the documents. What can be decided without Qt is decided in a module without Qt.

What several of them need is here, once:

=====================  ===============================================================
:mod:`~.now`           What time it is, and what is said while Cortex is away. No Qt.
:mod:`~.waiting`       From a question, or from a press, to its answer.
:mod:`~.keyboard`      Where the keyboard goes when a part goes that has it.
:mod:`~.edge`          The line under a page that goes on behind it.
:mod:`~.errands`       Work that takes a while, and is never done where a window waits.
:mod:`~.over_others`   What macOS is told about a window over those of other programs.
=====================  ===============================================================
"""
