"""Reconcile a scenario's declared catalog with the corresponding released item list."""
from verify_imprint import events, one, require


RELIC_ORDER = ["RL_004", "RL_005", "RL_014", "RL_016", "RL_017", "RL_018", "RL_019", "RL_020", "RL_021", "RL_022", "RL_023", "RL_024", "RL_001", "RL_002", "RL_003", "RL_006", "RL_009", "RL_007", "RL_008", "RL_010", "RL_011", "RL_012", "RL_013", "RL_015"]
TEAM_ONLY = {"RL_007", "RL_011", "RL_017", "RL_021"}


def catalog(rows, event, legacy_count, party_size):
    if not events(rows, event):
        declared = RELIC_ORDER[:legacy_count]
    else:
        declared = one(rows, event)["cards"].split(",")
        require(legacy_count < len(declared) <= len(RELIC_ORDER) and declared == RELIC_ORDER[:len(declared)],
                f"Unknown or incomplete catalog in {event}")
    return set(declared) - (TEAM_ONLY if party_size == 1 else set())
