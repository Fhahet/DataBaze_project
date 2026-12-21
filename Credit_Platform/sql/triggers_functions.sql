-- =============================================================================
-- Проект «База данных кредитной платформы».
-- PL/pgSQL: функции, триггеры ограничения и аудита.
-- Запускать ПОСЛЕ загрузки данных: исторический портфель содержит кредиты,
-- которые не проходили бы новое правило 50% дохода.
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. Функция оценки кредитного риска заёмщика.
--    Принимает borrower_id, возвращает HIGH / MEDIUM / LOW.
--    Логика: долговая нагрузка (сумма ежемесячных платежей по активным
--    кредитам) / среднемесячный доход; плюс дефолт и просрочки.
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_risk_level(p_borrower_id BIGINT)
RETURNS TEXT
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_income       NUMERIC;
    v_installment  NUMERIC;
    v_is_default   BOOLEAN;
    v_delinq       INTEGER;
    v_ratio        NUMERIC;
BEGIN
    SELECT annual_income
      INTO v_income
      FROM borrowers
     WHERE borrower_id = p_borrower_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Заёмщик с borrower_id=% не найден', p_borrower_id
            USING ERRCODE = 'no_data_found';
    END IF;

    SELECT coalesce(sum(l.installment) FILTER (WHERE ls.is_active), 0),
           coalesce(bool_or(ls.is_default), false)
      INTO v_installment, v_is_default
      FROM loans l
      JOIN loan_statuses ls ON ls.status_code = l.status_code
     WHERE l.borrower_id = p_borrower_id;

    SELECT cp.delinq_2yrs
      INTO v_delinq
      FROM credit_profiles cp
     WHERE cp.borrower_id = p_borrower_id;

    IF v_is_default THEN
        RETURN 'HIGH';
    END IF;

    IF v_income IS NULL OR v_income <= 0 THEN
        RETURN 'HIGH';
    END IF;

    v_ratio := v_installment / (v_income / 12.0);

    IF v_ratio > 0.5 THEN
        RETURN 'HIGH';
    END IF;

    IF v_ratio > 0.3
       OR (v_delinq IS NOT NULL AND v_delinq > 1) THEN
        RETURN 'MEDIUM';
    END IF;

    RETURN 'LOW';
END;
$$;

COMMENT ON FUNCTION fn_risk_level(BIGINT) IS
    'Уровень кредитного риска заёмщика по нагрузке/доходу, статусу и просрочкам.';

-- -----------------------------------------------------------------------------
-- 2. Триггер ограничения: сумма кредита <= 50% годового дохода заёмщика.
--    Для INSERT проверяется всегда; для UPDATE — при изменении суммы или
--    заёмщика. Причина: исторические договоры уже загружены и могут нарушать
--    новое правило, но обновление их статуса не должно ломать обслуживание.
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_check_loan_limit()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_income NUMERIC;
    v_max    NUMERIC;
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.funded_amount = OLD.funded_amount
       AND NEW.borrower_id = OLD.borrower_id THEN
        RETURN NEW;
    END IF;

    SELECT annual_income
      INTO v_income
      FROM borrowers
     WHERE borrower_id = NEW.borrower_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Заёмщик с borrower_id=% не найден', NEW.borrower_id
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF v_income IS NULL OR v_income <= 0 THEN
        RAISE EXCEPTION 'Нельзя выдать кредит заёмщику %: годовой доход не указан или равен нулю',
            NEW.borrower_id
            USING ERRCODE = 'check_violation';
    END IF;

    v_max := v_income * 0.5;

    IF NEW.funded_amount > v_max THEN
        RAISE EXCEPTION
            'Сумма кредита % превышает 50%% годового дохода заёмщика % (максимум %)',
            NEW.funded_amount, NEW.borrower_id, v_max
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

COMMENT ON FUNCTION fn_check_loan_limit() IS
    'BEFORE INSERT/UPDATE: запрещает выдачу кредита, превышающего 50% годового дохода заёмщика.';

CREATE TRIGGER trg_loans_limit
    BEFORE INSERT OR UPDATE ON loans
    FOR EACH ROW
    EXECUTE FUNCTION fn_check_loan_limit();

-- -----------------------------------------------------------------------------
-- 3. Универсальный аудит: кто, когда, какая таблица, операция, старые и новые
--    данные в JSONB. Триггерная функция SECURITY DEFINER, чтобы роли с правом
--    DML на бизнес-таблицы не получали прямого INSERT в audit_log.
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_audit_row()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_actor TEXT;
    v_pk    TEXT;
BEGIN
    -- current_setting('role') отражает SET ROLE; session_user — логин,
    -- если SET ROLE не использовался.
    v_actor := coalesce(
        nullif(current_setting('role', true), 'none'),
        session_user,
        current_user
    );

    IF TG_OP = 'DELETE' THEN
        v_pk := to_jsonb(OLD) ->> TG_ARGV[0];
        INSERT INTO audit_log (db_user, table_name, operation, record_pk, old_data, new_data)
        VALUES (v_actor, TG_TABLE_NAME, 'D', v_pk, to_jsonb(OLD), NULL);
        RETURN OLD;

    ELSIF TG_OP = 'UPDATE' THEN
        v_pk := to_jsonb(NEW) ->> TG_ARGV[0];
        INSERT INTO audit_log (db_user, table_name, operation, record_pk, old_data, new_data)
        VALUES (v_actor, TG_TABLE_NAME, 'U', v_pk, to_jsonb(OLD), to_jsonb(NEW));
        RETURN NEW;

    ELSE
        v_pk := to_jsonb(NEW) ->> TG_ARGV[0];
        INSERT INTO audit_log (db_user, table_name, operation, record_pk, old_data, new_data)
        VALUES (v_actor, TG_TABLE_NAME, 'I', v_pk, NULL, to_jsonb(NEW));
        RETURN NEW;
    END IF;
END;
$$;

COMMENT ON FUNCTION fn_audit_row() IS
    'AFTER-триггер аудита: пишет операцию, актора, PK и old/new JSONB в audit_log.';

-- Аудит ПДн и коммерчески значимых таблиц.
CREATE TRIGGER trg_audit_employees
    AFTER INSERT OR UPDATE OR DELETE ON employees
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('employee_id');

CREATE TRIGGER trg_audit_borrowers
    AFTER INSERT OR UPDATE OR DELETE ON borrowers
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('borrower_id');

CREATE TRIGGER trg_audit_credit_profiles
    AFTER INSERT OR UPDATE OR DELETE ON credit_profiles
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('borrower_id');

CREATE TRIGGER trg_audit_loan_applications
    AFTER INSERT OR UPDATE OR DELETE ON loan_applications
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('application_id');

CREATE TRIGGER trg_audit_loans
    AFTER INSERT OR UPDATE OR DELETE ON loans
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('loan_id');

CREATE TRIGGER trg_audit_loan_servicing
    AFTER INSERT OR UPDATE OR DELETE ON loan_servicing
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('loan_id');

CREATE TRIGGER trg_audit_collaterals
    AFTER INSERT OR UPDATE OR DELETE ON collaterals
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('collateral_id');

CREATE TRIGGER trg_audit_guarantors
    AFTER INSERT OR UPDATE OR DELETE ON guarantors
    FOR EACH ROW EXECUTE FUNCTION fn_audit_row('guarantor_id');

COMMIT;
