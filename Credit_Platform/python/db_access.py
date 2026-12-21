#!/usr/bin/env python3
"""
Python-доступ к БД проекта «База данных кредитной платформы».

Возможности:
  query-borrower  — параметризованный SELECT по borrower_id
  apply-payment   — UPDATE в транзакции с откатом при ошибке
  export-mv       — выгрузка MATERIALIZED VIEW в pandas DataFrame и CSV
  batch           — batch-загрузка справочных тестовых заявок через staging
  quality         — проверки качества данных (строки, NULL, дубли, служебные строки)

Примеры:
  python python/db_access.py query-borrower 68355089 --port 55432
  python python/db_access.py query-borrower 68355089 --port 55432 --role credit_analyst
  python python/db_access.py apply-payment 68355089 100.00 --port 55432
  python python/db_access.py export-mv --port 55432 --limit 10000
  python python/db_access.py batch --port 55432
  python python/db_access.py quality --port 55432

Пароль и параметры подключения берутся из PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD
или из аргументов командной строки. В репозитории пароли не хранятся.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Sequence

import pandas as pd
import psycopg

ROOT = Path(__file__).resolve().parents[1]

ROLE_NAMES = {
    "credit_analyst",
    "credit_operator",
    "risk_manager",
    "credit_committee",
    "auditor",
    "db_admin",
}

BORROWER_COLS = [
    "borrower_id", "first_name", "last_name", "birth_date", "passport_no",
    "phone", "email", "addr_state", "zip_code", "home_ownership",
    "annual_income", "employment_title", "employment_length", "verification_status",
]
APPLICATION_COLS = [
    "application_id", "borrower_id", "assigned_officer_id", "requested_amount",
    "requested_term_months", "purpose_code", "application_type", "application_date",
    "decision", "decision_date",
]


def add_connection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", default=os.getenv("PGHOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PGPORT", "5432")))
    parser.add_argument("--dbname", default=os.getenv("PGDATABASE", "lending_club"))
    parser.add_argument("--user", default=os.getenv("PGUSER", "postgres"))
    parser.add_argument("--password", default=os.getenv("PGPASSWORD", "postgres"))
    parser.add_argument(
        "--role",
        choices=sorted(ROLE_NAMES),
        help="после подключения выполнить SET ROLE (нужно для демонстрации DCL)",
    )


def connect(args: argparse.Namespace) -> psycopg.Connection:
    conn = psycopg.connect(
        host=args.host,
        port=args.port,
        dbname=args.dbname,
        user=args.user,
        password=args.password,
        autocommit=True,
    )
    if getattr(args, "role", None):
        # Значение проверено choices argparse; SET ROLE нельзя параметризовать.
        conn.execute(f'SET ROLE "{args.role}"')
    return conn


def fetch_dataframe(
    conn: psycopg.Connection,
    query: str,
    params: Sequence | None = None,
    *,
    limit: int | None = None,
    chunksize: int = 100_000,
) -> pd.DataFrame:
    """Выполняет SELECT и собирает результат в pandas DataFrame по частям."""
    if limit:
        query = query.rstrip().rstrip(";") + " LIMIT %s"
        params = tuple(params or ()) + (limit,)

    with conn.cursor() as cur:
        cur.execute(query, params)
        columns = [desc.name for desc in cur.description]
        frames: list[pd.DataFrame] = []
        while True:
            rows = cur.fetchmany(chunksize)
            if not rows:
                break
            frames.append(pd.DataFrame(rows, columns=columns))
    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def masked_borrower_query() -> str:
    return """
        SELECT
            b.borrower_id,
            b.first_name_masked,
            b.last_name_masked,
            b.age_years,
            b.addr_state,
            b.zip_code,
            b.home_ownership,
            b.income_band,
            b.verification_status,
            fn_risk_level(b.borrower_id) AS risk_level,
            p.loan_id,
            p.status_code,
            p.funded_amount,
            p.interest_rate,
            p.issue_date,
            p.outstanding_principal,
            p.total_interest_received
        FROM v_borrowers_masked b
        LEFT JOIN v_loan_portfolio_anonymized p USING (borrower_id)
        WHERE b.borrower_id = %s
    """


def full_borrower_query() -> str:
    return """
        SELECT
            b.borrower_id,
            b.first_name,
            b.last_name,
            b.addr_state,
            b.annual_income,
            cp.fico_low,
            cp.fico_high,
            cp.dti,
            cp.delinq_2yrs,
            cp.revolving_util,
            fn_risk_level(b.borrower_id) AS risk_level,
            l.loan_id,
            l.status_code,
            l.funded_amount,
            l.interest_rate,
            l.term_months,
            l.issue_date,
            s.outstanding_principal,
            s.total_interest_received,
            s.total_payment
        FROM borrowers b
        LEFT JOIN credit_profiles cp USING (borrower_id)
        LEFT JOIN loans l USING (borrower_id)
        LEFT JOIN loan_servicing s USING (loan_id)
        WHERE b.borrower_id = %s
    """


def cmd_query_borrower(args: argparse.Namespace) -> int:
    conn = connect(args)
    try:
        # Для ролей без доступа к исходным ПДн-таблицам используется обезличенное представление.
        masked = args.role in {"credit_analyst", "auditor"}
        query = masked_borrower_query() if masked else full_borrower_query()
        with conn.cursor() as cur:
            cur.execute(query, (args.borrower_id,))
            rows = cur.fetchall()
            columns = [d.name for d in cur.description]
        if not rows:
            print(f"Заёмщик borrower_id={args.borrower_id} не найден.")
            return 1
        data = [dict(zip(columns, row)) for row in rows]
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        conn.close()


def cmd_apply_payment(args: argparse.Namespace) -> int:
    """Платёж по основному долгу: UPDATE в транзакции, rollback при ошибке.

    Демонстрация отката: сумма больше outstanding_principal (или <= 0)
    приводит к ValueError, транзакция откатывается, данные не меняются.
    """
    conn = connect(args)
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT outstanding_principal FROM loan_servicing "
                    "WHERE loan_id = %s FOR UPDATE",
                    (args.loan_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise LookupError(f"Кредит loan_id={args.loan_id} не найден")
                outstanding = row[0]
                amount = Decimal(str(args.amount))
                if amount <= 0:
                    raise ValueError("Сумма платежа должна быть положительной")
                if amount > outstanding:
                    raise ValueError(
                        f"Сумма платежа {amount} превышает остаток {outstanding}"
                    )
                new_outstanding = outstanding - amount
                cur.execute(
                    """
                    UPDATE loan_servicing
                       SET outstanding_principal = %s,
                           total_payment = total_payment + %s,
                           total_principal_received = total_principal_received + %s,
                           last_payment_date = CURRENT_DATE,
                           last_payment_amount = %s
                     WHERE loan_id = %s
                    """,
                    (new_outstanding, amount, amount, amount, args.loan_id),
                )
        print(
            f"Платёж {amount} по loan_id={args.loan_id}: "
            f"остаток {outstanding} -> {new_outstanding}"
        )
        return 0
    except Exception as exc:
        # Контекст conn.transaction() уже выполнил ROLLBACK.
        print(f"ОШИБКА, транзакция откатана: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def cmd_export_mv(args: argparse.Namespace) -> int:
    conn = connect(args)
    try:
        df = fetch_dataframe(
            conn,
            "SELECT * FROM mv_borrower_risk_profile ORDER BY borrower_id",
            limit=args.limit,
        )
        out = Path(args.out)
        if not out.is_absolute():
            out = ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out, index=False)
        print(f"Выгружено строк: {len(df)}")
        print(f"Колонок: {len(df.columns)}")
        print(f"CSV: {out}")
        print("Размер DataFrame, МБ: %.2f" % (df.memory_usage(deep=True).sum() / 1024**2))
        return 0
    finally:
        conn.close()


def _copy_into_staging(conn: psycopg.Connection, table: str, frame: pd.DataFrame, columns: list[str]) -> None:
    """Пакетная загрузка небольшого DataFrame во временную таблицу."""
    if frame.empty:
        return
    placeholders = ", ".join(["%s"] * len(columns))
    col_sql = ", ".join(columns)
    values = [
        tuple(None if pd.isna(v) else v for v in row)
        for row in frame[columns].itertuples(index=False, name=None)
    ]
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {table} ({col_sql}) VALUES ({placeholders})",
            values,
        )


def cmd_batch(args: argparse.Namespace) -> int:
    """Паттерн staging -> target с идемпотентным upsert.

    Загружает два CSV во временные staging-таблицы, затем одним
    транзакционным INSERT ... ON CONFLICT DO UPDATE переносит данные
    в borrowers и loan_applications. Повторный запуск идемпотентен.
    """
    borrowers_path = Path(args.borrowers_csv)
    applications_path = Path(args.applications_csv)
    for p in (borrowers_path, applications_path):
        if not p.is_absolute():
            p = ROOT / p
        if not p.exists():
            print(f"ОШИБКА: файл не найден: {p}", file=sys.stderr)
            return 2

    borrowers = pd.read_csv(borrowers_path if borrowers_path.is_absolute() else ROOT / borrowers_path)
    applications = pd.read_csv(
        applications_path if applications_path.is_absolute() else ROOT / applications_path
    )
    missing_b = [c for c in BORROWER_COLS if c not in borrowers.columns]
    missing_a = [c for c in APPLICATION_COLS if c not in applications.columns]
    if missing_b or missing_a:
        print(f"ОШИБКА: не хватает столбцов: borrowers={missing_b}, applications={missing_a}",
              file=sys.stderr)
        return 3

    conn = connect(args)
    try:
        with conn.transaction():
            conn.execute(
                "CREATE TEMP TABLE stg_batch_borrowers "
                "(LIKE borrowers INCLUDING DEFAULTS) ON COMMIT DROP"
            )
            conn.execute(
                "CREATE TEMP TABLE stg_batch_applications "
                "(LIKE loan_applications INCLUDING DEFAULTS) ON COMMIT DROP"
            )
            _copy_into_staging(conn, "stg_batch_borrowers", borrowers, BORROWER_COLS)
            _copy_into_staging(conn, "stg_batch_applications", applications, APPLICATION_COLS)

            b_cols = ", ".join(BORROWER_COLS)
            b_updates = ", ".join(
                f"{c} = EXCLUDED.{c}" for c in BORROWER_COLS if c != "borrower_id"
            )
            cur_b = conn.execute(
                f"""
                INSERT INTO borrowers ({b_cols})
                SELECT {b_cols} FROM stg_batch_borrowers
                ON CONFLICT (borrower_id) DO UPDATE SET {b_updates}
                """
            )

            a_cols = ", ".join(APPLICATION_COLS)
            a_updates = ", ".join(
                f"{c} = EXCLUDED.{c}" for c in APPLICATION_COLS if c != "application_id"
            )
            cur_a = conn.execute(
                f"""
                INSERT INTO loan_applications ({a_cols})
                SELECT {a_cols} FROM stg_batch_applications
                ON CONFLICT (application_id) DO UPDATE SET {a_updates}
                """
            )
        print(f"Batch-загрузка завершена: borrowers={cur_b.rowcount}, "
              f"loan_applications={cur_a.rowcount}")
        return 0
    except Exception as exc:
        print(f"ОШИБКА batch-загрузки, транзакция откатана: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def cmd_quality(args: argparse.Namespace) -> int:
    conn = connect(args)
    try:
        print("=== Количество строк ===")
        tables = [
            "employees", "borrowers", "credit_profiles", "loan_applications",
            "loans", "loan_servicing", "collaterals", "guarantors",
            "audit_log", "mv_borrower_risk_profile",
        ]
        for table in tables:
            cnt = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            print(f"{table:32s} {cnt:>12,d}")

        print("\n=== Пропуски (NULL) в ключевых полях ===")
        nullable = [
            ("borrowers", "annual_income"),
            ("borrowers", "zip_code"),
            ("borrowers", "employment_title"),
            ("borrowers", "employment_length"),
            ("credit_profiles", "dti"),
            ("credit_profiles", "revolving_util"),
            ("credit_profiles", "delinq_2yrs"),
            ("credit_profiles", "inquiries_6m"),
            ("credit_profiles", "open_accounts"),
            ("credit_profiles", "public_records"),
            ("credit_profiles", "total_accounts"),
            ("credit_profiles", "earliest_credit_line"),
            ("loans", "listing_title"),
            ("loan_servicing", "last_payment_date"),
            ("loan_servicing", "next_payment_date"),
            ("loan_servicing", "last_payment_amount"),
        ]
        for table, col in nullable:
            cnt = conn.execute(
                f"SELECT count(*) FROM {table} WHERE {col} IS NULL"
            ).fetchone()[0]
            total = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            share = (100.0 * cnt / total) if total else 0.0
            print(f"{table}.{col:24s} {cnt:>12,d} ({share:6.2f}%)")

        print("\n=== Дубли по ключевым полям (должно быть 0) ===")
        duplicate_checks = [
            ("borrowers.passport_no", "SELECT count(*) FROM (SELECT passport_no FROM borrowers GROUP BY 1 HAVING count(*) > 1) t"),
            ("borrowers.email", "SELECT count(*) FROM (SELECT email FROM borrowers GROUP BY 1 HAVING count(*) > 1) t"),
            ("loans.application_id", "SELECT count(*) FROM (SELECT application_id FROM loans GROUP BY 1 HAVING count(*) > 1) t"),
            ("loan_servicing.loan_id", "SELECT count(*) FROM (SELECT loan_id FROM loan_servicing GROUP BY 1 HAVING count(*) > 1) t"),
            ("collaterals(loan_id, type)", "SELECT count(*) FROM (SELECT loan_id, collateral_type_id FROM collaterals GROUP BY 1,2 HAVING count(*) > 1) t"),
            ("guarantors.passport_no", "SELECT count(*) FROM (SELECT passport_no FROM guarantors GROUP BY 1 HAVING count(*) > 1) t"),
        ]
        for label, query in duplicate_checks:
            cnt = conn.execute(query).fetchone()[0]
            print(f"{label:32s} {cnt}")

        print("\n=== Контрольные проверки ===")
        checks = [
            ("Строки вне кредитной политики (POLICY_FP/POLICY_CO)",
             "SELECT count(*) FROM loans WHERE status_code IN ('POLICY_FP','POLICY_CO')"),
            ("Кредиты за пределами 2007–2018",
             "SELECT count(*) FROM loans WHERE issue_date < DATE '2007-01-01' OR issue_date > DATE '2018-12-31'"),
            ("Заёмщики с income NULL или 0",
             "SELECT count(*) FROM borrowers WHERE annual_income IS NULL OR annual_income = 0"),
            ("Кредиты, нарушающие правило 50% дохода (исторические)",
             "SELECT count(*) FROM loans l JOIN borrowers b USING (borrower_id) "
             "WHERE b.annual_income IS NULL OR b.annual_income <= 0 OR l.funded_amount > b.annual_income * 0.5"),
            ("Залоги с покрытием < 80% (по обеспеченным кредитам)",
             "SELECT count(*) FROM (SELECT c.loan_id, SUM(c.estimated_value) v FROM collaterals c GROUP BY 1) x "
             "JOIN loans l USING (loan_id) WHERE x.v < 0.8 * l.funded_amount"),
        ]
        for label, query in checks:
            cnt = conn.execute(query).fetchone()[0]
            print(f"{label:60s} {cnt:>12,d}")
        return 0
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Python-доступ к БД кредитной платформы")
    sub = parser.add_subparsers(dest="command", required=True)

    p_q = sub.add_parser("query-borrower", help="параметризованный SELECT по borrower_id")
    add_connection_args(p_q)
    p_q.add_argument("borrower_id", type=int)
    p_q.set_defaults(func=cmd_query_borrower)

    p_pay = sub.add_parser("apply-payment", help="платёж в транзакции с откатом при ошибке")
    add_connection_args(p_pay)
    p_pay.add_argument("loan_id", type=int)
    p_pay.add_argument("amount", type=float)
    p_pay.set_defaults(func=cmd_apply_payment)

    p_exp = sub.add_parser("export-mv", help="выгрузить материализованное представление в pandas/CSV")
    add_connection_args(p_exp)
    p_exp.add_argument("--out", default="exports/mv_borrower_risk_profile.csv")
    p_exp.add_argument("--limit", type=int, default=0, help="0 — выгрузить все строки")
    p_exp.set_defaults(func=cmd_export_mv)

    p_batch = sub.add_parser("batch", help="batch-загрузка через staging и upsert")
    add_connection_args(p_batch)
    p_batch.add_argument("--borrowers-csv", default="data/batch/borrowers.csv")
    p_batch.add_argument("--applications-csv", default="data/batch/applications.csv")
    p_batch.set_defaults(func=cmd_batch)

    p_qc = sub.add_parser("quality", help="проверки качества данных")
    add_connection_args(p_qc)
    p_qc.set_defaults(func=cmd_quality)

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return args.func(args)
    except psycopg.Error as exc:
        print(f"ОШИБКА PostgreSQL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
