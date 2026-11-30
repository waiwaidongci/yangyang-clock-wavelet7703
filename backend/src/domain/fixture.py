"""Reproducible residuals of timing windows taken at two repair benches."""
from random import Random


def sample_rows():
    rng = Random(1817)
    rows = []
    for index in range(180):
        pattern = index % 9
        delay = rng.gauss(0, 0.45) + (3.5 if pattern == 1 else 0)
        alternation = rng.uniform(0.2, 0.8) + (4.5 if pattern == 0 else 0)
        broad = rng.uniform(1.8, 5.0) if pattern in (2, 3, 4) else 0.0
        transition = rng.randrange(2, 14)
        impulse = rng.randrange(2, 14) if pattern == 5 else -1
        residuals = []
        for tick in range(16):
            sign = 1 if tick % 2 else -1
            shift = broad if tick >= transition else -broad
            residuals.append(round(delay + sign * alternation + shift + 9.5 * (tick == impulse)
                                   + rng.gauss(0, 0.27), 3))
        rows.append({
            "id": f"esc-{index + 1:03d}", "bench": ("SOUNDBENCH-A", "SOUNDBENCH-B")[index % 2],
            "movement": f"MV-{index // 3 + 1:03d}",
            **{f"e{tick:02d}_ms": value for tick, value in enumerate(residuals, 1)},
        })
    return rows
