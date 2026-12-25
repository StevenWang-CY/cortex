"""Where the daemon can be reached: the address of this Mac, and two ports.

They are here, apart from the settings, for whoever has to find the daemon without loading
the whole configuration, such as the native host that a browser starts. Somebody may have set
other ports: the running daemon goes by ``CortexConfig.api``.
"""

from __future__ import annotations

HERE = "127.0.0.1"
"""Nobody but this Mac reaches what listens there. So there is no setting for another address."""
HTTP_API_PORT = 9472
WEBSOCKET_PORT = 9473

__all__ = ["HERE", "HTTP_API_PORT", "WEBSOCKET_PORT"]
