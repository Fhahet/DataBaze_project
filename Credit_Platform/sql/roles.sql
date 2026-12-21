-- =============================================================================
-- Проект «База данных кредитной платформы».
-- DCL: роли, схема и привилегии.
--
-- Роли созданы как NOLOGIN-группы. В учебном стенде вход выполняется
-- суперпользователем postgres, затем используется SET ROLE <role>.
-- В промышленной эксплуатации создаются LOGIN-пользователи, которым
-- выдаётся членство в соответствующей группе.
-- =============================================================================

BEGIN;

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY[
        'credit_analyst',
        'credit_operator',
        'risk_manager',
        'credit_committee',
        'auditor',
        'db_admin'
    ]
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
END;
$$;

-- Сбрасываем прежние привилегии (важно для повторного запуска roles.sql).
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;

REVOKE ALL ON SCHEMA public FROM
    credit_analyst, credit_operator, risk_manager, credit_committee, auditor, db_admin;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM
    credit_analyst, credit_operator, risk_manager, credit_committee, auditor, db_admin;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM
    credit_analyst, credit_operator, risk_manager, credit_committee, auditor, db_admin;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM
    credit_analyst, credit_operator, risk_manager, credit_committee, auditor, db_admin;

-- -----------------------------------------------------------------------------
-- Базовая схема
-- -----------------------------------------------------------------------------
GRANT USAGE ON SCHEMA public TO
    credit_analyst, credit_operator, risk_manager, credit_committee, auditor, db_admin;

-- -----------------------------------------------------------------------------
-- credit_analyst: обезличенные представления и агрегаты; NO прямого SELECT
-- на borrowers, guarantors, credit_profiles, loans, loan_servicing, audit_log.
-- -----------------------------------------------------------------------------
GRANT SELECT ON
    v_borrowers_masked,
    v_guarantors_masked,
    v_loan_portfolio_anonymized,
    v_loan_balance,
    v_risk_summary
TO credit_analyst;

GRANT SELECT ON
    collateral_types,
    loan_purposes,
    loan_statuses,
    loan_grade_rates
TO credit_analyst;

GRANT EXECUTE ON FUNCTION fn_risk_level(BIGINT) TO credit_analyst;

-- -----------------------------------------------------------------------------
-- credit_operator: обслуживание заявок и просмотр данных, необходимых
-- для обработки обращений; без доступа к audit_log и без DELETE.
-- -----------------------------------------------------------------------------
GRANT SELECT ON
    borrowers,
    guarantors,
    credit_profiles,
    loan_applications,
    loans,
    loan_servicing,
    collaterals,
    employees,
    collateral_types,
    loan_purposes,
    loan_statuses,
    loan_grade_rates
TO credit_operator;

GRANT INSERT, UPDATE ON loan_applications TO credit_operator;
GRANT EXECUTE ON FUNCTION fn_risk_level(BIGINT) TO credit_operator;

-- -----------------------------------------------------------------------------
-- risk_manager: видит бизнес-данные целиком, обновляет риск-профили,
-- обеспечение, поручителей и договоры; аудит и удаление ему не разрешены.
-- -----------------------------------------------------------------------------
GRANT SELECT ON
    borrowers,
    guarantors,
    credit_profiles,
    loan_applications,
    loans,
    loan_servicing,
    collaterals,
    employees,
    collateral_types,
    loan_purposes,
    loan_statuses,
    loan_grade_rates,
    mv_borrower_risk_profile,
    v_loan_balance,
    v_risk_summary
TO risk_manager;

GRANT INSERT, UPDATE ON credit_profiles, loans, loan_servicing TO risk_manager;
GRANT INSERT, UPDATE ON collaterals, guarantors TO risk_manager;
GRANT INSERT, UPDATE ON loan_applications TO risk_manager;

GRANT USAGE, SELECT ON SEQUENCE
    collaterals_collateral_id_seq,
    guarantors_guarantor_id_seq
TO risk_manager;

GRANT EXECUTE ON FUNCTION fn_risk_level(BIGINT) TO risk_manager;

-- -----------------------------------------------------------------------------
-- credit_committee: читает полный портфель и витрину, но не изменяет данные.
-- -----------------------------------------------------------------------------
GRANT SELECT ON
    borrowers,
    guarantors,
    credit_profiles,
    loan_applications,
    loans,
    loan_servicing,
    collaterals,
    employees,
    collateral_types,
    loan_purposes,
    loan_statuses,
    loan_grade_rates,
    mv_borrower_risk_profile,
    v_loan_balance,
    v_risk_summary,
    v_borrowers_masked,
    v_guarantors_masked
TO credit_committee;

GRANT EXECUTE ON FUNCTION fn_risk_level(BIGINT) TO credit_committee;

-- -----------------------------------------------------------------------------
-- auditor: читает журнал аудита и обезличенные/агрегированные представления,
-- не имеет прямого доступа к исходным ПДн-таблицам и не изменяет данные.
-- -----------------------------------------------------------------------------
GRANT SELECT ON
    audit_log,
    v_borrowers_masked,
    v_guarantors_masked,
    v_risk_summary,
    v_loan_portfolio_anonymized
TO auditor;

GRANT SELECT ON
    collateral_types,
    loan_purposes,
    loan_statuses,
    loan_grade_rates
TO auditor;

GRANT EXECUTE ON FUNCTION fn_risk_level(BIGINT) TO auditor;

-- -----------------------------------------------------------------------------
-- db_admin: полное администрирование схемы и данных (в production выдаётся
-- только выделенным DBA-учётным записям).
-- -----------------------------------------------------------------------------
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO db_admin;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO db_admin;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO db_admin;
GRANT USAGE, CREATE ON SCHEMA public TO db_admin;

-- -----------------------------------------------------------------------------
-- EXECUTE для триггерных функций: они вызываются при DML ролей с правами
-- изменения данных. Функции SECURITY DEFINER, прямой вызов из SQL невозможен
-- (возвращают trigger), но привилегия EXECUTE выдаётся явно.
-- -----------------------------------------------------------------------------
GRANT EXECUTE ON FUNCTION fn_audit_row() TO credit_operator, risk_manager, db_admin;
GRANT EXECUTE ON FUNCTION fn_check_loan_limit() TO credit_operator, risk_manager, db_admin;

COMMIT;
