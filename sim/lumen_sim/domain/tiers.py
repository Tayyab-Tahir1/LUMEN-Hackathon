from enum import StrEnum


class Tier(StrEnum):
    """Load-priority tier for a site, from never-shed defence loads to first-shed loads.

    T0D is the civil-protection/defence tier: sirens, ESTER emergency radio, 112 dispatch,
    resilience centres, shelters, rescue stations, and opaque defence sites. It carries the
    same weight as T0 (hospitals, water works, telecom core) but is tracked separately because
    it follows Estonian civil-protection policy rather than clinical/utility criticality.
    """

    T0D = "T0D"
    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"
    T4 = "T4"

    @property
    def weight(self) -> float:
        """MILP objective weight for keeping one unit of this tier's load served."""
        return _WEIGHTS[self]

    @property
    def sheddable(self) -> bool:
        """Whether this tier may ever be shed. False only for T0D and T0."""
        return self not in (Tier.T0D, Tier.T0)


_WEIGHTS: dict[Tier, float] = {
    Tier.T0D: 1000,
    Tier.T0: 1000,
    Tier.T1: 100,
    Tier.T2: 10,
    Tier.T3: 1,
    Tier.T4: 0.1,
}

# Shedding priority, lowest weight (shed first) to highest weight (shed last / never).
SHED_ORDER: tuple[Tier, ...] = tuple(sorted(Tier, key=lambda t: t.weight))
