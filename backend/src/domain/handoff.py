"""Queue one bench re-listen per movement, targeting its strongest flagged window."""


def _priority(record):
    # Review levels mirror the limits checked by the measurement workflow.
    return max(abs(record["mean_offset_ms"]) / 2.5,
               record["centered_rms_ms"] / 3.2 * record["fast_band_energy_share"] / 0.62,
               record["reconstruction_rmse_ms"] / 1.2)


def plan(records, capacity):
    queue = sorted((row for row in records if row["review"]),
                   key=lambda row: (-_priority(row), row["movement"], row["id"]))
    movements = {}
    for row in queue:
        movements.setdefault(row["movement"], row)
    ordered = list(movements.values())
    items = []
    for row in ordered[:capacity]:
        cause = max(
            (abs(row["mean_offset_ms"]) / 2.5, "check_baseline_rate"),
            (row["centered_rms_ms"] / 3.2 * row["fast_band_energy_share"] / 0.62, "listen_for_beat_asymmetry"),
            (row["reconstruction_rmse_ms"] / 1.2, "replay_original_impulse"),
        )[1]
        items.append({"id": row["id"], "movement": row["movement"], "bench": row["bench"],
                      "dominant_band": row["dominant_band"], "relisten_instruction": cause})
    return {"items": items, "capacity_unit": "ten_minute_bench_relisten",
            "allocated_minutes": 10 * len(items), "flagged_windows": len(queue),
            "queued_movements": len(ordered), "deferred_movements": [row["movement"] for row in ordered[capacity:]]}
