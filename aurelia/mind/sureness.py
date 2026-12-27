"""When a percentage is worth saying. Above ``PLAIN`` she simply says what it is; the number helps only where there
is real doubt. The record keeps every number, and "how sure are you" always gets one."""

PLAIN = 60


def doubt(chance: float) -> str:
    """"45%", or nothing when she is surer than that, or when it was no guess."""
    return f"{round(chance)}%" if 0 < chance <= PLAIN else ""


def with_doubt(name: str, chance: float, gap: str = "  ") -> str:
    """The name, with the percentage only where it is in doubt."""
    return f"{name}{gap}{doubt(chance)}" if doubt(chance) else name
