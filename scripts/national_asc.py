"""Keep SG surgery-center facility fees separate from professional schedules."""

from collections import defaultdict

import duckdb

if __package__:
    from .national_benchmarks import sample
else:
    from national_benchmarks import sample

SCOPES = ("45380", "45385", "43235", "43239")


def state_rates(folder):
    # Ambetter can report ASC claims in professional format. Require SG and
    # surgery-center place of service alone. No discounts or extra modifiers.
    rows = duckdb.execute(
        """
        SELECT billing_code, median(DISTINCT negotiated_rate)
        FROM read_parquet(?)
        WHERE billing_code_type='CPT' AND billing_code IN (SELECT unnest(?))
          AND billing_class='professional' AND negotiated_type='negotiated'
          AND modifiers='SG' AND service_codes='24'
          AND negotiated_rate BETWEEN 1 AND 10000
          AND rate_group_id IN (SELECT rate_group_id FROM read_parquet(?))
        GROUP BY billing_code
        """,
        [
            str(folder / "rates.parquet"),
            list(SCOPES),
            str(folder / "rate_providers.parquet"),
        ],
    ).fetchall()
    return dict(rows)


def surgery_centers(cache, states):
    # A posted fee can cover many providers. Give each state's schedule one
    # vote, even when it lists that fee for many provider groups or NPIs.
    amounts = defaultdict(dict)
    for state in sorted(states):
        for code, amount in state_rates(cache / "pricing" / state).items():
            amounts[code][state] = amount
    return {
        code: {"sample": values, "states": sorted(records)}
        for code, records in sorted(amounts.items())
        if (values := sample(list(records.values()), "states"))
    }
