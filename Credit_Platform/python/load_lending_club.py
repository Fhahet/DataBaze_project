#!/usr/bin/env python3
"""
Загрузка датасета Lending Club в нормализованную БД проекта.

Что делает скрипт:
  1. Читает accepted_2007_to_2018Q4.csv по частям (chunksize), чтобы не держать
     весь файл в памяти.
  2. Отбрасывает 33 служебные строки с нечисловым id (итоги policy code).
  3. Загружает отобранные столбцы во временную UNLOGGED-таблицу stg_loans
     через COPY (паттерн staging -> target).
  4. Одной транзакцией раскладывает staging по нормализованным таблицам.
  5. Догружает синтетические Project-расширения: залоги, поручителей,
     сотрудников-кредитных специалистов (последние заданы в seed.sql),
     а также ПДн заёмщиков (ФИО, паспорт, телефон, email, дата рождения).
  6. Выполняет ANALYZE и печатает контрольные суммы.

Перед запуском должны быть выполнены sql/schema.sql и sql/seed.sql.
Скрипт идемпотентен: целевые таблицы очищаются, данные загружаются заново.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import pandas as pd
import psycopg

# Рабочий набор столбцов. member_id не включён: в фактическом файле он пуст на 100%.
COLS = [
    "id",
    "loan_amnt",
    "funded_amnt",
    "funded_amnt_inv",
    "term",
    "int_rate",
    "installment",
    "sub_grade",
    "emp_title",
    "emp_length",
    "home_ownership",
    "annual_inc",
    "verification_status",
    "issue_d",
    "loan_status",
    "purpose",
    "title",
    "zip_code",
    "addr_state",
    "dti",
    "delinq_2yrs",
    "earliest_cr_line",
    "fico_range_low",
    "fico_range_high",
    "inq_last_6mths",
    "open_acc",
    "pub_rec",
    "revol_bal",
    "revol_util",
    "total_acc",
    "out_prncp",
    "total_pymnt",
    "total_rec_prncp",
    "total_rec_int",
    "total_rec_late_fee",
    "recoveries",
    "collection_recovery_fee",
    "last_pymnt_d",
    "last_pymnt_amnt",
    "application_type",
    "next_pymnt_d",
]

STAGING_COLUMNS = ", ".join(COLS)
TARGET_TABLES = [
    "audit_log",
    "guarantors",
    "collaterals",
    "loan_servicing",
    "loans",
    "loan_applications",
    "credit_profiles",
    "borrowers",
]

# Synthetic arrays (English names for US-style dataset; all values are fictional).
FIRST_NAMES = [
    "Alex", "Maria", "James", "Emily", "Daniel",
    "Sophia", "Michael", "Olivia", "Robert", "Anna",
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones",
    "Garcia", "Miller", "Davis", "Wilson", "Taylor",
]
VALUERS = [
    "Northbridge Appraisal", "Summit Valuations", "Cedar & Co",
    "Atlas Collateral", "Harbor Assessment",
]
RELATIONSHIPS = ["spouse", "parent", "sibling", "friend", "colleague"]


def sql_array(values: list[str]) -> str:
    """Return a PostgreSQL text[] literal."""
    escaped = ", ".join("'" + v.replace("'", "''") + "'" for v in values)
    return f"ARRAY[{escaped}]"


def build_inserts() -> list[tuple[str, str]]:
    """SQL statements that populate normalised tables from stg_loans."""
    first_names = sql_array(FIRST_NAMES)
    last_names = sql_array(LAST_NAMES)
    valuers = sql_array(VALUERS)
    relationships = sql_array(RELATIONSHIPS)

    return [
        (
            "borrowers",
            f"""
            INSERT INTO borrowers (
                borrower_id, first_name, last_name, birth_date, passport_no,
                phone, email, addr_state, zip_code, home_ownership,
                annual_income, employment_title, employment_length, verification_status
            )
            SELECT
                s.id::bigint,
                ({first_names})[1 + (s.id::bigint % 10)::int],
                ({last_names})[1 + (s.id::bigint % 10)::int],
                DATE '1960-01-01' + (s.id::bigint % 14000)::int,
                'LC' || lpad(s.id, 11, '0'),
                '+1-' || lpad(((s.id::bigint / 1) % 1000)::text, 3, '0')
                     || '-' || lpad(((s.id::bigint / 1000) % 1000)::text, 3, '0')
                     || '-' || lpad(((s.id::bigint / 1000000) % 10000)::text, 4, '0'),
                'borrower' || s.id || '@example.test',
                trim(s.addr_state)::char(2),
                NULLIF(trim(s.zip_code), ''),
                trim(s.home_ownership),
                NULLIF(trim(s.annual_inc), '')::numeric,
                NULLIF(trim(s.emp_title), ''),
                CASE
                    WHEN NULLIF(trim(s.emp_length), '') IS NULL THEN NULL
                    WHEN trim(s.emp_length) = '< 1 year' THEN 0
                    WHEN trim(s.emp_length) = '10+ years' THEN 10
                    ELSE split_part(trim(s.emp_length), ' ', 1)::smallint
                END,
                trim(s.verification_status)
            FROM stg_loans s;
            """,
        ),
        (
            "credit_profiles",
            """
            INSERT INTO credit_profiles (
                borrower_id, fico_low, fico_high, dti, delinq_2yrs,
                inquiries_6m, open_accounts, public_records, revolving_balance,
                revolving_util, total_accounts, earliest_credit_line
            )
            SELECT
                s.id::bigint,
                s.fico_range_low::numeric::smallint,
                s.fico_range_high::numeric::smallint,
                NULLIF(trim(s.dti), '')::numeric,
                NULLIF(trim(s.delinq_2yrs), '')::numeric::smallint,
                NULLIF(trim(s.inq_last_6mths), '')::numeric::smallint,
                NULLIF(trim(s.open_acc), '')::numeric::smallint,
                NULLIF(trim(s.pub_rec), '')::numeric::smallint,
                s.revol_bal::numeric,
                NULLIF(replace(trim(s.revol_util), '%', ''), '')::numeric,
                NULLIF(trim(s.total_acc), '')::numeric::smallint,
                CASE
                    WHEN NULLIF(trim(s.earliest_cr_line), '') IS NOT NULL
                    THEN to_date(trim(s.earliest_cr_line), 'Mon-YYYY')
                END
            FROM stg_loans s;
            """,
        ),
        (
            "loan_applications",
            """
            INSERT INTO loan_applications (
                application_id, borrower_id, assigned_officer_id,
                requested_amount, requested_term_months, purpose_code,
                application_type, application_date, decision, decision_date
            )
            SELECT
                s.id::bigint,
                s.id::bigint,
                (1 + (s.id::bigint % 10))::smallint,
                s.loan_amnt::numeric,
                split_part(trim(s.term), ' ', 1)::smallint,
                p.purpose_code,
                trim(s.application_type),
                to_date(trim(s.issue_d), 'Mon-YYYY'),
                'APPROVED',
                to_date(trim(s.issue_d), 'Mon-YYYY')
            FROM stg_loans s
            JOIN loan_purposes p ON p.purpose_code = trim(s.purpose);
            """,
        ),
        (
            "loans",
            """
            INSERT INTO loans (
                loan_id, application_id, borrower_id, sub_grade,
                funded_amount, investor_funded_amount, term_months,
                interest_rate, installment, issue_date, status_code, listing_title
            )
            SELECT
                s.id::bigint,
                s.id::bigint,
                s.id::bigint,
                trim(s.sub_grade),
                s.funded_amnt::numeric,
                s.funded_amnt_inv::numeric,
                split_part(trim(s.term), ' ', 1)::smallint,
                replace(trim(s.int_rate), '%', '')::numeric,
                s.installment::numeric,
                to_date(trim(s.issue_d), 'Mon-YYYY'),
                ls.status_code,
                NULLIF(trim(s.title), '')
            FROM stg_loans s
            JOIN loan_statuses ls ON ls.source_status = trim(s.loan_status);
            """,
        ),
        (
            "loan_servicing",
            """
            INSERT INTO loan_servicing (
                loan_id, outstanding_principal, total_payment,
                total_principal_received, total_interest_received,
                total_late_fees, recoveries, collection_recovery_fee,
                last_payment_date, last_payment_amount, next_payment_date
            )
            SELECT
                s.id::bigint,
                s.out_prncp::numeric,
                s.total_pymnt::numeric,
                s.total_rec_prncp::numeric,
                s.total_rec_int::numeric,
                s.total_rec_late_fee::numeric,
                s.recoveries::numeric,
                s.collection_recovery_fee::numeric,
                CASE
                    WHEN NULLIF(trim(s.last_pymnt_d), '') IS NOT NULL
                    THEN to_date(trim(s.last_pymnt_d), 'Mon-YYYY')
                END,
                s.last_pymnt_amnt::numeric,
                CASE
                    WHEN NULLIF(trim(s.next_pymnt_d), '') IS NOT NULL
                    THEN to_date(trim(s.next_pymnt_d), 'Mon-YYYY')
                END
            FROM stg_loans s;
            """,
        ),
        (
            "collaterals",
            f"""
            INSERT INTO collaterals (
                loan_id, collateral_type_id, estimated_value,
                valuation_date, valuation_company
            )
            SELECT
                l.loan_id,
                (1 + (l.loan_id % 4))::smallint,
                round(
                    l.funded_amount * CASE
                        WHEN ((l.loan_id / 100) % 10) < 7
                            THEN 0.85 + 0.15 * ((l.loan_id / 1000) % 11) / 10.0
                        ELSE 0.35 + 0.40 * ((l.loan_id / 1000) % 9) / 10.0
                    END,
                    2
                ),
                l.issue_date - ((l.loan_id % 30)::int),
                ({valuers})[1 + (l.loan_id % 5)::int]
            FROM loans l
            WHERE l.loan_id % 100 < 13;
            """,
        ),
        (
            "guarantors",
            f"""
            INSERT INTO guarantors (
                loan_id, full_name, birth_date, passport_no, phone, email,
                relationship, annual_income, guarantee_amount
            )
            SELECT
                l.loan_id,
                ({first_names})[1 + ((l.loan_id / 5) % 10)::int] || ' ' ||
                ({last_names})[1 + ((l.loan_id / 7) % 10)::int],
                DATE '1955-01-01' + (l.loan_id % 16000)::int,
                'GP' || lpad(l.loan_id::text, 12, '0'),
                '+1-' || lpad(((l.loan_id / 5) % 1000)::text, 3, '0')
                     || '-' || lpad(((l.loan_id / 5000) % 1000)::text, 3, '0')
                     || '-' || lpad(((l.loan_id / 5000000) % 10000)::text, 4, '0'),
                'guarantor' || l.loan_id || '@example.test',
                ({relationships})[1 + (l.loan_id % 5)::int],
                greatest(
                    12000::numeric,
                    round(coalesce(b.annual_income, 0) * (0.5 + 0.5 * ((l.loan_id / 11) % 11) / 10.0), 2)
                ),
                round(l.funded_amount * (0.2 + 0.8 * ((l.loan_id / 13) % 9) / 10.0), 2)
            FROM loans l
            JOIN borrowers b ON b.borrower_id = l.borrower_id
            WHERE l.loan_id % 5 = 0;
            """,
        ),
    ]


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    p = argparse.ArgumentParser(description="Загрузка Lending Club в PostgreSQL")
    p.add_argument(
        "--csv",
        type=Path,
        default=root / "accepted_2007_to_2018Q4.csv",
        help="путь к accepted_2007_to_2018Q4.csv (по умолчанию в корне проекта)",
    )
    p.add_argument("--host", default=os.getenv("PGHOST", "localhost"))
    p.add_argument("--port", type=int, default=int(os.getenv("PGPORT", "5432")))
    p.add_argument("--dbname", default=os.getenv("PGDATABASE", "lending_club"))
    p.add_argument("--user", default=os.getenv("PGUSER", "postgres"))
    p.add_argument("--password", default=os.getenv("PGPASSWORD", "postgres"))
    p.add_argument("--chunksize", type=int, default=200_000)
    p.add_argument(
        "--limit",
        type=int,
        default=0,
        help="загрузить только первые N валидных строк (0 — все строки)",
    )
    return p.parse_args()


def disable_triggers(conn: psycopg.Connection) -> None:
    for table in TARGET_TABLES:
        conn.execute(f'ALTER TABLE "{table}" DISABLE TRIGGER USER')


def enable_triggers(conn: psycopg.Connection) -> None:
    for table in TARGET_TABLES:
        conn.execute(f'ALTER TABLE "{table}" ENABLE TRIGGER USER')


def main() -> int:
    args = parse_args()
    if not args.csv.exists():
        print(f"ОШИБКА: файл не найден: {args.csv}", file=sys.stderr)
        return 2

    started = time.time()
    print(f"Подключение к {args.host}:{args.port}/{args.dbname} ...")
    conn = psycopg.connect(
        host=args.host,
        port=args.port,
        dbname=args.dbname,
        user=args.user,
        password=args.password,
        autocommit=True,
    )

    try:
        print("Подготовка staging-таблицы ...")
        conn.execute("DROP TABLE IF EXISTS stg_loans")
        conn.execute(
            "CREATE UNLOGGED TABLE stg_loans ("
            + ", ".join(f'"{c}" text' for c in COLS)
            + ")"
        )

        print("Очистка целевых таблиц ...")
        # Сначала отключаем пользовательские триггеры, чтобы повторный запуск
        # не блокировался правилом 50% дохода и не писал миллионы строк аудита.
        disable_triggers(conn)
        try:
            conn.execute(
                "TRUNCATE TABLE " + ", ".join(TARGET_TABLES) + " RESTART IDENTITY CASCADE"
            )

            print(f"Чтение CSV: {args.csv}")
            reader = pd.read_csv(
                args.csv,
                usecols=COLS,
                chunksize=args.chunksize,
                low_memory=False,
                dtype={"id": "string"},
            )
            source_seen = 0
            valid_rows = 0
            service_rows = 0
            loaded_any = False

            with conn.cursor() as cur:
                with cur.copy(
                    f"COPY stg_loans ({STAGING_COLUMNS}) FROM STDIN WITH (FORMAT csv)"
                ) as copy:
                    for chunk in reader:
                        source_seen += len(chunk)
                        numeric_id = pd.to_numeric(chunk["id"], errors="coerce")
                        service_rows += int(numeric_id.isna().sum())
                        chunk = chunk[numeric_id.notna()].copy()
                        if args.limit and valid_rows + len(chunk) > args.limit:
                            chunk = chunk.iloc[: args.limit - valid_rows]
                        if chunk.empty:
                            break
                        # pandas сохраняет порядок usecols, но подстрахуемся:
                        # COPY ожидает столбцы именно в порядке COLS.
                        chunk = chunk[COLS]
                        # Пустые значения пишем как пустые поля CSV -> NULL в staging.
                        copy.write(
                            chunk.to_csv(index=False, header=False, na_rep="")
                        )
                        valid_rows += len(chunk)
                        loaded_any = True
                        if args.limit and valid_rows >= args.limit:
                            break

            print(
                f"Прочитано строк: {source_seen}; валидных кредитов: {valid_rows}; "
                f"служебных строк отброшено: {service_rows}"
            )
            if not loaded_any:
                print("ОШИБКА: не загружено ни одной строки", file=sys.stderr)
                return 3

            print("Раскладка staging по нормализованным таблицам (одна транзакция) ...")
            with conn.transaction():
                for name, sql in build_inserts():
                    cur = conn.execute(sql)
                    print(f"  {name}: {cur.rowcount}")

            print("ANALYZE ...")
            for table in [
                "borrowers", "credit_profiles", "loan_applications",
                "loans", "loan_servicing", "collaterals", "guarantors",
            ]:
                conn.execute(f"ANALYZE {table}")
            print("staging-таблица удаляется ...")
            conn.execute("DROP TABLE IF EXISTS stg_loans")
        finally:
            enable_triggers(conn)

        print("Контрольные суммы:")
        for table in [
            "borrowers", "credit_profiles", "loan_applications", "loans",
            "loan_servicing", "collaterals", "guarantors", "audit_log",
        ]:
            cnt = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            print(f"  {table}: {cnt}")

        print(f"Готово за {time.time() - started:.1f} с.")
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
