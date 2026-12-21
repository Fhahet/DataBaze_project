-- =============================================================================
-- Проект «База данных кредитной платформы».
-- Аналитические запросы и витрина данных.
--
-- ВАЖНО о методике «последнего года»: в исходном Lending Club нет истории
-- отдельных платежей, есть только накопленные итоги по кредиту. Поэтому в
-- запросе 1 «последний год» трактуется как когорта кредитов, выданных в 2018
-- году (последний полный год данных). Это явно оговорено в README и отчёте.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. CTE + JOIN: ТОП-5 заёмщиков по объёму чистой прибыли за последний год
--    (когорта 2018 года) с указанием общей суммы непогашенных кредитов.
--    Чистая прибыль = проценты + поздние сборы + возвраты (recoveries)
--                     - комиссия за взыскание
--                     - непогашенный основной долг по списанным кредитам.
--    Один borrower_id в источнике соответствует одному кредиту, но схема
--    поддерживает и несколько кредитов на заёмщика (GROUP BY по borrower_id).
-- -----------------------------------------------------------------------------
WITH loan_result AS (
    SELECT
        l.loan_id,
        l.borrower_id,
        l.funded_amount,
        l.status_code,
        s.outstanding_principal,
        s.total_principal_received,
        (
            s.total_interest_received
            + s.total_late_fees
            + s.recoveries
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
    SELECT
        borrower_id,
        SUM(net_profit) AS net_profit,
        SUM(outstanding_principal) AS total_outstanding
    FROM loan_result
    GROUP BY borrower_id
)
SELECT
    b.borrower_id,
    b.addr_state,
    round(br.net_profit, 2) AS net_profit,
    round(br.total_outstanding, 2) AS total_outstanding
FROM borrower_result br
JOIN borrowers b USING (borrower_id)
ORDER BY br.net_profit DESC
LIMIT 5;

-- -----------------------------------------------------------------------------
-- 2. Подзапрос: кредитные договоры, где сумма обеспечения (залога) меньше
--    80% суммы кредита. Анализ по договорам, у которых залог предусмотрен;
--    беззалоговые кредиты исключены (для них обеспечения нет).
-- -----------------------------------------------------------------------------
SELECT
    l.loan_id,
    l.borrower_id,
    l.funded_amount,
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
ORDER BY collateral_gap DESC;

-- -----------------------------------------------------------------------------
-- 3. JOIN + GROUP BY: структура портфеля по целям, рейтингам и статусам
--    за 2017–2018 годы.
-- -----------------------------------------------------------------------------
SELECT
    p.purpose_name,
    g.grade,
    l.status_code,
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
ORDER BY funded_total DESC;

-- -----------------------------------------------------------------------------
-- 4. Оконные функции: ТОП-3 заёмщика в каждом штате по валовому доходу
--    (проценты + поздние сборы + recoveries), по кредитам 2017–2018 годов.
-- -----------------------------------------------------------------------------
WITH borrower_income AS (
    SELECT
        l.borrower_id,
        b.addr_state,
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
    SELECT
        borrower_id,
        addr_state,
        round(gross_income, 2) AS gross_income,
        round(outstanding, 2) AS outstanding,
        RANK() OVER (PARTITION BY addr_state ORDER BY gross_income DESC) AS rn
    FROM borrower_income
)
SELECT *
FROM ranked
WHERE rn <= 3
ORDER BY addr_state, rn;

-- -----------------------------------------------------------------------------
-- 5. Материализованное представление (витрина) и команда обновления.
--    Определение дублирует schema.sql, чтобы раздел этапа 3 был самодостаточным.
-- -----------------------------------------------------------------------------
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_borrower_risk_profile AS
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

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_borrower_risk_profile_borrower_id
    ON mv_borrower_risk_profile (borrower_id);

-- Команда обновления созданной витрины. CONCURRENTLY требует уникальный индекс.
REFRESH MATERIALIZED VIEW CONCURRENTLY mv_borrower_risk_profile;

-- -----------------------------------------------------------------------------
-- 6. Анализ риска по витрине: распределение заёмщиков и непогашенного долга.
-- -----------------------------------------------------------------------------
SELECT
    risk_level,
    count(*) AS borrowers_count,
    round(avg(annual_income), 2) AS avg_income,
    round(sum(total_outstanding), 2) AS outstanding_total
FROM mv_borrower_risk_profile
GROUP BY risk_level
ORDER BY risk_level;

-- -----------------------------------------------------------------------------
-- 7. Полнотекстовый поиск по названию кредита (использует GIN-индекс
--    idx_loans_title_fts).
-- -----------------------------------------------------------------------------
SELECT
    l.loan_id,
    l.listing_title,
    l.funded_amount,
    l.status_code,
    b.addr_state
FROM loans l
JOIN borrowers b USING (borrower_id)
WHERE to_tsvector('english', coalesce(l.listing_title, ''))
      @@ to_tsquery('english', 'small & business')
ORDER BY l.funded_amount DESC
LIMIT 50;

-- -----------------------------------------------------------------------------
-- 8. Оконные функции: помесячная динамика выдач и прирост к предыдущему месяцу.
-- -----------------------------------------------------------------------------
WITH monthly AS (
    SELECT
        date_trunc('month', issue_date)::date AS month,
        count(*) AS loans_count,
        sum(funded_amount) AS funded_total
    FROM loans
    GROUP BY 1
)
SELECT
    month,
    loans_count,
    round(funded_total, 2) AS funded_total,
    LAG(loans_count) OVER (ORDER BY month) AS prev_month_loans,
    round(
        100.0 * (loans_count - LAG(loans_count) OVER (ORDER BY month))
        / NULLIF(LAG(loans_count) OVER (ORDER BY month), 0),
        2
    ) AS growth_pct
FROM monthly
ORDER BY month;

-- -----------------------------------------------------------------------------
-- 9. Анализ списанных кредитов с рейтингами D3–D5: количество, сумма,
--    потеря основного долга и возвраты. Запрос использует индекс
--    idx_loans_status_subgrade(status_code, sub_grade).
-- -----------------------------------------------------------------------------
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
ORDER BY l.sub_grade;

-- -----------------------------------------------------------------------------
-- 10. Пример вызова функции риска для конкретного заёмщика.
--     (ID можно заменить на существующий; ниже — первые 10 заёмщиков.)
-- -----------------------------------------------------------------------------
SELECT
    borrower_id,
    fn_risk_level(borrower_id) AS risk_level
FROM borrowers
ORDER BY borrower_id
LIMIT 10;
