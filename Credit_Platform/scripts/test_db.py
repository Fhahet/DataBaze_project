#!/usr/bin/env python3
"""Проверки функций, триггеров и DCL; результаты сохраняются в docs/test_results.json."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
HOST = os.getenv("PGHOST", "localhost")
PORT = int(os.getenv("PGPORT", "5432"))
DB = os.getenv("PGDATABASE", "lending_club")
USER = os.getenv("PGUSER", "postgres")
PASSWORD = os.getenv("PGPASSWORD", "postgres")


def connect(autocommit: bool = True) -> psycopg.Connection:
    return psycopg.connect(
        host=HOST, port=PORT, dbname=DB, user=USER, password=PASSWORD,
        autocommit=autocommit,
    )


def try_query(conn: psycopg.Connection, sql: str, params=None):
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.description else []
        return {"ok": True, "result": rows}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc).splitlines()[0]}


def main() -> int:
    results: dict = {}

    # --- 1. Функция риска: сравнение с витриной ---
    conn = connect()
    try:
        risk_examples = []
        for level in ("HIGH", "MEDIUM", "LOW"):
            row = conn.execute(
                "SELECT borrower_id FROM mv_borrower_risk_profile "
                "WHERE risk_level = %s ORDER BY borrower_id LIMIT 1",
                (level,),
            ).fetchone()
            if row:
                bid = row[0]
                risk_examples.append({
                    "borrower_id": bid,
                    "matview_level": level,
                    "function_level": conn.execute(
                        "SELECT fn_risk_level(%s)", (bid,)
                    ).fetchone()[0],
                })
        results["fn_risk_level"] = risk_examples
    finally:
        conn.close()

    # --- 2. Триггер лимита 50%: ошибочный UPDATE под risk_manager ---
    conn = connect(autocommit=False)
    try:
        conn.execute("SET ROLE risk_manager")
        row = conn.execute(
            "SELECT l.loan_id, b.annual_income "
            "FROM loans l JOIN borrowers b USING (borrower_id) "
            "WHERE b.annual_income BETWEEN 30000 AND 80000 "
            "ORDER BY l.loan_id LIMIT 1"
        ).fetchone()
        loan_id, income = row
        bad_amount = (income * Decimal("0.6")).quantize(income)
        try:
            conn.execute(
                "UPDATE loans SET funded_amount = %s WHERE loan_id = %s",
                (bad_amount, loan_id),
            )
            limit_trigger = {"ok": True, "loan_id": loan_id, "income": str(income)}
        except Exception as exc:  # noqa: BLE001
            limit_trigger = {
                "ok": False,
                "loan_id": loan_id,
                "income": str(income),
                "attempted_amount": str(bad_amount),
                "error": str(exc).splitlines()[0],
            }
        conn.rollback()
        results["limit_trigger"] = limit_trigger
    finally:
        conn.close()

    # --- 3. Аудит: UPDATE loan_applications под credit_operator ---
    conn = connect(autocommit=False)
    try:
        app_id = conn.execute(
            "SELECT application_id FROM loan_applications ORDER BY application_id DESC LIMIT 1"
        ).fetchone()[0]
        conn.execute("SET ROLE credit_operator")
        conn.execute(
            "UPDATE loan_applications SET decision = 'APPROVED' "
            "WHERE application_id = %s",
            (app_id,),
        )
        # Возвращаемся к суперпользователю только для чтения журнала.
        conn.execute("RESET ROLE")
        row = conn.execute(
            "SELECT audit_id, db_user, table_name, operation, record_pk, "
            "       old_data IS NOT NULL, new_data IS NOT NULL "
            "FROM audit_log WHERE table_name = 'loan_applications' "
            "ORDER BY audit_id DESC LIMIT 1"
        ).fetchone()
        results["audit_trigger"] = {
            "application_id": app_id,
            "audit_row": {
                "audit_id": row[0],
                "db_user": row[1],
                "table_name": row[2],
                "operation": row[3],
                "record_pk": row[4],
                "has_old_data": row[5],
                "has_new_data": row[6],
            } if row else None,
        }
        conn.rollback()
    finally:
        conn.close()

    # --- 4. Ролевые запреты / разрешения ---
    role_tests = {
        "credit_analyst": [
            ("SELECT count(*) FROM borrowers", False),
            ("SELECT count(*) FROM v_borrowers_masked", True),
            ("SELECT count(*) FROM v_risk_summary", True),
            ("SELECT count(*) FROM mv_borrower_risk_profile", False),
            ("SELECT fn_risk_level(68355089)", True),
        ],
        "credit_operator": [
            ("SELECT count(*) FROM borrowers", True),
            ("DELETE FROM loan_applications WHERE application_id = 68355089", False),
            ("SELECT count(*) FROM audit_log", False),
        ],
        "risk_manager": [
            ("SELECT count(*) FROM loans", True),
            ("DELETE FROM loans WHERE loan_id = 68355089", False),
            ("SELECT count(*) FROM audit_log", False),
        ],
        "credit_committee": [
            ("SELECT count(*) FROM loans", True),
            ("UPDATE loans SET status_code = 'CURRENT' WHERE loan_id = 68355089", False),
        ],
        "auditor": [
            ("SELECT count(*) FROM borrowers", False),
            ("SELECT count(*) FROM audit_log", True),
            ("UPDATE audit_log SET new_data = '{}' WHERE audit_id = 1", False),
        ],
        "db_admin": [
            ("SELECT count(*) FROM borrowers", True),
        ],
    }
    results["roles"] = {}
    for role, tests in role_tests.items():
        conn = connect(autocommit=True)
        try:
            conn.execute(f'SET ROLE "{role}"')
            role_results = []
            for sql, expected_ok in tests:
                res = try_query(conn, sql)
                role_results.append({
                    "sql": sql,
                    "expected_ok": expected_ok,
                    "actual_ok": res["ok"],
                    "error": res.get("error"),
                    "result": res.get("result"),
                })
            results["roles"][role] = role_results
        finally:
            conn.close()

    out = ROOT / "docs" / "test_results.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print("saved", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
