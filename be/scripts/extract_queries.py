"""Write every query of dw-schema.md section 5 to <out>/<ID>-<slug>.sql (default be/app/sql) with a header comment.

    python3 be/scripts/extract_queries.py
"""
import os
import re
import sys
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.join(HERE, "..", "..", "dw-schema.md")
OUT = os.path.join(HERE, "..", "app", "sql")

# ID: (type of query, step of the monthly cycle that uses it, what it is for)
KIND = {
    "Q1":  ("Mart build (INSERT ... SELECT into mart_creator_category_month)", "Pay, once after month close",
            "Build the monthly payout input per creator x category: gross, fraud-removed, held, released and net qualified views."),
    "Q2":  ("Mart build (INSERT ... SELECT into mart_creator_month)", "Pay, once after month close, after Q1",
            "Build the monthly payout input per creator: tier, segment and contract at month start, suspension, videos, last month's payout, audit adjustment."),
    "Q3":  ("Solver input (SELECT)", "Pay, every time a parameter changes",
            "Give the payout solver what it needs for one parameter set: weighted views, eligible and protected creators, floors, last RPM, audit adjustments."),
    "Q4":  ("KPI calculation (INSERT ... SELECT into dss_kpi_result)", "Pay, after each solver run",
            "Compute and store the KPIs of one payout run, one row per KPI."),
    "Q5":  ("Report: comparison of runs (SELECT)", "Pay, review meeting",
            "Show the runs of one month side by side (KPIs and RPM) so the decision maker can pick one."),
    "Q6":  ("Report: income change distribution (SELECT)", "Pay, review meeting",
            "Show how creator income changes by tier and by main category: median, worst 10%, count below floor."),
    "Q7":  ("Drill-down: explain one creator (SELECT)", "Pay, on request",
            "Explain to one creator how their payout was computed, category by category."),
    "Q8":  ("Calculation (SELECT); the application writes the result into the payout run", "Pay, before building a run",
            "Compute the claw-back or repayment for days paid earlier whose fraud audit was revised."),
    "Q9":  ("Data-quality gate (INSERT ... SELECT into mart_dq_result)", "Pay, before every approval",
            "Run the six data-quality checks of the gate; a FAIL blocks the approval of the month."),
    "Q10": ("Report: KPI (SELECT)", "Review, quarterly",
            "Measure the share of Tier-1 creators who leave or become inactive during a quarter."),
    "Q11": ("Export (SELECT)", "Pay, after approval",
            "Produce the payout file of the approved run for Finance."),
    "Q12": ("Mart build (INSERT ... SELECT into mart_segment_month)", "Plan, once per month",
            "Build the per-segment baseline of the plan model: impressions, watch time per impression, pay per impression."),
    "Q13": ("Solver input and scenario report (SELECT)", "Plan, every time a parameter changes",
            "Give the plan solver its inputs (L, w, p per segment, T, NEW share limit), then show the trade-off table of saved plans."),
    "Q14": ("Report: plan vs actual (SELECT)", "Review, after month close",
            "Check whether the approved exposure plan was delivered and how accurate the payout forecast was."),
    "Q15": ("Report: cohort tracking (SELECT)", "Review, monthly",
            "Follow new creators over their first 90 days and show who reached the graduation bar."),
    "X1":  ("Ad-hoc analysis (SELECT)", "Any time",
            "Compare recommender model versions and test buckets on click rate and dwell time."),
    "X2":  ("Ad-hoc analysis (SELECT)", "Any time",
            "Measure how concentrated traffic is among creators."),
    "X3":  ("Ad-hoc analysis (SELECT), what-if", "Any time",
            "Try another engagement bonus formula on stored data, without any schema change."),
    "X4":  ("Ad-hoc analysis (SELECT)", "Any time",
            "See how device and app version affect viewing quality."),
    "X5":  ("Ad-hoc analysis (SELECT)", "Any time",
            "See how payout is spread across provinces."),
    "X6":  ("Monitoring (SELECT)", "Review, monthly",
            "Watch how late the data of a month arrives in the warehouse, per source."),
}

SLUG = {
    "Q1": "payout-input-by-category", "Q2": "payout-input-by-creator", "Q3": "pay-solver-input",
    "Q4": "run-kpis", "Q5": "compare-runs", "Q6": "income-change", "Q7": "explain-creator",
    "Q8": "audit-adjustment", "Q9": "quality-gate", "Q10": "tier1-churn", "Q11": "payout-file-export",
    "Q12": "segment-baseline", "Q13": "plan-solver-input", "Q14": "plan-vs-actual", "Q15": "new-creator-cohort",
    "X1": "recommender-experiment", "X2": "traffic-concentration", "X3": "bonus-what-if",
    "X4": "viewing-quality", "X5": "payout-by-province", "X6": "data-freshness",
}


def file_name(name: str) -> str:
    """Q1 -> Q01-payout-input-by-category.sql; the two-digit number keeps files in query order."""
    return f"{name[0]}{int(name[1:]):02d}-{SLUG[name]}.sql"


def describe(section: str, name: str) -> str:
    start = section.index(f"**{name}.")
    text = section[start:section.index("```sql", start)]
    text = re.sub(r"\*\*|`|\$", "", text).strip()
    return re.sub(r"\s+", " ", text)


def main() -> None:
    doc = open(DOC, encoding="utf-8").read()
    section = doc[doc.index("## 5. Queries"):doc.index("## Appendix A")]
    names = re.findall(r"\*\*((?:Q|X)\d+)\.", section)
    blocks = re.findall(r"```sql\n(.*?)```", section, re.S)
    assert len(names) == len(blocks), (len(names), len(blocks))

    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    os.makedirs(out, exist_ok=True)
    for name, sql in zip(names, blocks):
        kind, step, purpose = KIND[name]
        title, _, notes = describe(section, name).removeprefix(f"{name}. ").partition(". ")
        purpose_lines = textwrap.wrap(purpose, 96)
        notes_lines = textwrap.wrap(notes, 96)
        params = sorted(set(re.findall(r"\{(\w+):([^}]+)\}", sql)))
        header = [
            f"-- {name}. {title.rstrip('.')}",
            f"-- Type:       {kind}",
            f"-- Used in:    {step}",
            f"-- Purpose:    {purpose_lines[0]}",
            *(f"--             {line}" for line in purpose_lines[1:]),
            *(f"-- {'Notes:' if k == 0 else '':<11} {line}" for k, line in enumerate(notes_lines)),
            "-- Parameters: " + (", ".join(f"{p} ({t})" for p, t in params) if params else "none"),
            "-- Source:     dw-schema.md section 5 (generated by be/scripts/extract_queries.py, do not edit by hand)",
            "",
        ]
        with open(os.path.join(out, file_name(name)), "w", encoding="utf-8") as f:
            f.write("\n".join(header) + sql)
    print(" ".join(names))


if __name__ == "__main__":
    main()
