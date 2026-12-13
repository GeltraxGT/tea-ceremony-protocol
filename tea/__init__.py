"""Tea Ceremony Protocol: a ritual handshake as anti-abuse friction.

Simulation only -- not a security product. See ``tea.core`` for the honest
model notes (the ceremony taxes everyone; precise, patient bots are not
stopped by timing).
"""

from tea.core import (
    POLICIES,
    SCENARIOS,
    CeremonyConfig,
    Guest,
    ceremony_steps,
    generate_workload,
    simulate,
)

__all__ = [
    "POLICIES",
    "SCENARIOS",
    "CeremonyConfig",
    "Guest",
    "ceremony_steps",
    "generate_workload",
    "simulate",
]
