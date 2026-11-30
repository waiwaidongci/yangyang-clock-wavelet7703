"""Handoff criterion for 机械钟走时录波复听."""


RULE = {"metric": 'retained_detail_energy', "operator": '>=', "threshold": 0.88,
        "success_action": 'release_escapement_relisten_cards', "fallback_action": 'increase_wavelet_coefficient_budget'}


def handoff(result):
    value = result["metrics"][RULE["metric"]]
    eligible = value >= RULE["threshold"]
    return {
        **RULE, "observed": value, "eligible": eligible,
        "action": RULE["success_action"] if eligible else RULE["fallback_action"],
        "review_ids": [row["id"] for row in result["records"] if row["review"]],
    }
