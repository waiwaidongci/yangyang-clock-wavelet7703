"""Use an orthonormal, four-level Haar transform for escapement residuals."""
from math import fsum, sqrt


SCALE = sqrt(2.0)
FIELDS = tuple(f"e{index:02d}_ms" for index in range(1, 17))
BANDS = ("two_ticks", "four_ticks", "eight_ticks", "sixteen_ticks")


def _decompose(signal):
    approximations = list(signal)
    details = []
    while len(approximations) > 1:
        pairs = list(zip(approximations[::2], approximations[1::2]))
        details.append([(left - right) / SCALE for left, right in pairs])
        approximations = [(left + right) / SCALE for left, right in pairs]
    return approximations[0], details


def _reconstruct(approximation, details):
    signal = [approximation]
    for band in reversed(details):
        signal = [(value + sign * detail) / SCALE
                  for value, detail in zip(signal, band) for sign in (1, -1)]
    return signal


def evaluate(rows, params):
    output = []
    full_energies, kept_energies, errors = [], [], []
    for row in rows:
        signal = [row[field] for field in FIELDS]
        approximation, details = _decompose(signal)
        indices = [(band, column) for band, values in enumerate(details) for column in range(len(values))]
        indices.sort(key=lambda index: -abs(details[index[0]][index[1]]))
        kept = set(indices[:params.keep_details])
        compressed = [[value if (band, column) in kept else 0.0 for column, value in enumerate(values)]
                      for band, values in enumerate(details)]
        energies = [fsum(value ** 2 for value in band) for band in details]
        energy = fsum(energies)
        retained = fsum(value ** 2 for band in compressed for value in band)
        restored = _reconstruct(approximation, compressed)
        rmse = sqrt(fsum((real - estimate) ** 2 for real, estimate in zip(signal, restored)) / len(signal))
        fast_share = energies[0] / energy if energy > 1e-12 else 0.0
        centered_rms = sqrt(energy / len(signal))
        mean = fsum(signal) / len(signal)
        dominant = BANDS[max(range(len(energies)), key=energies.__getitem__)] if energy > 1e-12 else "flat"
        output.append({
            "id": row["id"], "bench": row["bench"], "movement": row["movement"],
            "mean_offset_ms": round(mean, 6), "centered_rms_ms": round(centered_rms, 6),
            "fast_band_energy_share": round(fast_share, 6), "dominant_band": dominant,
            "reconstruction_rmse_ms": round(rmse, 6),
            "review": bool(abs(mean) >= 2.5 or (centered_rms >= 3.2 and fast_share >= 0.62) or rmse >= 1.2),
        })
        full_energies.append(energy)
        kept_energies.append(retained)
        errors.append(rmse)
    total = fsum(full_energies)
    if total <= 1e-12:
        raise ValueError("The batch has no within-window variation to analyze.")
    return {
        "metrics": {"retained_detail_energy": round(min(fsum(kept_energies) / total, 1.0), 8),
                    "mean_reconstruction_rmse_ms": round(fsum(errors) / len(errors), 6)},
        "diagnostics": {"window_size": len(FIELDS), "detail_budget": params.keep_details,
                        "band_order": list(BANDS), "nominal_tick_interval_ms": 500},
        "records": output,
    }
