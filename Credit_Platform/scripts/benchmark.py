#!/usr/bin/env python3
"""
EXPLAIN (ANALYZE, BUFFERS) для аналитических запросов до/после индексов.

Фаза before: удаляет индексы из блока INDEXES в sql/schema.sql и снимает планы.
Фаза after:  воссоздаёт эти индексы и снимает планы снова.

Результаты сохраняются в docs/explain_before.json и docs/explain_after.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "sql" / "schema.sql"


QUERIES = {
    "q1_top5_profit": (
        "Q1. ТОП-5 заёмщиков по чистой прибыли за 2018 год + непогашенный долг",
        """
        WITH loan_result AS (
            SELECT
                l.loan_id, l.borrower_id, l.funded_amount, l.status_code,
                s.outstanding_principal, s.total_principal_received,
                (
                    s.total_interest_received + s.total_late_fees + s.recoveries
                    - s.collection_recovery_fee
                    - CASE
                          WHEN l.status_code IN ('CHARGED_OFF', 'POLICY_CO', 'DEFAULT')
                              THEN GREATEST(l.funded_amount - s.total_principal_received, 0)
                          ELSE 0
                      END
                ) AS net_profit
            FROM loans l
            JOIN loan_servicing s USING (loan_id)
            WHERE l.issue_date >= DATE '2018-01-01'
              AND l.issue_date <  DATE '2019-01-01'
        ),
        borrower_result AS (
            SELECT borrower_id, SUM(net_profit) AS net_profit,
                   SUM(outstanding_principal) AS total_outstanding
            FROM loan_result
            GROUP BY borrower_id
        )
        SELECT b.borrower_id, b.addr_state,
               round(br.net_profit, 2) AS net_profit,
               round(br.total_outstanding, 2) AS total_outstanding
        FROM borrower_result br
        JOIN borrowers b USING (borrower_id)
        ORDER BY br.net_profit DESC
        LIMIT 5
        """,
    ),
    "q2_collateral": (
        "Q2. Кредиты, где залог меньше 80% суммы кредита",
        """
        SELECT
            l.loan_id, l.borrower_id, l.funded_amount,
            cs.collateral_value,
            round(100.0 * cs.collateral_value / NULLIF(l.funded_amount, 0), 2) AS coverage_pct,
            round(l.funded_amount - cs.collateral_value, 2) AS collateral_gap
        FROM loans l
        JOIN (
            SELECT loan_id, SUM(estimated_value) AS collateral_value
            FROM collaterals
            GROUP BY loan_id
        ) cs USING (loan_id)
        WHERE cs.collateral_value < 0.8 * l.funded_amount
        ORDER BY collateral_gap DESC
        """,
    ),
    "q3_portfolio": (
        "Q3. Портфель по целям, рейтингам и статусам за 2017–2018",
        """
        SELECT
            p.purpose_name, g.grade, l.status_code,
            count(*) AS loans_count,
            round(sum(l.funded_amount), 2) AS funded_total,
            round(avg(l.interest_rate), 2) AS avg_rate,
            round(sum(s.outstanding_principal), 2) AS outstanding_total
        FROM loans l
        JOIN loan_applications la USING (application_id)
        JOIN loan_purposes p USING (purpose_code)
        JOIN loan_grade_rates g ON g.sub_grade = l.sub_grade
        JOIN loan_servicing s USING (loan_id)
        WHERE l.issue_date >= DATE '2017-01-01'
          AND l.issue_date <  DATE '2019-01-01'
        GROUP BY p.purpose_name, g.grade, l.status_code
        ORDER BY funded_total DESC
        """,
    ),
    "q4_top_states": (
        "Q4. ТОП-3 заёмщика в каждом штате по валовому доходу (оконные функции)",
        """
        WITH borrower_income AS (
            SELECT
                l.borrower_id, b.addr_state,
                SUM(s.total_interest_received + s.total_late_fees + s.recoveries) AS gross_income,
                SUM(s.outstanding_principal) AS outstanding
            FROM loans l
            JOIN borrowers b USING (borrower_id)
            JOIN loan_servicing s USING (loan_id)
            WHERE l.issue_date >= DATE '2017-01-01'
              AND l.issue_date <  DATE '2019-01-01'
            GROUP BY l.borrower_id, b.addr_state
        ),
        ranked AS (
            SELECT borrower_id, addr_state,
                   round(gross_income, 2) AS gross_income,
                   round(outstanding, 2) AS outstanding,
                   RANK() OVER (PARTITION BY addr_state ORDER BY gross_income DESC) AS rn
            FROM borrower_income
        )
        SELECT * FROM ranked WHERE rn <= 3 ORDER BY addr_state, rn
        """,
    ),
    "q7_fts": (
        "Q7. Полнотекстовый поиск 'small & business' (GIN)",
        """
        SELECT l.loan_id, l.listing_title, l.funded_amount, l.status_code, b.addr_state
        FROM loans l
        JOIN borrowers b USING (borrower_id)
        WHERE to_tsvector('english', coalesce(l.listing_title, ''))
              @@ to_tsquery('english', 'small & business')
        ORDER BY l.funded_amount DESC
        LIMIT 50
        """,
    ),
    "q8_monthly": (
        "Q8. Помесячная динамика выдач (оконные функции LAG)",
        """
        WITH monthly AS (
            SELECT date_trunc('month', issue_date)::date AS month,
                   count(*) AS loans_count,
                   sum(funded_amount) AS funded_total
            FROM loans
            GROUP BY 1
        )
        SELECT month, loans_count, round(funded_total, 2) AS funded_total,
               LAG(loans_count) OVER (ORDER BY month) AS prev_month_loans,
               round(100.0 * (loans_count - LAG(loans_count) OVER (ORDER BY month))
                     / NULLIF(LAG(loans_count) OVER (ORDER BY month), 0), 2) AS growth_pct
        FROM monthly
        ORDER BY month
        """,
    ),
    "q9_charged_off": (
        "Q9. Списанные кредиты D3–D5: суммы и возвраты",
        """
        SELECT
            l.sub_grade,
            count(*) AS loans_count,
            round(sum(l.funded_amount), 2) AS funded_total,
            round(sum(GREATEST(l.funded_amount - s.total_principal_received, 0)), 2) AS principal_loss,
            round(sum(s.recoveries), 2) AS recoveries_total
        FROM loans l
        JOIN loan_servicing s USING (loan_id)
        WHERE l.status_code = 'CHARGED_OFF'
          AND l.sub_grade IN ('D3', 'D4', 'D5')
        GROUP BY l.sub_grade
        ORDER BY l.sub_grade
        """,
    ),
}


def extract_index_statements() -> list[str]:
    text = SCHEMA.read_text(encoding="utf-8")
    m = re.search(
        r"-- >>> INDEXES BEGIN.*?\n(.*?)-- <<< INDEXES END",
        text,
        flags=re.S,
    )
    if not m:
        raise RuntimeError("Не найден блок INDEXES в schema.sql")
    block = m.group(1)
    # Убираем комментарии -- ..., чтобы каждый фрагмент начинался с CREATE INDEX.
    cleaned_lines = [
        line for line in block.splitlines() if not line.strip().startswith("--")
    ]
    cleaned = "\n".join(cleaned_lines)
    stmts: list[str] = []
    for part in cleaned.split(";"):
        part = part.strip()
        if part.upper().startswith("CREATE INDEX"):
            stmts.append(part + ";")
    return stmts


def index_names(statements: list[str]) -> list[str]:
    names = []
    for stmt in statements:
        mm = re.search(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+([A-Za-z0-9_]+)", stmt, re.I)
        if mm:
            names.append(mm.group(1))
    return names


def drop_indexes(conn: psycopg.Connection, names: list[str]) -> None:
    for name in names:
        conn.execute(f'DROP INDEX IF EXISTS "{name}"')


def create_indexes(conn: psycopg.Connection, statements: list[str]) -> None:
    for stmt in statements:
        conn.execute(stmt)


def explain_one(conn: psycopg.Connection, sql: str) -> dict:
    conn.execute("SET plan_cache_mode = force_custom_plan")
    conn.execute("DISCARD PLANS")
    with conn.cursor() as cur:
        cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
        plan = cur.fetchone()[0]
    if isinstance(plan, str):
        plan = json.loads(plan)
    top = plan[0]
    plan_node = top["Plan"]

    scan_types: list[str] = []

    def walk(node: dict) -> None:
        nt = node.get("Node Type", "")
        if "Scan" in nt and nt not in scan_types:
            scan_types.append(nt)
        for child in node.get("Plans", []):
            walk(child)

    walk(plan_node)

    def top_scan(node: dict) -> str:
        # Ищем первый по дереву узел сканирования / агрегата для краткого описания.
        nt = node.get("Node Type", "")
        if "Scan" in nt:
            return nt
        for child in node.get("Plans", []):
            t = top_scan(child)
            if t:
                return t
        return nt

    return {
        "planning_time_ms": top.get("Planning Time"),
        "execution_time_ms": top.get("Execution Time"),
        "top_node": plan_node.get("Node Type"),
        "scan_node": top_scan(plan_node),
        "scan_types": scan_types,
        "shared_hit_blocks": plan_node.get("Shared Hit Blocks"),
        "shared_read_blocks": plan_node.get("Shared Read Blocks"),
        "actual_rows": plan_node.get("Actual Rows"),
        "plan": plan_node,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--phase", choices=["before", "after"], required=True)
    p.add_argument("--host", default=os.getenv("PGHOST", "localhost"))
    p.add_argument("--port", type=int, default=int(os.getenv("PGPORT", "5432")))
    p.add_argument("--dbname", default=os.getenv("PGDATABASE", "lending_club"))
    p.add_argument("--user", default=os.getenv("PGUSER", "postgres"))
    p.add_argument("--password", default=os.getenv("PGPASSWORD", "postgres"))
    args = p.parse_args()

    statements = extract_index_statements()
    names = index_names(statements)

    conn = psycopg.connect(
        host=args.host, port=args.port, dbname=args.dbname,
        user=args.user, password=args.password, autocommit=True,
    )
    try:
        if args.phase == "before":
            drop_indexes(conn, names)
        else:
            # На случай прерванного before-запуска: удаляем существующие, создаём заново.
            drop_indexes(conn, names)
            create_indexes(conn, statements)

        results = []
        for qid, (title, sql) in QUERIES.items():
            print(f"[{args.phase}] {qid} ...", flush=True)
            res = explain_one(conn, sql)
            res.update({"id": qid, "title": title})
            results.append(res)
            print(
                f"  exec={res['execution_time_ms']:.1f} ms, "
                f"top={res['top_node']}, scans={res['scan_types']}",
                flush=True,
            )

        out = ROOT / "docs" / f"explain_{args.phase}.json"
        out.write_text(
            json.dumps({"phase": args.phase, "queries": results}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print("saved", out)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
