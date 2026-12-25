"""The form of everything that crosses a border: between the programs, over HTTP, onto the disk.

Each module is imported by its name, so that a small program such as the native host, which a
browser starts for one question, loads only what it needs.

Times are called ``*_unix_ms`` if they count from 1970 and ``*_mono_ns`` if they are on the
clock of one process, and those come with the ``boot_id`` that says of which. A field that is
missing and one that is null mean the same.
"""
