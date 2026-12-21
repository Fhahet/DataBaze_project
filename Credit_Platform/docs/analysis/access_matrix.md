# Матрица доступа и требования к защите данных

Проект: «База данных кредитной платформы».  
Классификация данных — по [карте данных](data_map.md).  
Реализация ролей — в [roles.sql](../../sql/roles.sql).

## 1. Роли пользователей

| Роль PostgreSQL | Назначение | Основные функции в системе |
|---|---|---|
| `credit_analyst` | Кредитный аналитик | Изучает обезличенный портфель, строит агрегаты, оценивает риск по витрине; не видит ФИО, паспорта, телефоны, email |
| `credit_operator` | Кредитный специалист / оператор | Обрабатывает заявки, сверяет данные заёмщика и поручителя, создаёт и обновляет заявки; не удаляет и не меняет кредитные договоры |
| `risk_manager` | Риск-менеджер | Ведёт кредитные профили, залоги, поручителей, обслуживание и договоры; видит витрину риска; не удаляет данные и не читает журнал аудита |
| `credit_committee` | Кредитный комитет | Принимает коллегиальные решения; доступ только на чтение полного портфеля и витрины риска |
| `auditor` | Внутренний аудитор | Проверяет журнал изменений и обезличенные/агрегированные представления; прямой доступ к ПДн-таблицам не имеет |
| `db_admin` | Администратор БД | Управляет схемой, резервным копированием, ролями и техническими объектами; действия администратора должны быть регламентированы и логироваться СУБД |

Роли созданы как `NOLOGIN`-группы: в учебном стенде используется `SET ROLE`, в промышленной эксплуатации им выдаётся членство от LOGIN-учётных записей. Пароли и ключи в репозитории не хранятся.

## 2. Матрица доступа

| Сущность / объект | Категория данных | Роль | Разрешённые операции | Запрещённые операции | Основание ограничения |
|---|---|---|---|---|---|
| `v_borrowers_masked`, `v_guarantors_masked`, `v_loan_portfolio_anonymized`, `v_loan_balance` | ПДн (обезличенные), КТ (агрегированные/псевдонимизированные) | `credit_analyst` | SELECT | INSERT, UPDATE, DELETE; прямой SELECT к `borrowers`, `guarantors`, `credit_profiles`, `loans`, `loan_servicing` | 152-ФЗ: минимизация и обезличивание; 149-ФЗ ст. 16 |
| `v_risk_summary` | Обезличенные агрегаты | `credit_analyst` | SELECT | Изменение любых объектов | 152-ФЗ; принцип минимальных привилегий |
| `borrowers`, `guarantors`, `credit_profiles`, `loans`, `loan_servicing`, `collaterals`, `audit_log` | ПДн / КТ / внутренние | `credit_analyst` | Нет прямого доступа | SELECT, INSERT, UPDATE, DELETE | 152-ФЗ; доступ только через обезличенные VIEW |
| `collateral_types`, `loan_purposes`, `loan_statuses`, `loan_grade_rates` | Открытые справочники | `credit_analyst` | SELECT | INSERT, UPDATE, DELETE | Справочные данные |
| `borrowers`, `guarantors`, `credit_profiles`, `loan_applications`, `loans`, `loan_servicing`, `collaterals`, `employees` | ПДн / КТ / внутренние | `credit_operator` | SELECT; INSERT, UPDATE только для `loan_applications` | DELETE; UPDATE `borrowers`, `guarantors`, `credit_profiles`, `loans`, `loan_servicing`, `collaterals`; доступ к `audit_log` | 152-ФЗ; должностная необходимость; бизнес-правило «оператор не меняет условия договора» |
| `audit_log` | Внутренние; может содержать ПДн/КТ в JSONB | `credit_operator` | Нет доступа | SELECT, INSERT, UPDATE, DELETE | 149-ФЗ; разделение обязанностей |
| Все бизнес-таблицы: `borrowers`, `guarantors`, `credit_profiles`, `loan_applications`, `loans`, `loan_servicing`, `collaterals`, `employees` | ПДн / КТ | `risk_manager` | SELECT; INSERT, UPDATE в `credit_profiles`, `loans`, `loan_servicing`, `collaterals`, `guarantors`, `loan_applications` | DELETE; UPDATE `borrowers`; DDL; SELECT `audit_log` | 152-ФЗ; 149-ФЗ; разграничение риск-менеджмента и аудита |
| `mv_borrower_risk_profile`, `v_risk_summary`, `v_loan_balance` | ПДн/КТ (витрина) | `risk_manager` | SELECT | DELETE, DDL | Необходимость оценки риска; витрина обновляется регламентно |
| `audit_log` | Внутренние | `risk_manager` | Нет доступа | SELECT, INSERT, UPDATE, DELETE | Разделение обязанностей |
| Все бизнес-таблицы, `mv_borrower_risk_profile`, обезличенные VIEW | ПДн / КТ | `credit_committee` | SELECT | INSERT, UPDATE, DELETE, DDL | 152-ФЗ; коллегиальное чтение без изменения |
| `audit_log`, `v_borrowers_masked`, `v_guarantors_masked`, `v_risk_summary`, `v_loan_portfolio_anonymized` | Внутренние, обезличенные ПДн, КТ | `auditor` | SELECT | INSERT, UPDATE, DELETE; прямой SELECT к исходным ПДн-таблицам | 149-ФЗ; внутренний контроль и аудит |
| `collateral_types`, `loan_purposes`, `loan_statuses`, `loan_grade_rates` | Открытые справочники | `auditor` | SELECT | DML | Справочные данные |
| Все объекты схемы `public` | Все | `db_admin` | ALL PRIVILEGES, DDL, управление ролями | Неограниченный доступ не должен использоваться для повседневной работы; действия администратора логируются | 149-ФЗ; регламент администрирования; принцип разделения обязанностей |

### Примечания к матрице

- `credit_operator` видит ПДн заёмщиков и поручителей, поскольку обрабатывает заявки; это ограничено должностной необходимостью и не даёт права менять условия выданного кредита.
- `credit_analyst` не получает даже `SELECT` на `mv_borrower_risk_profile` (там есть доход и индивидуальные финансовые показатели). Аналитик работает с `v_risk_summary` и обезличенными VIEW.
- `auditor` читает `audit_log`, где в `old_data`/`new_data` могут быть ПДн. Доступ к журналу — привилегия внутреннего контроля; журнал не редактируется и хранится отдельно от бизнес-данных.
- `db_admin` не имеет права бесследно изменять данные: включены триггеры аудита, а действия администратора должны логироваться на уровне СУБД. Для production рекомендуется отдельный DBA-логин и запрет прямого доступа к ПДн.

## 3. Требования к защите данных

### 3.1. Обезличивание при выгрузке аналитикам

Для аналитиков и внешних отчётов:
- ФИО заменяются на инициалы/маску (`left(first_name, 1) || '***'`);
- `passport_no`, `phone`, `email` не выгружаются;
- дата рождения заменяется возрастом (`age_years`) или возрастной группой;
- доход заменяется диапазоном (`income_band`);
- `zip_code` без последних цифр (в источнике уже первые 3 цифры);
- идентификаторы заёмщика/кредита — псевдонимизированные (`borrower_id`, `loan_id`), без возможности сопоставить с ФИО через доступные аналитику объекты;
- агрегаты с малыми группами (например, `count < 10`) не выдаются, чтобы исключить реидентификацию;
- для выгрузки в pandas используется только обезличенное представление; экспорт витрины с доходом выполняется только ролью `risk_manager`/`db_admin`.

### 3.2. Журналирование

Триггеры аудита включены на таблицы: `employees`, `borrowers`, `credit_profiles`, `loan_applications`, `loans`, `loan_servicing`, `collaterals`, `guarantors`.
Фиксируются: `db_user` (актор, с учётом `SET ROLE`), `changed_at`, `table_name`, `operation` (`I/U/D`), `record_pk`, `old_data` и `new_data` в JSONB. Для DELETE — `old_data`, для INSERT — `new_data`. Журнал недоступен для изменения ролями, кроме DBA; `auditor` имеет только чтение. Рекомендуется регулярная выгрузка `audit_log` в неизменяемое хранилище (WORM) и контроль доступа к нему.

### 3.3. Шифрование и защита идентификаторов

- канал до СУБД — TLS (`sslmode=require`/`verify-full`);
- диски/резервные копии — шифрование на уровне ОС или СУБД;
- паспортные данные, телефон, email — шифрование на уровне приложения или `pgcrypto` (хранение криптографического хэша/шифротекста); для поиска — нормализованный хэш;
- ключи хранятся в отдельном KMS/секрет-хранилище, не в репозитории и не в SQL;
- `national_id`/паспорт не являются обычным открытым текстом в production-базе; в учебной модели они синтетические.

### 3.4. Рекомендации по резервному копированию и срокам хранения

- ежедневный `pg_dump` схемы и данных (или физическая резервная копия + WAL-архив), проверка восстановления не реже раза в месяц;
- хранение резервных копий в отдельном контуре, доступ только DBA;
- срок хранения данных заёмщика и кредитной истории — в соответствии с внутренним регламентом и требованиями 152-ФЗ; после достижения цели обработки — удаление или обезличивание;
- персональные данные не используются для целей, несовместимых с согласием; при отзыве согласия предусмотрена процедура удаления/обезличивания с сохранением агрегатов;
- `audit_log` хранится не менее срока, установленного регламентом внутреннего контроля (например, 3 года), после чего агрегируется/удаляется по политике.

### 3.5. Права субъекта ПДн и минимизация

- собираются только поля, необходимые для кредитного решения и обслуживания;
- `url`, `desc`, избыточные `hardship_*`/`settlement_*` не загружаются;
- для аналитики используется обезличенная витрина;
- доступ к ПДн выдаётся по заявке и пересматривается при смене должности;
- все действия с ПДн (изменения) фиксируются в `audit_log`.

## 4. Проект ролей PostgreSQL

### 4.1. Схема и базовые правила

```sql
-- Роли созданы как NOLOGIN-группы:
-- credit_analyst, credit_operator, risk_manager,
-- credit_committee, auditor, db_admin.

REVOKE ALL ON SCHEMA public FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO
    credit_analyst, credit_operator, risk_manager,
    credit_committee, auditor, db_admin;
```

### 4.2. Примеры привилегий

```sql
-- Аналитик: только обезличенные представления и агрегаты
GRANT SELECT ON v_borrowers_masked, v_guarantors_masked,
                v_loan_portfolio_anonymized, v_risk_summary
TO credit_analyst;
GRANT EXECUTE ON FUNCTION fn_risk_level(BIGINT) TO credit_analyst;

-- Оператор: заявки — чтение/создание/изменение, без DELETE
GRANT SELECT ON borrowers, guarantors, loan_applications, loans
TO credit_operator;
GRANT INSERT, UPDATE ON loan_applications TO credit_operator;

-- Риск-менеджер: чтение портфеля, изменение риск-профилей и обеспечения
GRANT SELECT ON mv_borrower_risk_profile TO risk_manager;
GRANT INSERT, UPDATE ON credit_profiles, collaterals, guarantors, loans
TO risk_manager;

-- Аудитор: только журнал и обезличенные/агрегированные представления
GRANT SELECT ON audit_log, v_borrowers_masked, v_guarantors_masked,
                v_risk_summary, v_loan_portfolio_anonymized
TO auditor;
```

### 4.3. Обоснование выбора ролей

- **`credit_analyst`** — типовой аналитический доступ; отделение от сырых ПДн через VIEW соответствует принципу минимизации 152-ФЗ и позволяет строить отчёты без раскрытия личности.
- **`credit_operator`** — роль обслуживания заявок; не может менять условия кредита, удалять данные и читать журнал аудита, что исключает манипуляции с договорами.
- **`risk_manager`** — роль владельца кредитного риска; имеет право менять кредитный профиль, обеспечение и поручительство, но не удалять данные и не читать аудит (разделение обязанностей).
- **`credit_committee`** — только чтение для коллегиального решения; не изменения.
- **`auditor`** — независимый контроль; видит журнал изменений и обезличенные данные, но не может изменять данные.
- **`db_admin`** — техническое администрирование; ограничено регламентом и отдельными учётными записями.

## 5. Демонстрация запретов

Проверки выполняются под `postgres` с `SET ROLE`:

```sql
SET ROLE credit_analyst;
-- Ошибка: permission denied for table borrowers
SELECT * FROM borrowers;

-- Разрешено:
SELECT count(*) FROM v_borrowers_masked;
SELECT * FROM v_risk_summary LIMIT 10;

SET ROLE auditor;
-- Ошибка: нет права UPDATE на audit_log
UPDATE audit_log SET new_data = '{}' WHERE audit_id = 1;
```

Ожидаемые сообщения СУБД: `permission denied for table borrowers`, `permission denied for table audit_log`. Фактические результаты проверки приведены в README.
