"""The ports of this Mac on which the daemon can be reached.

They are here, apart from the settings, for whoever has to find the daemon without loading
the whole configuration, such as the native host that a browser starts. Somebody may have set
others: the running daemon goes by ``CortexConfig.api``.
"""

from __future__ import annotations

HTTP_API_PORT = 9472
WEBSOCKET_PORT = 9473

__all__ = ["HTTP_API_PORT", "WEBSOCKET_PORT"]
