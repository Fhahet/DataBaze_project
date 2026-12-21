# Карта данных проекта «База данных кредитной платформы»

## 1. Источник и правила формирования

**Источник:** Lending Club Loan Data, файл `accepted_2007_to_2018Q4.csv` (Kaggle, лицензия CC0).  
**Объём после очистки:** 2 260 668 кредитов, 151 исходный столбец, период `issue_d` 2007-06 — 2018-12.

Перед загрузкой:
- отброшены 33 служебные строки с нечисловым `id` (`Total amount funded in policy code ...`, `Loans that do not meet the credit policy`) — они не являются кредитами;
- столбец `member_id` не переносится: в фактическом файле он пуст на 100%;
- строки со статусами `Does not meet the credit policy. Status:Fully Paid` и `...:Charged Off` (2 749 строк) сохранены и помечены отдельными кодами статуса `POLICY_FP` / `POLICY_CO`;
- `borrower_id`, `application_id` и `loan_id` в учебной модели совпадают с исходным `id`: в источнике один кредит = один заёмщик, а постоянный идентификатор заёмщика отсутствует;
- ПДн заёмщиков (ФИО, дата рождения, паспорт, телефон, email), залоги, поручители и сотрудники — **синтетические проектные расширения**. Они нужны, чтобы реализовать требования задания (152-ФЗ, залог, поручители). В отчёте и README это указано явно.

**Легенда:** ПДн — персональные данные (152-ФЗ); КТ — коммерческая тайна; О — открытые/справочные данные; В — внутренние/служебные.

## 2. Карта данных по таблицам

| Источник данных | Сущность | Атрибут | Тип данных | Пример значения | Обязательность | Уникальность | Примечание |
|---|---|---|---|---|---|---|---|
| Lending Club: `id` | `borrowers` | `borrower_id` | BIGINT | 68355089 | Да | Да (PK) | Внутренний ключ; 1:1 с `loans.loan_id` в текущей выборке |
| Синтетика | `borrowers` | `first_name` | VARCHAR(60) | Alex | Да | Нет | ПДн (синтетика) |
| Синтетика | `borrowers` | `last_name` | VARCHAR(60) | Smith | Да | Нет | ПДн (синтетика) |
| Синтетика | `borrowers` | `birth_date` | DATE | 1972-04-18 | Да | Нет | ПДн (синтетика) |
| Синтетика | `borrowers` | `passport_no` | VARCHAR(20) | LC00068355089 | Да | Да (UQ) | ПДн (синтетика) |
| Синтетика | `borrowers` | `phone` | VARCHAR(20) | +1-089-355-068 | Да | Нет | ПДн (синтетика) |
| Синтетика | `borrowers` | `email` | VARCHAR(120) | borrower68355089@example.test | Да | Да (UQ) | ПДн (синтетика) |
| Lending Club: `addr_state` | `borrowers` | `addr_state` | CHAR(2) | SD | Да | Нет | Квазиидентификатор; ПДн |
| Lending Club: `zip_code` | `borrowers` | `zip_code` | VARCHAR(10) | 577xx | Нет | Нет | Квазиидентификатор; могут отсутствовать (1 пропуск) |
| Lending Club: `home_ownership` | `borrowers` | `home_ownership` | VARCHAR(10) | MORTGAGE | Да | Нет | КТ/ПДн (имущественное положение) |
| Lending Club: `annual_inc` | `borrowers` | `annual_income` | NUMERIC(14,2) | 65000.00 | Нет | Нет | ПДн (доход); 4 пропуска |
| Lending Club: `emp_title` | `borrowers` | `employment_title` | VARCHAR(160) | Engineer | Нет | Нет | Квазиидентификатор; ПДн; 7,39% пропусков |
| Lending Club: `emp_length` | `borrowers` | `employment_length` | SMALLINT | 10 | Нет | Нет | ПДн; 6,50% пропусков; текст преобразован в годы |
| Lending Club: `verification_status` | `borrowers` | `verification_status` | VARCHAR(20) | Not Verified | Да | Нет | КТ (статус проверки дохода) |
| Система | `borrowers` | `created_at` | TIMESTAMPTZ | 2026-12-20 12:00:00+03 | Да | Нет | В (техническая метка) |
| Lending Club: `fico_range_low` | `credit_profiles` | `fico_low` | SMALLINT | 715 | Да | Нет | ПДн/КТ (кредитный рейтинг) |
| Lending Club: `fico_range_high` | `credit_profiles` | `fico_high` | SMALLINT | 719 | Да | Нет | ПДн/КТ |
| Lending Club: `dti` | `credit_profiles` | `dti` | NUMERIC(7,2) | 16.06 | Нет | Нет | ПДн/КТ (долговая нагрузка); 0,08% пропусков |
| Lending Club: `delinq_2yrs` | `credit_profiles` | `delinq_2yrs` | SMALLINT | 1 | Нет | Нет | ПДн/КТ (просрочки за 2 года) |
| Lending Club: `inq_last_6mths` | `credit_profiles` | `inquiries_6m` | SMALLINT | 4 | Нет | Нет | ПДн/КТ |
| Lending Club: `open_acc` | `credit_profiles` | `open_accounts` | SMALLINT | 6 | Нет | Нет | ПДн/КТ |
| Lending Club: `pub_rec` | `credit_profiles` | `public_records` | SMALLINT | 0 | Нет | Нет | ПДн/КТ (публичные записи) |
| Lending Club: `revol_bal` | `credit_profiles` | `revolving_balance` | NUMERIC(14,2) | 21470.00 | Да | Нет | ПДн/КТ |
| Lending Club: `revol_util` | `credit_profiles` | `revolving_util` | NUMERIC(7,2) | 19.20 | Нет | Нет | ПДн/КТ; 0,08% пропусков |
| Lending Club: `total_acc` | `credit_profiles` | `total_accounts` | SMALLINT | 38 | Нет | Нет | ПДн/КТ |
| Lending Club: `earliest_cr_line` | `credit_profiles` | `earliest_credit_line` | DATE | 1999-12-01 | Нет | Нет | ПДн/КТ; 29 пропусков |
| Lending Club: `id` | `loan_applications` | `application_id` | BIGINT | 68355089 | Да | Да (PK) | Внутренний ключ; 1:1 с кредитом |
| Lending Club: `id` | `loan_applications` | `borrower_id` | BIGINT | 68355089 | Да | Нет | FK → `borrowers` |
| Синтетика: `1 + id % 10` | `loan_applications` | `assigned_officer_id` | SMALLINT | 8 | Да | Нет | FK → `employees`; В |
| Lending Club: `loan_amnt` | `loan_applications` | `requested_amount` | NUMERIC(12,2) | 24700.00 | Да | Нет | КТ |
| Lending Club: `term` | `loan_applications` | `requested_term_months` | SMALLINT | 36 | Да | Нет | КТ; из ` 36 months` |
| Lending Club: `purpose` | `loan_applications` | `purpose_code` | VARCHAR(40) | small_business | Да | Нет | FK → `loan_purposes`; КТ |
| Lending Club: `application_type` | `loan_applications` | `application_type` | VARCHAR(20) | Individual | Да | Нет | КТ/ПДн (совместная заявка) |
| Lending Club: `issue_d` | `loan_applications` | `application_date` | DATE | 2015-12-01 | Да | Нет | Прокси: в источнике нет даты подачи, используется дата выдачи |
| Система | `loan_applications` | `decision` | VARCHAR(10) | APPROVED | Да | Нет | КТ; в источнике только одобренные заявки |
| Lending Club: `issue_d` | `loan_applications` | `decision_date` | DATE | 2015-12-01 | Нет | Нет | КТ; для APPROVED обязательна проверкой |
| Lending Club: `id` | `loans` | `loan_id` | BIGINT | 68355089 | Да | Да (PK) | Внутренний ключ; 1:1 с `application_id` |
| Lending Club: `id` | `loans` | `application_id` | BIGINT | 68355089 | Да | Да (UQ) | FK → `loan_applications` |
| Lending Club: `id` | `loans` | `borrower_id` | BIGINT | 68355089 | Да | Нет | FK → `borrowers` |
| Lending Club: `sub_grade` | `loans` | `sub_grade` | VARCHAR(2) | C1 | Да | Нет | FK → `loan_grade_rates`; КТ |
| Lending Club: `funded_amnt` | `loans` | `funded_amount` | NUMERIC(12,2) | 24700.00 | Да | Нет | КТ |
| Lending Club: `funded_amnt_inv` | `loans` | `investor_funded_amount` | NUMERIC(12,2) | 24700.00 | Да | Нет | КТ |
| Lending Club: `term` | `loans` | `term_months` | SMALLINT | 36 | Да | Нет | КТ; CHECK (36, 60) |
| Lending Club: `int_rate` | `loans` | `interest_rate` | NUMERIC(6,2) | 11.99 | Да | Нет | КТ; % |
| Lending Club: `installment` | `loans` | `installment` | NUMERIC(10,2) | 820.28 | Да | Нет | КТ; ежемесячный платёж |
| Lending Club: `issue_d` | `loans` | `issue_date` | DATE | 2015-12-01 | Да | Нет | КТ; дата выдачи |
| Lending Club: `loan_status` | `loans` | `status_code` | VARCHAR(20) | FULLY_PAID | Да | Нет | FK → `loan_statuses`; КТ |
| Lending Club: `title` | `loans` | `listing_title` | TEXT | Business | Нет | Нет | КТ/квазиидентификатор; 1,03% пропусков; GIN-FTS |
| Lending Club: `out_prncp` | `loan_servicing` | `outstanding_principal` | NUMERIC(14,2) | 0.00 | Да | Нет | КТ; непогашенный основной долг |
| Lending Club: `total_pymnt` | `loan_servicing` | `total_payment` | NUMERIC(14,2) | 28414.24 | Да | Нет | КТ |
| Lending Club: `total_rec_prncp` | `loan_servicing` | `total_principal_received` | NUMERIC(14,2) | 24700.00 | Да | Нет | КТ |
| Lending Club: `total_rec_int` | `loan_servicing` | `total_interest_received` | NUMERIC(14,2) | 3456.24 | Да | Нет | КТ |
| Lending Club: `total_rec_late_fee` | `loan_servicing` | `total_late_fees` | NUMERIC(14,2) | 0.00 | Да | Нет | КТ |
| Lending Club: `recoveries` | `loan_servicing` | `recoveries` | NUMERIC(14,2) | 0.00 | Да | Нет | КТ (возвраты после списания) |
| Lending Club: `collection_recovery_fee` | `loan_servicing` | `collection_recovery_fee` | NUMERIC(14,2) | 0.00 | Да | Нет | КТ (комиссия за взыскание) |
| Lending Club: `last_pymnt_d` | `loan_servicing` | `last_payment_date` | DATE | 2018-11-01 | Нет | Нет | КТ; 2 427 пропусков |
| Lending Club: `last_pymnt_amnt` | `loan_servicing` | `last_payment_amount` | NUMERIC(12,2) | 820.28 | Нет | Нет | КТ |
| Lending Club: `next_pymnt_d` | `loan_servicing` | `next_payment_date` | DATE | 2018-12-01 | Нет | Нет | КТ; 1 345 310 пропусков |
| Синтетика | `collaterals` | `collateral_id` | BIGSERIAL | 1 | Да | Да (PK) | В |
| Синтетика: `id % 100 < 13` | `collaterals` | `loan_id` | BIGINT | 68355077 | Да | Нет | FK → `loans`; уникальность в паре с типом |
| Синтетика: `id % 4` | `collaterals` | `collateral_type_id` | SMALLINT | 2 | Да | Нет | FK → `collateral_types` |
| Синтетика | `collaterals` | `estimated_value` | NUMERIC(14,2) | 17290.00 | Да | Нет | КТ; 70% ≥80% кредита, 30% <80% |
| Синтетика | `collaterals` | `valuation_date` | DATE | 2015-11-15 | Да | Нет | КТ |
| Синтетика | `collaterals` | `valuation_company` | VARCHAR(120) | Northbridge Appraisal | Да | Нет | КТ/ПДн (сторонняя организация) |
| Синтетика: `id % 5 = 0` | `guarantors` | `loan_id` | BIGINT | 68355085 | Да | Нет | FK → `loans` |
| Синтетика | `guarantors` | `guarantor_id` | BIGSERIAL | 1 | Да | Да (PK) | В |
| Синтетика | `guarantors` | `full_name` | VARCHAR(120) | Alex Smith | Да | Нет | ПДн (синтетика) |
| Синтетика | `guarantors` | `birth_date` | DATE | 1968-08-22 | Да | Нет | ПДн (синтетика) |
| Синтетика | `guarantors` | `passport_no` | VARCHAR(20) | GP0000068355085 | Да | Да (UQ) | ПДн (синтетика) |
| Синтетика | `guarantors` | `phone` | VARCHAR(20) | +1-017-113-167 | Да | Нет | ПДн (синтетика) |
| Синтетика | `guarantors` | `email` | VARCHAR(120) | guarantor68355085@example.test | Да | Нет | ПДн (синтетика) |
| Синтетика | `guarantors` | `relationship` | VARCHAR(30) | sibling | Да | Нет | ПДн (родство) |
| Синтетика | `guarantors` | `annual_income` | NUMERIC(14,2) | 65000.00 | Да | Нет | ПДн/КТ |
| Синтетика | `guarantors` | `guarantee_amount` | NUMERIC(14,2) | 14820.00 | Да | Нет | КТ |
| Синтетика | `employees` | `employee_id` | SMALLINT | 3 | Да | Да (PK) | В |
| Синтетика | `employees` | `full_name` | VARCHAR(120) | Sophia Turner | Да | Нет | ПДн (синтетика) |
| Синтетика | `employees` | `position` | VARCHAR(60) | Risk Manager | Да | Нет | В |
| Синтетика | `employees` | `branch` | VARCHAR(80) | Boston | Да | Нет | В |
| Синтетика | `employees` | `email` | VARCHAR(120) | sophia.turner@platform.example | Да | Да (UQ) | ПДн (синтетика) |
| Синтетика | `employees` | `hired_at` | DATE | 2014-01-20 | Да | Нет | В |
| Lending Club: `purpose` | `loan_purposes` | `purpose_code` | VARCHAR(40) | debt_consolidation | Да | Да (PK) | О |
| Справочник | `loan_purposes` | `purpose_name` | VARCHAR(120) | Консолидация задолженности | Да | Нет | О |
| Справочник | `loan_purposes` | `is_business` | BOOLEAN | false | Да | Нет | О |
| Lending Club: `loan_status` | `loan_statuses` | `status_code` | VARCHAR(20) | CHARGED_OFF | Да | Да (PK) | О |
| Справочник | `loan_statuses` | `source_status` | VARCHAR(120) | Charged Off | Да | Да (UQ) | О |
| Справочник | `loan_statuses` | `status_description` | VARCHAR(200) | Списан (charge-off) | Да | Нет | О |
| Справочник | `loan_statuses` | `is_final` | BOOLEAN | true | Да | Нет | О |
| Справочник | `loan_statuses` | `is_default` | BOOLEAN | true | Да | Нет | О |
| Справочник | `loan_statuses` | `is_active` | BOOLEAN | false | Да | Нет | О |
| Lending Club: `sub_grade`/`int_rate` | `loan_grade_rates` | `sub_grade` | VARCHAR(2) | C1 | Да | Да (PK) | О |
| Lending Club: `sub_grade` | `loan_grade_rates` | `grade` | CHAR(1) | C | Да | Нет | О |
| Lending Club: `int_rate` | `loan_grade_rates` | `min_interest_rate` | NUMERIC(6,2) | 6.00 | Да | Нет | О (наблюдаемый минимум) |
| Lending Club: `int_rate` | `loan_grade_rates` | `max_interest_rate` | NUMERIC(6,2) | 14.33 | Да | Нет | О (наблюдаемый максимум) |
| Справочник | `collateral_types` | `collateral_type_id` | SMALLINT | 1 | Да | Да (PK) | О |
| Справочник | `collateral_types` | `type_code` | VARCHAR(30) | real_estate | Да | Да (UQ) | О |
| Справочник | `collateral_types` | `type_name` | VARCHAR(100) | Недвижимость | Да | Нет | О |
| Триггеры | `audit_log` | `audit_id` | BIGSERIAL | 1 | Да | Да (PK) | В |
| Триггеры | `audit_log` | `changed_at` | TIMESTAMPTZ | 2026-12-20 12:05:00+03 | Да | Нет | В |
| Триггеры | `audit_log` | `db_user` | TEXT | credit_operator | Да | Нет | В (актор) |
| Триггеры | `audit_log` | `table_name` | TEXT | borrowers | Да | Нет | В |
| Триггеры | `audit_log` | `operation` | CHAR(1) | U | Да | Нет | В (I/U/D) |
| Триггеры | `audit_log` | `record_pk` | TEXT | 68355089 | Да | Нет | В |
| Триггеры | `audit_log` | `old_data` | JSONB | {"phone": "+1-..."} | Нет | Нет | В/ПДн/КТ; NULL при INSERT |
| Триггеры | `audit_log` | `new_data` | JSONB | {"phone": "+1-..."} | Нет | Нет | В/ПДн/КТ; NULL при DELETE |

## 3. Классификация данных

### Персональные данные (152-ФЗ)

- `borrowers`: ФИО, дата рождения, паспорт, телефон, email, адрес/штат/индекс, доход, сведения о занятости;
- `credit_profiles`: кредитный рейтинг, DTI, просрочки, запросы, счета, остаток и утилизация револьверного долга;
- `guarantors`: ФИО, дата рождения, паспорт, телефон, email, доход, родство, сумма поручительства;
- `employees`: ФИО, email (контактные данные сотрудников);
- `audit_log`: может содержать копии перечисленных данных в `old_data`/`new_data`.

В исходном Lending Club прямых идентификаторов нет (ФИО, паспорт, телефон, email отсутствуют), но есть квазиидентификаторы: `addr_state`, `zip_code`, `annual_inc`, `emp_title`, `emp_length`, FICO, DTI, история просрочек. Синтетические ПДн добавлены для демонстрации требований 152-ФЗ. Они не являются данными реальных лиц.

### Коммерческая тайна

- суммы и сроки кредитов, процентные ставки, ежемесячные платежи, рейтинг/подрейтинг;
- скоринг и кредитный профиль;
- график и фактические суммы платежей, остаток долга, возвраты и комиссии взыскания;
- решения по заявкам, комментарии, история статусов;
- залоги и их оценка, суммы поручительств, финансовые результаты, данные аудита.

### Открытые и справочные данные

- `loan_purposes`, `loan_statuses`, `loan_grade_rates`, `collateral_types`;
- обезличенные агрегаты (распределение риска по штатам, средние ставки по рейтингам, объёмы выдач по годам);
- метаданные о датасете и лицензии.

## 4. Качество данных и принятые решения

| Проблема | Факт | Решение в проекте |
|---|---|---|
| Служебные строки | 33 строки с нечисловым `id` | Отфильтрованы при загрузке по `pd.to_numeric(id)` |
| Пустой `member_id` | 100% NULL | Не используется; `borrower_id` = `id` (1:1) |
| Статусы вне кредитной политики | 2 749 строк | Сохранены, вынесены в `POLICY_FP` / `POLICY_CO` |
| `next_pymnt_d` | 1 345 310 NULL | Разрешён NULL в `loan_servicing` |
| `last_pymnt_d` | 2 427 NULL | Разрешён NULL |
| `earliest_cr_line` | 29 NULL | Разрешён NULL |
| `dti` | 0,08% NULL, значения от -1 до 999 | NULL разрешён; CHECK `-1..999` |
| `annual_inc` | 4 NULL, диапазон 0…110 000 000 | NULL разрешён; CHECK ≥ 0 |
| `zip_code` | 1 NULL | NULL разрешён; CHECK формата `999xx` |
| `emp_title` / `emp_length` | 7,39% / 6,50% NULL | NULL разрешён; `emp_length` преобразован в 0…10 лет |
| `int_rate` | 5,31…30,99% | CHECK 0…50; парсинг `%` |
| `revol_util` | до 892,3% | CHECK 0…1000; NULL разрешён |
| Дубли `id` | нет | `id` используется как PK |
| Залоги и поручители | отсутствуют в источнике | Синтетические расширения; помечены в карте |
