"""Phase 8 local DR workflow state machine.

This package models orchestration workflow state only. It does not perform
PostgreSQL promotion, Kafka direction changes, Kubernetes operations, or
HTTP traffic cutovers.
"""

__version__ = "0.1.0"
