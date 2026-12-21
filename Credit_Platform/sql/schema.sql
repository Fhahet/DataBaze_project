-- =============================================================================
-- Проект: «База данных кредитной платформы»
-- Датасет: Lending Club Loan Data (Kaggle), accepted_2007_to_2018Q4.csv
-- СУБД: PostgreSQL 16
-- Описание: DDL-скрипт (таблицы, ограничения, индексы, представления, витрина).
-- =============================================================================

BEGIN;

SET client_min_messages = warning;

-- Удаление объектов, чтобы скрипт можно было запускать повторно.
DROP MATERIALIZED VIEW IF EXISTS mv_borrower_risk_profile CASCADE;
DROP VIEW IF EXISTS v_risk_summary CASCADE;
DROP VIEW IF EXISTS v_loan_portfolio_anonymized CASCADE;
DROP VIEW IF EXISTS v_loan_balance CASCADE;
DROP VIEW IF EXISTS v_borrowers_masked CASCADE;
DROP VIEW IF EXISTS v_guarantors_masked CASCADE;
DROP TABLE IF EXISTS audit_log CASCADE;
DROP TABLE IF EXISTS guarantors CASCADE;
DROP TABLE IF EXISTS collaterals CASCADE;
DROP TABLE IF EXISTS loan_servicing CASCADE;
DROP TABLE IF EXISTS loans CASCADE;
DROP TABLE IF EXISTS loan_applications CASCADE;
DROP TABLE IF EXISTS credit_profiles CASCADE;
DROP TABLE IF EXISTS borrowers CASCADE;
DROP TABLE IF EXISTS loan_grade_rates CASCADE;
DROP TABLE IF EXISTS loan_statuses CASCADE;
DROP TABLE IF EXISTS loan_purposes CASCADE;
DROP TABLE IF EXISTS collateral_types CASCADE;
DROP TABLE IF EXISTS employees CASCADE;

-- -----------------------------------------------------------------------------
-- Справочники
-- -----------------------------------------------------------------------------

CREATE TABLE collateral_types (
    collateral_type_id SMALLINT PRIMARY KEY,
    type_code          VARCHAR(30) NOT NULL UNIQUE,
    type_name          VARCHAR(100) NOT NULL,
    CONSTRAINT chk_collateral_type_id CHECK (collateral_type_id > 0)
);

COMMENT ON TABLE collateral_types IS 'Справочник видов обеспечения (залога).';

CREATE TABLE loan_purposes (
    purpose_code VARCHAR(40) PRIMARY KEY,
    purpose_name VARCHAR(120) NOT NULL,
    is_business  BOOLEAN NOT NULL DEFAULT FALSE
);

COMMENT ON TABLE loan_purposes IS 'Справочник целей кредитования из поля purpose.';

CREATE TABLE loan_statuses (
    status_code       VARCHAR(20) PRIMARY KEY,
    source_status     VARCHAR(120) NOT NULL UNIQUE,
    status_description VARCHAR(200) NOT NULL,
    is_final          BOOLEAN NOT NULL,
    is_default        BOOLEAN NOT NULL,
    is_active         BOOLEAN NOT NULL
);

COMMENT ON TABLE loan_statuses IS 'Справочник статусов кредита; source_status — исходное значение loan_status.';

CREATE TABLE loan_grade_rates (
    sub_grade          VARCHAR(2) PRIMARY KEY,
    grade              CHAR(1) NOT NULL,
    min_interest_rate  NUMERIC(6,2) NOT NULL,
    max_interest_rate  NUMERIC(6,2) NOT NULL,
    CONSTRAINT chk_sub_grade_format CHECK (sub_grade ~ '^[A-G][1-5]$'),
    CONSTRAINT chk_grade_letter CHECK (grade = left(sub_grade, 1)),
    CONSTRAINT chk_rate_range CHECK (min_interest_rate > 0 AND min_interest_rate <= max_interest_rate)
);

COMMENT ON TABLE loan_grade_rates IS 'Справочник подрейтингов и наблюдаемых диапазонов ставок.';

CREATE TABLE employees (
    employee_id SMALLINT PRIMARY KEY,
    full_name   VARCHAR(120) NOT NULL,
    position    VARCHAR(60) NOT NULL,
    branch      VARCHAR(80) NOT NULL,
    email       VARCHAR(120) NOT NULL UNIQUE,
    hired_at    DATE NOT NULL,
    CONSTRAINT chk_employee_id CHECK (employee_id > 0),
    CONSTRAINT chk_employee_email CHECK (position('@' IN email) > 1)
);

COMMENT ON TABLE employees IS 'Сотрудники кредитной платформы (синтетический справочник).';

-- -----------------------------------------------------------------------------
-- Основные сущности
-- -----------------------------------------------------------------------------

CREATE TABLE borrowers (
    borrower_id          BIGINT PRIMARY KEY,
    first_name           VARCHAR(60) NOT NULL,
    last_name            VARCHAR(60) NOT NULL,
    birth_date           DATE NOT NULL,
    passport_no          VARCHAR(20) NOT NULL UNIQUE,
    phone                VARCHAR(20) NOT NULL,
    email                VARCHAR(120) NOT NULL UNIQUE,
    addr_state           CHAR(2) NOT NULL,
    zip_code             VARCHAR(10),
    home_ownership       VARCHAR(10) NOT NULL,
    annual_income        NUMERIC(14,2),
    employment_title     VARCHAR(160),
    employment_length    SMALLINT,
    verification_status  VARCHAR(20) NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_borrowers_state CHECK (addr_state ~ '^[A-Z]{2}$'),
    CONSTRAINT chk_borrowers_zip CHECK (zip_code IS NULL OR zip_code ~ '^[0-9]{3}(xx)?$'),
    CONSTRAINT chk_borrowers_home CHECK (home_ownership IN ('RENT','OWN','MORTGAGE','ANY','OTHER','NONE')),
    CONSTRAINT chk_borrowers_income CHECK (annual_income IS NULL OR annual_income >= 0),
    CONSTRAINT chk_borrowers_emp_len CHECK (employment_length IS NULL OR employment_length BETWEEN 0 AND 10),
    CONSTRAINT chk_borrowers_birth CHECK (birth_date BETWEEN DATE '1900-01-01' AND DATE '2008-01-01'),
    CONSTRAINT chk_borrowers_verification CHECK (verification_status IN ('Verified','Source Verified','Not Verified'))
);

COMMENT ON TABLE borrowers IS 'Заёмщики. В источнике нет member_id, поэтому borrower_id сгенерирован и в учебной модели равен id кредита (1:1).';
COMMENT ON COLUMN borrowers.first_name IS 'Синтетические ПДн (152-ФЗ).';
COMMENT ON COLUMN borrowers.last_name IS 'Синтетические ПДн (152-ФЗ).';
COMMENT ON COLUMN borrowers.birth_date IS 'Синтетические ПДн (152-ФЗ).';
COMMENT ON COLUMN borrowers.passport_no IS 'Синтетический идентификатор документа, ПДн (152-ФЗ).';
COMMENT ON COLUMN borrowers.phone IS 'Синтетический телефон, ПДн (152-ФЗ).';
COMMENT ON COLUMN borrowers.email IS 'Синтетический email, ПДн (152-ФЗ).';
COMMENT ON COLUMN borrowers.addr_state IS 'Квазиидентификатор (штат).';
COMMENT ON COLUMN borrowers.zip_code IS 'Квазиидентификатор (первые 3 цифры индекса + xx); в источнике 1 пропуск.';
COMMENT ON COLUMN borrowers.annual_income IS 'Годовой доход, ПДн/финансовые сведения; 4 пропуска в источнике.';

CREATE TABLE credit_profiles (
    borrower_id          BIGINT PRIMARY KEY REFERENCES borrowers (borrower_id) ON DELETE CASCADE,
    fico_low             SMALLINT NOT NULL,
    fico_high            SMALLINT NOT NULL,
    dti                  NUMERIC(7,2),
    delinq_2yrs          SMALLINT,
    inquiries_6m         SMALLINT,
    open_accounts        SMALLINT,
    public_records       SMALLINT,
    revolving_balance    NUMERIC(14,2) NOT NULL,
    revolving_util       NUMERIC(7,2),
    total_accounts       SMALLINT,
    earliest_credit_line DATE,
    CONSTRAINT chk_fico_range CHECK (fico_low BETWEEN 300 AND 850 AND fico_high BETWEEN 300 AND 850 AND fico_low <= fico_high),
    CONSTRAINT chk_dti_range CHECK (dti IS NULL OR (dti >= -1 AND dti <= 999)),
    CONSTRAINT chk_credit_counts CHECK (
        (delinq_2yrs IS NULL OR delinq_2yrs >= 0) AND
        (inquiries_6m IS NULL OR inquiries_6m >= 0) AND
        (open_accounts IS NULL OR open_accounts >= 0) AND
        (public_records IS NULL OR public_records >= 0) AND
        (total_accounts IS NULL OR total_accounts >= 0)
    ),
    CONSTRAINT chk_revolving_balance CHECK (revolving_balance >= 0),
    CONSTRAINT chk_revolving_util CHECK (revolving_util IS NULL OR (revolving_util >= 0 AND revolving_util <= 1000))
);

COMMENT ON TABLE credit_profiles IS 'Кредитный профиль заёмщика на момент заявки; 1:1 с borrowers.';

CREATE TABLE loan_applications (
    application_id        BIGINT PRIMARY KEY,
    borrower_id           BIGINT NOT NULL REFERENCES borrowers (borrower_id),
    assigned_officer_id   SMALLINT NOT NULL REFERENCES employees (employee_id),
    requested_amount      NUMERIC(12,2) NOT NULL,
    requested_term_months SMALLINT NOT NULL,
    purpose_code          VARCHAR(40) NOT NULL REFERENCES loan_purposes (purpose_code),
    application_type      VARCHAR(20) NOT NULL,
    application_date      DATE NOT NULL,
    decision              VARCHAR(10) NOT NULL DEFAULT 'APPROVED',
    decision_date         DATE,
    CONSTRAINT chk_requested_amount CHECK (requested_amount > 0),
    CONSTRAINT chk_requested_term CHECK (requested_term_months IN (36, 60)),
    CONSTRAINT chk_application_type CHECK (application_type IN ('Individual', 'Joint App')),
    CONSTRAINT chk_decision CHECK (decision IN ('APPROVED', 'DECLINED')),
    CONSTRAINT chk_decision_date CHECK (decision <> 'APPROVED' OR decision_date IS NOT NULL),
    CONSTRAINT chk_application_dates CHECK (decision_date IS NULL OR decision_date >= application_date)
);

COMMENT ON TABLE loan_applications IS 'Одобренные заявки. Дата заявки в источнике отсутствует; используется дата выдачи issue_d как прокси.';

CREATE TABLE loans (
    loan_id                BIGINT PRIMARY KEY,
    application_id         BIGINT NOT NULL UNIQUE REFERENCES loan_applications (application_id),
    borrower_id            BIGINT NOT NULL REFERENCES borrowers (borrower_id),
    sub_grade              VARCHAR(2) NOT NULL REFERENCES loan_grade_rates (sub_grade),
    funded_amount          NUMERIC(12,2) NOT NULL,
    investor_funded_amount NUMERIC(12,2) NOT NULL,
    term_months            SMALLINT NOT NULL,
    interest_rate          NUMERIC(6,2) NOT NULL,
    installment            NUMERIC(10,2) NOT NULL,
    issue_date             DATE NOT NULL,
    status_code            VARCHAR(20) NOT NULL REFERENCES loan_statuses (status_code),
    listing_title          TEXT,
    CONSTRAINT chk_loans_funded CHECK (funded_amount > 0),
    CONSTRAINT chk_loans_investor CHECK (investor_funded_amount >= 0 AND investor_funded_amount <= funded_amount),
    CONSTRAINT chk_loans_term CHECK (term_months IN (36, 60)),
    CONSTRAINT chk_loans_rate CHECK (interest_rate >= 0 AND interest_rate <= 50),
    CONSTRAINT chk_loans_installment CHECK (installment > 0)
);

COMMENT ON TABLE loans IS 'Выданные кредитные договоры; 1:1 с одобренной заявкой.';
COMMENT ON COLUMN loans.listing_title IS 'Название объявления заёмщика из title; используется для полнотекстового поиска, может быть NULL.';

CREATE TABLE loan_servicing (
    loan_id                   BIGINT PRIMARY KEY REFERENCES loans (loan_id) ON DELETE CASCADE,
    outstanding_principal     NUMERIC(14,2) NOT NULL,
    total_payment             NUMERIC(14,2) NOT NULL,
    total_principal_received  NUMERIC(14,2) NOT NULL,
    total_interest_received   NUMERIC(14,2) NOT NULL,
    total_late_fees           NUMERIC(14,2) NOT NULL,
    recoveries                NUMERIC(14,2) NOT NULL,
    collection_recovery_fee   NUMERIC(14,2) NOT NULL,
    last_payment_date         DATE,
    last_payment_amount       NUMERIC(12,2),
    next_payment_date         DATE,
    CONSTRAINT chk_servicing_amounts CHECK (
        outstanding_principal >= 0 AND total_payment >= 0 AND
        total_principal_received >= 0 AND total_interest_received >= 0 AND
        total_late_fees >= 0 AND recoveries >= 0 AND collection_recovery_fee >= 0
    ),
    CONSTRAINT chk_last_payment_amount CHECK (last_payment_amount IS NULL OR last_payment_amount >= 0)
);

COMMENT ON TABLE loan_servicing IS 'Агрегированные показатели обслуживания по кредиту; помесячной истории платежей в источнике нет.';

CREATE TABLE collaterals (
    collateral_id      BIGSERIAL PRIMARY KEY,
    loan_id            BIGINT NOT NULL REFERENCES loans (loan_id) ON DELETE CASCADE,
    collateral_type_id SMALLINT NOT NULL REFERENCES collateral_types (collateral_type_id),
    estimated_value    NUMERIC(14,2) NOT NULL,
    valuation_date     DATE NOT NULL,
    valuation_company  VARCHAR(120) NOT NULL,
    CONSTRAINT chk_collateral_value CHECK (estimated_value > 0),
    CONSTRAINT uq_collateral_loan_type UNIQUE (loan_id, collateral_type_id)
);

COMMENT ON TABLE collaterals IS 'Обеспечение по кредитам (синтетическое расширение; в исходном Lending Club залогов нет).';

CREATE TABLE guarantors (
    guarantor_id     BIGSERIAL PRIMARY KEY,
    loan_id          BIGINT NOT NULL REFERENCES loans (loan_id) ON DELETE CASCADE,
    full_name        VARCHAR(120) NOT NULL,
    birth_date       DATE NOT NULL,
    passport_no      VARCHAR(20) NOT NULL UNIQUE,
    phone            VARCHAR(20) NOT NULL,
    email            VARCHAR(120) NOT NULL,
    relationship     VARCHAR(30) NOT NULL,
    annual_income    NUMERIC(14,2) NOT NULL,
    guarantee_amount NUMERIC(14,2) NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_guarantor_income CHECK (annual_income >= 0),
    CONSTRAINT chk_guarantee_amount CHECK (guarantee_amount > 0),
    CONSTRAINT chk_guarantor_age CHECK (birth_date BETWEEN DATE '1900-01-01' AND DATE '2008-01-01'),
    CONSTRAINT chk_guarantor_relationship CHECK (relationship IN ('spouse','parent','sibling','friend','colleague','other')),
    CONSTRAINT uq_guarantor_loan_passport UNIQUE (loan_id, passport_no)
);

COMMENT ON TABLE guarantors IS 'Поручители (синтетическое расширение; содержит ПДн, нужно для требований 152-ФЗ).';

-- -----------------------------------------------------------------------------
-- Аудит
-- -----------------------------------------------------------------------------

CREATE TABLE audit_log (
    audit_id   BIGSERIAL PRIMARY KEY,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    db_user    TEXT NOT NULL DEFAULT current_user,
    table_name TEXT NOT NULL,
    operation  CHAR(1) NOT NULL,
    record_pk  TEXT NOT NULL,
    old_data   JSONB,
    new_data   JSONB,
    CONSTRAINT chk_audit_operation CHECK (operation IN ('I','U','D'))
);

COMMENT ON TABLE audit_log IS 'Журнал изменений ПДн и коммерчески значимых таблиц. Заполняется триггерами.';

-- -----------------------------------------------------------------------------
-- Индексы
-- -----------------------------------------------------------------------------
-- >>> INDEXES BEGIN (блок используется также скриптом scripts/benchmark.py)

-- Базовые индексы, используемые в аналитических запросах и соединениях.
CREATE INDEX idx_borrowers_state ON borrowers (addr_state);
CREATE INDEX idx_borrowers_income ON borrowers (annual_income);

CREATE INDEX idx_credit_profiles_dti ON credit_profiles (dti);
CREATE INDEX idx_credit_profiles_fico ON credit_profiles (fico_low);

CREATE INDEX idx_applications_borrower ON loan_applications (borrower_id);
CREATE INDEX idx_applications_officer ON loan_applications (assigned_officer_id);

CREATE INDEX idx_loans_borrower ON loans (borrower_id);
CREATE INDEX idx_loans_sub_grade ON loans (sub_grade);
CREATE INDEX idx_loans_status_subgrade ON loans (status_code, sub_grade);
CREATE INDEX idx_loans_issue_date_brin ON loans USING BRIN (issue_date);
CREATE INDEX idx_loans_issue_date_btree ON loans (issue_date);

-- Полнотекстовый GIN-индекс по названию объявления.
CREATE INDEX idx_loans_title_fts ON loans
    USING GIN (to_tsvector('english', coalesce(listing_title, '')));

CREATE INDEX idx_servicing_last_payment_date ON loan_servicing (last_payment_date);
CREATE INDEX idx_servicing_outstanding_partial ON loan_servicing (loan_id)
    WHERE outstanding_principal > 0;

CREATE INDEX idx_collaterals_loan ON collaterals (loan_id);
CREATE INDEX idx_collaterals_type ON collaterals (collateral_type_id);

CREATE INDEX idx_guarantors_loan ON guarantors (loan_id);

CREATE INDEX idx_audit_log_changed_at_brin ON audit_log USING BRIN (changed_at);
CREATE INDEX idx_audit_log_table_operation ON audit_log (table_name, operation);
CREATE INDEX idx_audit_log_old_data_gin ON audit_log USING GIN (old_data);
CREATE INDEX idx_audit_log_new_data_gin ON audit_log USING GIN (new_data);
-- <<< INDEXES END

-- -----------------------------------------------------------------------------
-- Представления
-- -----------------------------------------------------------------------------

-- 1. Обезличенные заёмщики: аналитик не видит ФИО, паспорт, телефон, email.
CREATE VIEW v_borrowers_masked AS
SELECT
    b.borrower_id,
    left(b.first_name, 1) || '***' AS first_name_masked,
    left(b.last_name, 1) || '***' AS last_name_masked,
    extract(year FROM age(b.birth_date))::integer AS age_years,
    b.addr_state,
    b.zip_code,
    b.home_ownership,
    CASE
        WHEN b.annual_income IS NULL THEN 'unknown'
        WHEN b.annual_income < 30000 THEN '<30k'
        WHEN b.annual_income < 60000 THEN '30k-60k'
        WHEN b.annual_income < 100000 THEN '60k-100k'
        WHEN b.annual_income < 200000 THEN '100k-200k'
        ELSE '>=200k'
    END AS income_band,
    b.employment_length,
    b.verification_status
FROM borrowers b;

COMMENT ON VIEW v_borrowers_masked IS 'Обезличенное представление заёмщиков для роли credit_analyst.';

-- 2. Обезличенные поручители.
CREATE VIEW v_guarantors_masked AS
SELECT
    g.guarantor_id,
    g.loan_id,
    left(split_part(g.full_name, ' ', 1), 1) || '***' AS full_name_masked,
    extract(year FROM age(g.birth_date))::integer AS age_years,
    g.relationship,
    CASE
        WHEN g.annual_income < 30000 THEN '<30k'
        WHEN g.annual_income < 60000 THEN '30k-60k'
        WHEN g.annual_income < 100000 THEN '60k-100k'
        ELSE '>=100k'
    END AS income_band,
    g.guarantee_amount
FROM guarantors g;

COMMENT ON VIEW v_guarantors_masked IS 'Обезличенное представление поручителей: ПДн поручителей не раскрываются.';

-- 3. Финансовый баланс кредита.
CREATE VIEW v_loan_balance AS
SELECT
    l.loan_id,
    l.borrower_id,
    l.funded_amount,
    l.interest_rate,
    l.term_months,
    l.issue_date,
    l.status_code,
    s.outstanding_principal,
    s.total_payment,
    s.total_principal_received,
    s.total_interest_received,
    s.total_late_fees,
    s.recoveries,
    s.collection_recovery_fee,
    round(
        s.total_interest_received + s.total_late_fees + s.recoveries - s.collection_recovery_fee,
        2
    ) AS net_interest_income,
    round(l.funded_amount - s.total_principal_received, 2) AS principal_not_received
FROM loans l
JOIN loan_servicing s USING (loan_id);

COMMENT ON VIEW v_loan_balance IS 'Финансовый результат по кредиту и остаток основного долга.';

-- 4. Обезличенный портфель для аналитика.
CREATE VIEW v_loan_portfolio_anonymized AS
SELECT
    l.loan_id,
    l.borrower_id,
    b.addr_state,
    la.purpose_code,
    l.sub_grade,
    l.funded_amount,
    l.interest_rate,
    l.issue_date,
    l.status_code,
    s.outstanding_principal,
    s.total_interest_received,
    s.total_late_fees,
    s.recoveries
FROM loans l
JOIN borrowers b USING (borrower_id)
JOIN loan_applications la USING (application_id)
JOIN loan_servicing s USING (loan_id);

COMMENT ON VIEW v_loan_portfolio_anonymized IS 'Портфель без прямых идентификаторов заёмщика; псевдонимизированные ключи borrower_id/loan_id.';

-- -----------------------------------------------------------------------------
-- Витрина (MATERIALIZED VIEW)
-- -----------------------------------------------------------------------------

CREATE MATERIALIZED VIEW mv_borrower_risk_profile AS
WITH base AS (
    SELECT
        b.borrower_id,
        b.addr_state,
        b.annual_income,
        cp.fico_low,
        cp.dti,
        cp.delinq_2yrs,
        l.loan_id,
        l.funded_amount,
        l.installment,
        l.status_code,
        ls.is_default,
        ls.is_active,
        s.outstanding_principal,
        s.total_interest_received
    FROM borrowers b
    JOIN credit_profiles cp USING (borrower_id)
    JOIN loans l USING (borrower_id)
    JOIN loan_statuses ls USING (status_code)
    JOIN loan_servicing s USING (loan_id)
)
SELECT
    borrower_id,
    addr_state,
    annual_income,
    fico_low,
    dti,
    delinq_2yrs,
    count(*) AS loan_count,
    sum(funded_amount) AS total_funded,
    sum(outstanding_principal) AS total_outstanding,
    sum(installment) FILTER (WHERE is_active) AS monthly_installment,
    bool_or(is_default) AS has_default,
    CASE
        WHEN bool_or(is_default) THEN 'HIGH'
        WHEN annual_income IS NULL OR annual_income <= 0 THEN 'HIGH'
        WHEN coalesce(sum(installment) FILTER (WHERE is_active), 0) / (annual_income / 12.0) > 0.5 THEN 'HIGH'
        WHEN coalesce(sum(installment) FILTER (WHERE is_active), 0) / (annual_income / 12.0) > 0.3 THEN 'MEDIUM'
        WHEN delinq_2yrs > 1 THEN 'MEDIUM'
        ELSE 'LOW'
    END AS risk_level
FROM base
GROUP BY borrower_id, addr_state, annual_income, fico_low, dti, delinq_2yrs;

CREATE UNIQUE INDEX idx_mv_borrower_risk_profile_borrower_id
    ON mv_borrower_risk_profile (borrower_id);
CREATE INDEX idx_mv_borrower_risk_profile_state ON mv_borrower_risk_profile (addr_state, risk_level);

COMMENT ON MATERIALIZED VIEW mv_borrower_risk_profile IS 'Витрина заёмщика: финансовые показатели, долговая нагрузка и уровень риска.';

-- Агрегированная витрина для аналитика (без индивидуальных значений дохода).
CREATE VIEW v_risk_summary AS
SELECT
    addr_state,
    risk_level,
    count(*) AS borrowers_count,
    sum(total_outstanding) AS total_outstanding,
    round(avg(annual_income), 2) AS avg_income
FROM mv_borrower_risk_profile
GROUP BY addr_state, risk_level;

COMMENT ON VIEW v_risk_summary IS 'Агрегированная сводка по риску для аналитика.';

COMMIT;
