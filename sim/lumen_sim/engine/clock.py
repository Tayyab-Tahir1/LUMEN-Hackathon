"""The engine's single source of truth for tick duration. Import these instead of redefining them."""

TICK_MINUTES = 15
TICKS_PER_HOUR = 60 // TICK_MINUTES
TICK_HOURS = TICK_MINUTES / 60.0
