#!/usr/bin/env bash
# End-to-end test of dw-schema-ddl.sql and the queries of dw-schema.md §5 on mock data.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
COMPOSE=(docker compose -f "$DIR/docker-compose.yml")

SEP=(--param_month_start=2026-09-01 --param_month_end=2026-09-30 --param_month_key=202609
     --param_prev_month_key=202608 --param_tau='2026-10-01 03:00:00.000' --param_snapshot_id=SNAP-202609-01
     --param_policy_id=POL-2026-09 --param_policy_version=1 --param_run_id=RUN-202609-001
     --param_creator_id=CR000001 --param_quarter_start=2026-07-01 --param_quarter_end=2026-09-30
     --param_n_min=8 --param_approver=finance.controller --param_tenure_days=90 --param_psi=0.8
     --param_baseline_month_key=202608 --param_cohort_start=2026-08-01 --param_cohort_end=2026-08-31
     --param_min_income_vnd=1000000)
AUG=(--param_month_start=2026-08-01 --param_month_end=2026-08-31 --param_tenure_days=90)

ch() { "${COMPOSE[@]}" exec -T clickhouse clickhouse-client --database dw "$@" </dev/null; }
run_file() { local file="$1"; shift; "${COMPOSE[@]}" exec -T clickhouse bash -c "clickhouse-client --database dw $(printf "%q " "$@") --multiquery < $file"; }
step() { printf '\n== %s\n' "$1"; }

failures=0
expect() {
    local name="$1" actual="$2" expected="$3"
    if [[ "$actual" == "$expected" ]]; then
        printf '  PASS  %s\n' "$name"
    else
        printf '  FAIL  %s: expected [%s], got [%s]\n' "$name" "$expected" "$actual"
        failures=$((failures + 1))
    fi
}

step "Extract queries from dw-schema.md"
python3 "$DIR/extract_queries.py"

step "Start the database"
"${COMPOSE[@]}" up -d --wait
"${COMPOSE[@]}" exec -T clickhouse clickhouse-client -q "DROP DATABASE IF EXISTS dw"
"${COMPOSE[@]}" exec -T clickhouse clickhouse-client -q "CREATE DATABASE dw"

step "Create tables and load mock data"
run_file /work/ddl.sql "${SEP[@]}" >/dev/null
echo "  tables: $(ch -q "SELECT count() FROM system.tables WHERE database = 'dw'")"
run_file /work/tmp/mock_data.sql
echo "  creators: $(ch -q "SELECT uniqExact(creator_id) FROM dim_creator")," \
     "video-days: $(ch -q "SELECT count() FROM fact_video_daily")," \
     "impressions: $(ch -q "SELECT count() FROM fact_impression_event")"

step "Payout snapshot (Q1, Q2) and audit adjustment (Q8)"
run_file /work/tmp/queries/Q1.sql "${SEP[@]}"
run_file /work/tmp/queries/Q2.sql "${SEP[@]}"
NULLS=("${SEP[@]/--param_snapshot_id=SNAP-202609-01/--param_snapshot_id=SNAP-NULLS}")
run_file /work/tmp/queries/Q1.sql "${NULLS[@]}" --join_use_nulls=1
q8_before=$(run_file /work/tmp/queries/Q8.sql "${SEP[@]}" | grep CR000001 | cut -f2)
ch -q "INSERT INTO fact_creator_category_daily VALUES ('2026-08-30', 'CR000001', 'EDU', 1, 6000, 5000, 3000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 'late-correction', now64(3), 2)"
q8_after=$(run_file /work/tmp/queries/Q8.sql "${SEP[@]}" | grep CR000001 | cut -f2)

step "Stand-in solver run, approval and export (Q11)"
run_file /work/tmp/stub_sep_run.sql
run_file /work/tmp/queries/Q11.sql "${SEP[@]}" | head -3

step "Remaining queries"
run_file /work/tmp/queries/Q12.sql "${AUG[@]}"
run_file /work/tmp/queries/Q12.sql "${SEP[@]}"
for q in Q3 Q4 Q5 Q6 Q7 Q9 Q10 Q13 Q14 Q15 X1 X2 X3 X4 X5 X6; do
    rows=$(run_file "/work/tmp/queries/$q.sql" "${SEP[@]}" | wc -l)
    printf '  %-4s ok (%s rows)\n' "$q" "$rows"
done

step "Checks"
mart="FROM mart_creator_category_month FINAL WHERE snapshot_id = 'SNAP-202609-01' AND creator_id = 'CR000001'"
expect "Q1 net views of the worked example (ENT)" "$(ch -q "SELECT net_qviews $mart AND category_code = 'ENT'")" "1985000"
expect "Q1 held views released from August (EDU)" "$(ch -q "SELECT released_qviews $mart AND category_code = 'EDU'")" "900"
expect "Q2 tier at month start uses the version valid on Sep 1" "$(ch -q "SELECT tier_at_start FROM mart_creator_month FINAL WHERE creator_id = 'CR000002'")" "T3"
expect "Q2 suspended creator" "$(ch -q "SELECT is_suspended FROM mart_creator_month FINAL WHERE creator_id = 'CR000150'")" "true"
expect "Q8 audit adjustment of the worked example" "$q8_before" "-5808"
expect "Q8 unchanged after a late view correction (fix b)" "$q8_after" "-5808"
expect "Q4 writes one row per KPI" "$(ch -q "SELECT count() FROM dss_kpi_result WHERE object_id = 'RUN-202609-001'")" "7"
expect "Q4 budget accuracy is a number" "$(ch -q "SELECT isFinite(value) FROM dss_kpi_result WHERE object_id = 'RUN-202609-001' AND kpi_name = 'budget_accuracy'")" "1"
expect "Q12 baseline has 4 segments" "$(ch -q "SELECT count() FROM mart_segment_month FINAL WHERE month_key = 202608 AND tenure_threshold_days = 90")" "4"
expect "Q14 reports 4 segments with delivered traffic (fixes c, d)" "$(run_file /work/tmp/queries/Q14.sql "${SEP[@]}" | awk -F'\t' '$3 > 0' | wc -l)" "4"
expect "No impression with an empty creator in core (fix a)" "$(ch -q "SELECT count() FROM fact_impression_event WHERE creator_id = ''")" "0"
expect "DQ_NO_CREATOR warns about the waiting event" "$(ch -q "SELECT status FROM mart_dq_result WHERE check_id = 'DQ_NO_CREATOR'")" "WARN"
expect "DQ_VIEW_IDENTITY passes" "$(ch -q "SELECT status FROM mart_dq_result WHERE check_id = 'DQ_VIEW_IDENTITY'")" "PASS"
expect "DQ_UNMAPPED passes" "$(ch -q "SELECT status FROM mart_dq_result WHERE check_id = 'DQ_UNMAPPED'")" "PASS"
expect "DQ_ONE_APPROVAL passes" "$(ch -q "SELECT status FROM mart_dq_result WHERE check_id = 'DQ_ONE_APPROVAL'")" "PASS"
expect "Q1 held views do not depend on join_use_nulls (fix h)" "$(ch -q "SELECT sumIf(held_qviews, snapshot_id = 'SNAP-NULLS') = sumIf(held_qviews, snapshot_id = 'SNAP-202609-01') AND sumIf(held_qviews, snapshot_id = 'SNAP-NULLS') > 0 FROM mart_creator_category_month FINAL")" "1"
expect "Same-time audit revisions: highest revision wins (fix k)" "$(ch -q "SELECT flagged_days FROM mart_creator_month FINAL WHERE creator_id = 'CR000004'")" "1"
expect "Finance table partitioned by month (fix f)" "$(ch -q "SELECT partition_key FROM system.tables WHERE database = 'dw' AND name = 'fact_finance_payout_month'")" "month_key"
expect "No audit adjustment column in mart_creator_month (fix i)" "$(ch -q "SELECT count() FROM system.columns WHERE database = 'dw' AND table = 'mart_creator_month' AND name = 'audit_adjustment_vnd'")" "0"
expect "DQ_RUN_DUPLICATE passes (fix j)" "$(ch -q "SELECT status FROM mart_dq_result WHERE check_id = 'DQ_RUN_DUPLICATE'")" "PASS"
expect "Personal data only in dim_creator_pii (fix e)" "$(ch -q "SELECT count() FROM system.columns WHERE database = 'dw' AND table = 'dim_creator' AND name IN ('display_name', 'gender', 'birth_year')")" "0"

printf '\n%s\n' "$([[ $failures -eq 0 ]] && echo "ALL CHECKS PASSED" || echo "$failures CHECK(S) FAILED")"
echo "Stop the database with: docker compose -f $DIR/docker-compose.yml down"
exit "$failures"
