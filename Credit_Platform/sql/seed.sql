-- =============================================================================
-- Справочные данные для проекта «База данных кредитной платформы».
-- Фактические 2 260 668 кредитов загружаются скриптом python/load_lending_club.py
-- (он читает accepted_2007_to_2018Q4.csv, отбрасывает 33 служебные строки и
-- формирует нормализованные таблицы).
-- =============================================================================

BEGIN;

INSERT INTO employees (employee_id, full_name, position, branch, email, hired_at) VALUES
    (1,  'Emily Carter',   'Loan Officer',        'New York',      'emily.carter@platform.example',   DATE '2015-03-02'),
    (2,  'Daniel Brooks',  'Loan Officer',        'Chicago',       'daniel.brooks@platform.example',  DATE '2016-07-18'),
    (3,  'Sophia Turner',  'Risk Manager',        'Boston',        'sophia.turner@platform.example',  DATE '2014-01-20'),
    (4,  'Michael Reed',   'Loan Officer',        'San Francisco', 'michael.reed@platform.example',   DATE '2017-05-11'),
    (5,  'Olivia Grant',   'Credit Committee',    'New York',      'olivia.grant@platform.example',   DATE '2013-09-09'),
    (6,  'James Cooper',   'Collections Officer', 'Dallas',        'james.cooper@platform.example',   DATE '2018-02-05'),
    (7,  'Laura Bennett',  'Loan Officer',        'Miami',         'laura.bennett@platform.example',  DATE '2016-11-28'),
    (8,  'Robert Hayes',   'Risk Manager',        'Chicago',       'robert.hayes@platform.example',   DATE '2015-06-15'),
    (9,  'Anna Foster',    'Credit Committee',    'Boston',        'anna.foster@platform.example',    DATE '2014-10-01'),
    (10, 'David Price',    'Collections Officer', 'San Francisco', 'david.price@platform.example',    DATE '2019-01-14')
ON CONFLICT (employee_id) DO NOTHING;

INSERT INTO collateral_types (collateral_type_id, type_code, type_name) VALUES
    (1, 'real_estate', 'Недвижимость'),
    (2, 'vehicle',     'Транспортное средство'),
    (3, 'deposit',     'Денежный депозит'),
    (4, 'equipment',   'Оборудование')
ON CONFLICT (collateral_type_id) DO NOTHING;

INSERT INTO loan_purposes (purpose_code, purpose_name, is_business) VALUES
    ('debt_consolidation', 'Консолидация задолженности',   FALSE),
    ('credit_card',        'Погашение кредитной карты',    FALSE),
    ('home_improvement',   'Ремонт жилья',                 FALSE),
    ('other',              'Прочее',                       FALSE),
    ('major_purchase',     'Крупная покупка',              FALSE),
    ('medical',            'Медицинские расходы',          FALSE),
    ('small_business',     'Малый бизнес',                 TRUE),
    ('car',                'Автомобиль',                   FALSE),
    ('vacation',           'Отпуск',                       FALSE),
    ('moving',             'Переезд',                      FALSE),
    ('house',              'Дом',                          FALSE),
    ('wedding',            'Свадьба',                      FALSE),
    ('renewable_energy',   'Возобновляемая энергия',       TRUE),
    ('educational',        'Образование',                  FALSE)
ON CONFLICT (purpose_code) DO NOTHING;

INSERT INTO loan_statuses
    (status_code, source_status, status_description, is_final, is_default, is_active)
VALUES
    ('FULLY_PAID',   'Fully Paid',                                              'Полностью погашен',                    TRUE,  FALSE, FALSE),
    ('CURRENT',      'Current',                                                 'Текущий',                              FALSE, FALSE, TRUE),
    ('CHARGED_OFF',  'Charged Off',                                             'Списан (charge-off)',                   TRUE,  TRUE,  FALSE),
    ('LATE_31_120',  'Late (31-120 days)',                                      'Просрочка 31–120 дней',                FALSE, FALSE, TRUE),
    ('GRACE',        'In Grace Period',                                         'Льготный период',                      FALSE, FALSE, TRUE),
    ('LATE_16_30',   'Late (16-30 days)',                                       'Просрочка 16–30 дней',                 FALSE, FALSE, TRUE),
    ('POLICY_FP',    'Does not meet the credit policy. Status:Fully Paid',       'Вне кредитной политики: погашен',      TRUE,  FALSE, FALSE),
    ('POLICY_CO',    'Does not meet the credit policy. Status:Charged Off',      'Вне кредитной политики: списан',       TRUE,  TRUE,  FALSE),
    ('DEFAULT',      'Default',                                                 'Дефолт',                               FALSE, TRUE,  FALSE)
ON CONFLICT (status_code) DO NOTHING;

-- Наблюдаемые диапазоны процентных ставок по подрейтингам (min/max int_rate).
INSERT INTO loan_grade_rates (sub_grade, grade, min_interest_rate, max_interest_rate) VALUES
    ('A1', 'A',  5.31,  7.37),
    ('A2', 'A',  5.79,  7.68),
    ('A3', 'A',  6.00,  8.00),
    ('A4', 'A',  6.00,  9.32),
    ('A5', 'A',  6.00,  9.63),
    ('B1', 'B',  6.00, 11.49),
    ('B2', 'B',  6.00, 11.48),
    ('B3', 'B',  6.00, 12.12),
    ('B4', 'B',  6.00, 13.11),
    ('B5', 'B',  6.00, 14.09),
    ('C1', 'C',  6.00, 14.33),
    ('C2', 'C',  6.00, 15.31),
    ('C3', 'C',  6.00, 15.80),
    ('C4', 'C',  6.00, 16.29),
    ('C5', 'C',  6.00, 17.27),
    ('D1', 'D',  6.00, 17.97),
    ('D2', 'D',  6.00, 18.94),
    ('D3', 'D',  6.00, 19.92),
    ('D4', 'D',  6.00, 20.89),
    ('D5', 'D',  6.00, 22.35),
    ('E1', 'E',  6.00, 23.40),
    ('E2', 'E',  6.00, 24.37),
    ('E3', 'E',  6.00, 25.34),
    ('E4', 'E',  6.00, 26.31),
    ('E5', 'E',  6.00, 27.27),
    ('F1', 'F',  6.00, 28.72),
    ('F2', 'F',  6.00, 29.69),
    ('F3', 'F',  6.00, 30.17),
    ('F4', 'F',  6.00, 30.65),
    ('F5', 'F',  6.00, 30.75),
    ('G1', 'G',  6.00, 30.79),
    ('G2', 'G',  6.00, 30.84),
    ('G3', 'G',  6.00, 30.89),
    ('G4', 'G',  6.00, 30.94),
    ('G5', 'G',  6.00, 30.99)
ON CONFLICT (sub_grade) DO NOTHING;

COMMIT;
