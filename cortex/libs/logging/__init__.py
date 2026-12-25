"""What Cortex writes about itself, and which request a line belongs to."""

from cortex.libs.logging.correlation import (
    correlation_scope,
    get_correlation_id,
    new_correlation_id,
)
from cortex.libs.logging.structured import EventType, configure_logging, write_more

__all__ = [
    "EventType",
    "configure_logging",
    "correlation_scope",
    "get_correlation_id",
    "new_correlation_id",
    "write_more",
]
