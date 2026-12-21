# База данных кредитной платформы

Групповой проект по дисциплине «Базы данных».  
**Тема:** «База данных кредитной платформы».  
**Датасет:** [Lending Club Loan Data](https://www.kaggle.com/datasets/wordsforthewise/lending-club) (Kaggle, лицензия **CC0: Public Domain**).  
**СУБД:** PostgreSQL 16.

Проект реализует полный цикл: анализ предметной области → карта данных → ER-модель → DDL → загрузка 2,26 млн кредитов → аналитические запросы → PL/pgSQL-функции и триггеры → роли PostgreSQL → Python-доступ → EXPLAIN ANALYZE и оптимизация.

Пояснительная записка: [report.pdf](report.pdf).  
Карта данных: [docs/analysis/data_map.md](docs/analysis/data_map.md).  
Матрица доступа: [docs/analysis/access_matrix.md](docs/analysis/access_matrix.md).  
ER-диаграмма: [docs/diagrams/er_diagram.png](docs/diagrams/er_diagram.png).  
Схема потоков данных: [docs/analysis/data_flow.png](docs/analysis/data_flow.png).

---

## 1. Состав группы и зоны ответственности

| Роль | Ответственность |
|---|---|
| Аналитик | Выбор и анализ датасета, карта данных, классификация ПДн/коммерческой тайны, матрица доступа, аналитические запросы |
| Администратор | DDL, индексы, PL/pgSQL-функции, триггеры, роли и права, статистика PostgreSQL, EXPLAIN ANALYZE |
| Разработчик | Python-загрузка данных, доступ к БД, транзакции, выгрузка витрины, batch-загрузка, проверки качества, сборка отчёта |

Имена участников: аналитик — ____________, администратор — ____________, разработчик — ____________.  
Группа: ____________.

---

## 2. Датасет и его происхождение

| Параметр | Значение |
|---|---|
| Файл | `accepted_2007_to_2018Q4.csv` (в архиве — `.csv.gz`) |
| Строк в исходном файле | 2 260 701, включая 33 служебные строки |
| Реальных кредитов | **2 260 668** |
| Столбцов | 151 |
| Период | 2007-06 — 2018-12 (2018Q4) |
| Залоги, поручители, ПДн, сотрудники | **Синтетические проектные расширения** (в исходном датасете отсутствуют) |
| Лицензия | CC0 1.0 Public Domain |

Проверка фактического файла:
- 33 строки с нечисловым `id` — итоги `Total amount funded in policy code ...` и `Loans that do not meet the credit policy`; они отфильтрованы;
- `member_id` пуст на 100%, поэтому не используется как ключ заёмщика; `borrower_id` = `id` кредита;
- 2 749 строк со статусами `Does not meet the credit policy...` сохранены и помечены кодами `POLICY_FP` / `POLICY_CO`;
- дублей `id` нет; `issue_d` — 2007-06…2018-12.

Исходный CSV не коммитится в репозиторий: он указан в `.gitignore`; в репозитории находятся скрипт загрузки и документация.

---

## 3. Предметная область

Lending Club — P2P-платформа розничного кредитования. Заёмщик подаёт заявку на потребительский кредит, платформа оценивает кредитоспособность, присваивает рейтинг и ставку, инвесторы финансируют кредит, затем платформа обслуживает долг. Система автоматизирует приём заявок, скоринг, одобрение/отказ, выдачу, ведение договора, учёт платежей, работу с просрочками, взыскание и списание.

Пользователи: заёмщик, инвестор, кредитный аналитик, риск-менеджер, кредитный комитет, оператор, коллектор, внутренний аудитор, администратор БД. На основе данных принимаются решения об одобрении заявки, сумме, сроке и ставке, уровне риска, обеспечении, плане взыскания и доходности портфеля.

В проектной модели дополнительно представлены залоги, поручители и сотрудники; это синтетические расширения, явно помеченные в карте данных.

---

## 4. Модель данных

База содержит **13 таблиц**:

| Таблица | Назначение | Строк |
|---|---|---:|
| `borrowers` | Заёмщики, ПДн, доход, занятость | 2 260 668 |
| `credit_profiles` | Кредитный профиль (FICO, DTI, просрочки) | 2 260 668 |
| `loan_applications` | Одобренные заявки | 2 260 668 |
| `loans` | Кредитные договоры | 2 260 668 |
| `loan_servicing` | Обслуживание: остаток, платежи, возвраты | 2 260 668 |
| `collaterals` | Залоги (синтетика) | 291 157 |
| `guarantors` | Поручители (синтетика, ПДн) | 452 681 |
| `employees` | Сотрудники (синтетика) | 10 |
| `loan_purposes` | Справочник целей | 14 |
| `loan_statuses` | Справочник статусов | 9 |
| `loan_grade_rates` | Подрейтинги и диапазоны ставок | 35 |
| `collateral_types` | Виды обеспечения | 4 |
| `audit_log` | Журнал аудита | 19 (после тестов) |

Основные связи:
- `borrowers` 1:1 `credit_profiles`;
- `borrowers` 1:N `loan_applications` и `loans` (в фактической выборке 1:1, так как в источнике нет постоянного ID заёмщика);
- `loan_applications` 1:1 `loans`;
- `loans` 1:1 `loan_servicing`;
- `loans` 1:N `collaterals`, `guarantors`;
- `employees` 1:N `loan_applications`;
- справочники `loan_purposes`, `loan_statuses`, `loan_grade_rates`, `collateral_types` — 1:N к соответствующим таблицам.

ER-диаграмма:

![ER-диаграмма](docs/diagrams/er_diagram.png)

Полная версия — [docs/diagrams/er_diagram.png](docs/diagrams/er_diagram.png).

Схема приведена к 3НФ: повторяющиеся справочные значения вынесены в отдельные таблицы, атрибуты зависят только от первичного ключа сущности; 1:1-расширения (`credit_profiles`, `loan_servicing`) отделены от основных договоров. Синтетические таблицы (`collaterals`, `guarantors`, `employees`) не выдаются за исходные данные.

DDL, ограничения и индексы — [sql/schema.sql](sql/schema.sql).  
Ограничения: `PRIMARY KEY`, `FOREIGN KEY`, `NOT NULL`, `UNIQUE`, `CHECK` (суммы, ставки, сроки, DTI, FICO, статусы, форматы кодов, даты).  
Индексы: B-tree, BRIN, GIN, частичный индекс.

---

## 5. Быстрый старт

Требования: Docker (или PostgreSQL 16), Python 3.11+, пакеты из `python/requirements.txt`.

```bash
# 1. Поднять PostgreSQL (порт 55432, чтобы не конфликтовать с локальным 5432)
docker compose up -d

# 2. Установить Python-зависимости
python -m pip install -r python/requirements.txt

# 3. Создать схему и справочники
docker compose exec -T postgres psql -U postgres -d lending_club -v ON_ERROR_STOP=1 -f - < sql/schema.sql
docker compose exec -T postgres psql -U postgres -d lending_club -v ON_ERROR_STOP=1 -f - < sql/seed.sql

# 4. Загрузить 2 260 668 кредитов (нужен accepted_2007_to_2018Q4.csv в корне)
python python/load_lending_club.py --port 55432

# 5. Создать функции, триггеры, витрину и роли
docker compose exec -T postgres psql -U postgres -d lending_club -v ON_ERROR_STOP=1 -f - < sql/triggers_functions.sql
docker compose exec -T postgres psql -U postgres -d lending_club -v ON_ERROR_STOP=1 -f - < sql/queries.sql
docker compose exec -T postgres psql -U postgres -d lending_club -v ON_ERROR_STOP=1 -f - < sql/roles.sql

# 6. Проверить Python-доступ
python python/db_access.py query-borrower 68355089 --port 55432 --role credit_analyst
python python/db_access.py quality --port 55432
```

Порядок важен: загрузка данных выполняется до создания триггеров (исторический портфель содержит 51 835 кредитов, нарушающих новое правило 50% дохода), а `queries.sql` обновляет материализованное представление.

Если используется собственный PostgreSQL, замените `--port 55432` и параметры подключения на свои. Параметры также читаются из `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`; пример — в `.env.example`.

---

## 6. Аналитические запросы

Файл: [sql/queries.sql](sql/queries.sql). Реализованы 8 аналитических запросов, а также создание/обновление витрины и пример вызова функции.

| № | Запрос | Что решает |
|---|---|---|
| 1 | CTE + JOIN | ТОП-5 заёмщиков по чистой прибыли за 2018 год и непогашенный долг |
| 2 | Подзапрос | Кредиты, где залог < 80% суммы кредита |
| 3 | JOIN + GROUP BY | Портфель по целям, рейтингам и статусам за 2017–2018 |
| 4 | Оконные функции | ТОП-3 заёмщика в каждом штате по валовому доходу |
| 5 | MATERIALIZED VIEW | Витрина заёмщика: доход, DTI, нагрузка, риск; `REFRESH` |
| 6 | GROUP BY по витрине | Распределение риска и непогашенного долга |
| 7 | GIN / полнотекстовый поиск | Поиск кредитов с названием «small business» |
| 8 | Оконные функции `LAG` | Помесячная динамика выдач |
| 9 | JOIN + GROUP BY | Списания D3–D5: сумма, потеря основного долга, recoveries |
| 10 | Вызов функции | Пример `fn_risk_level(borrower_id)` |

Методика «последнего года»: в исходном датасете нет помесячной истории платежей, есть только накопленные итоги по кредиту. Поэтому для запроса 1 «последний год» — это когорта кредитов, выданных в 2018 году (последний полный год данных). Это зафиксировано в комментариях и в отчёте.

Пример результата запроса 1:

| borrower_id | Штат | Чистая прибыль | Непогашенный долг |
|---:|---|---:|---:|
| 127591084 | GA | 12 794,95 | 35 628,26 |
| 126689714 | NY | 12 213,84 | 34 470,34 |
| 128143959 | WI | 12 042,96 | 35 232,17 |
| 129257473 | CA | 11 757,96 | 35 404,47 |
| 129085503 | CA | 11 745,88 | 31 156,57 |

Другие проверенные результаты: залоговое покрытие < 80% — 84 171 кредит; поиск `small & business` — 829 кредитов; распределение риска по витрине: HIGH — 273 739, MEDIUM — 126 364, LOW — 1 860 565 заёмщиков.

Витрина: `mv_borrower_risk_profile` (2 260 668 строк), обновление:

```sql
REFRESH MATERIALIZED VIEW CONCURRENTLY mv_borrower_risk_profile;
```

---

## 7. Функции, процедуры и триггеры

Файл: [sql/triggers_functions.sql](sql/triggers_functions.sql).

### 7.1. Функция риска

`fn_risk_level(p_borrower_id BIGINT) RETURNS TEXT` — `HIGH` / `MEDIUM` / `LOW`:
- долговая нагрузка = сумма ежемесячных платежей по активным кредитам / (годовой доход / 12);
- дефолт → `HIGH`;
- доход NULL/0 → `HIGH`;
- нагрузка > 0,5 → `HIGH`;
- нагрузка > 0,3 или `delinq_2yrs > 1` → `MEDIUM`;
- иначе `LOW`.

Проверка: заёмщики 56121, 70000, 54734 дают `HIGH`, `MEDIUM`, `LOW` соответственно и совпадают с уровнем в витрине. Функция `SECURITY DEFINER`, чтобы аналитик мог получить только уровень риска без доступа к исходным таблицам.

### 7.2. Триггер ограничения 50% дохода

`BEFORE INSERT OR UPDATE ON loans` — `trg_loans_limit`:
- для `INSERT` проверяет всегда;
- для `UPDATE` — при изменении `funded_amount` или `borrower_id` (обновление статуса исторического кредита не блокируется);
- при нарушении выбрасывает ошибку.

Фактическая проверка: попытка под `risk_manager` обновить кредит 55521 (годовой доход 30 000) на сумму 18 000:

```text
ERROR: Сумма кредита 18000.00 превышает 50% годового дохода заёмщика 55521 (максимум 15000.000)
```

Исторических кредитов, которые не проходят новое правило, — 51 835. Поэтому данные загружаются до включения триггера; это осознанное решение (правило действует для новых и изменяемых по сумме договоров).

### 7.3. Триггеры аудита

Триггеры `trg_audit_*` на таблицах `employees`, `borrowers`, `credit_profiles`, `loan_applications`, `loans`, `loan_servicing`, `collaterals`, `guarantors`:
- `AFTER INSERT OR UPDATE OR DELETE`;
- запись в `audit_log`: `db_user`, `changed_at`, `table_name`, `operation`, `record_pk`, `old_data`, `new_data`;
- старые/новые данные — в JSONB;
- актор определяется с учётом `SET ROLE`; функции `SECURITY DEFINER`, чтобы бизнес-роли не получали прямой `INSERT` в журнал.

Проверка аудита: под `credit_operator` выполнено обновление заявки 145647287; в журнале появляется запись с `db_user = credit_operator`, `table_name = loan_applications`, `operation = U`, старыми и новыми данными. Тестовая транзакция была откатана. В итоговой базе есть 19 записей аудита от демонстрационного платежа и batch-загрузки (включая идемпотентный повтор и удаление тестовых строк).

### 7.4. Статистика и расширения

Установлено расширение **`pg_stat_statements` 1.10** (через `shared_preload_libraries`). Встроенные представления `pg_stat_user_tables`, `pg_stat_user_indexes`, `pg_statio_user_tables` расширений не требуют.

Файл запросов диагностики: [sql/monitoring.sql](sql/monitoring.sql).  
Результат снимка: [docs/monitoring_report.txt](docs/monitoring_report.txt).

---

## 8. Роли и разграничение доступа

Файл: [sql/roles.sql](sql/roles.sql). Созданы 6 ролей (`NOLOGIN`-группы; в production к ним подключаются LOGIN-пользователи):

| Роль | Права |
|---|---|
| `credit_analyst` | Только обезличенные VIEW, агрегаты, справочники и `fn_risk_level`; нет доступа к `borrowers`, `guarantors`, `credit_profiles`, `loans`, `audit_log`, `mv_borrower_risk_profile` |
| `credit_operator` | Чтение заёмщиков, поручителей, заявок, договоров; INSERT/UPDATE только `loan_applications`; нет DELETE и аудита |
| `risk_manager` | Чтение портфеля и витрины; INSERT/UPDATE кредитных профилей, договоров, обслуживания, залогов, поручителей, заявок; нет DELETE и доступа к аудиту |
| `credit_committee` | Чтение полного портфеля, витрины и обезличенных VIEW; нет DML |
| `auditor` | Чтение `audit_log`, обезличенных и агрегированных VIEW; нет доступа к исходным ПДн-таблицам и DML |
| `db_admin` | Администрирование схемы и данных |

Матрица доступа и требования 152-ФЗ: [docs/analysis/access_matrix.md](docs/analysis/access_matrix.md).

Демонстрация запретов (фактические сообщения):

| Роль | Операция | Результат |
|---|---|---|
| `credit_analyst` | `SELECT * FROM borrowers` | `permission denied for table borrowers` |
| `credit_analyst` | `SELECT * FROM mv_borrower_risk_profile` | `permission denied for materialized view mv_borrower_risk_profile` |
| `credit_operator` | `DELETE FROM loan_applications` | `permission denied for table loan_applications` |
| `risk_manager` | `DELETE FROM loans` | `permission denied for table loans` |
| `credit_committee` | `UPDATE loans ...` | `permission denied for table loans` |
| `auditor` | `UPDATE audit_log ...` | `permission denied for table audit_log` |

При этом `credit_analyst` успешно читает `v_borrowers_masked`, `v_risk_summary` и вызывает `fn_risk_level`; `auditor` читает `audit_log`. ПДн поручителей аналитик видит только через `v_guarantors_masked`. Результаты тестов сохранены в [docs/test_results.json](docs/test_results.json).

---

## 9. Python-доступ

### 9.1. `python/db_access.py`

```bash
# Параметризованный SELECT по borrower_id
python python/db_access.py query-borrower 68355089 --port 55432

# То же под обезличенной ролью
python python/db_access.py query-borrower 68355089 --port 55432 --role credit_analyst

# Транзакционное обновление; при ошибке — откат
python python/db_access.py apply-payment 66128 1.00 --port 55432

# Выгрузка витрины в pandas и CSV
python python/db_access.py export-mv --port 55432 --out exports/mv_borrower_risk_profile.csv

# Batch-загрузка через staging + upsert
python python/db_access.py batch --port 55432

# Проверки качества
python python/db_access.py quality --port 55432
```

Проверено:
- `apply-payment 66128 1.00` — успешно, остаток 5 815,31 → 5 814,31; создана запись аудита;
- `apply-payment 54734 100.00` — ошибка «Сумма платежа 100.0 превышает остаток 0.00», транзакция откатана, данные не изменены;
- `export-mv` — 2 260 668 строк, 12 колонок, CSV 144,3 МБ;
- `batch` — 3 заёмщика и 3 заявки; повторный запуск не создаёт дублей (idempotent upsert); тестовые строки затем удалены, чтобы сохранить базовые 2 260 668 кредитов.

Паттерн работы с СУБД: **staging → target с идемпотентным upsert и версионированием через журнал загрузки** (фактически — staging-таблицы и повторяемый CSV-процесс). Большой датасет загружается отдельным скриптом [python/load_lending_club.py](python/load_lending_club.py): `pandas` читает CSV частями, `COPY` пишет в `stg_loans` (UNLOGGED), затем одна транзакция раскладывает данные по нормализованным таблицам. Служебные строки и `member_id` отбрасываются, ПДн/залоги/поручители генерируются детерминированно.

### 9.2. Результаты проверок качества

Файл: [docs/data_quality_report.txt](docs/data_quality_report.txt).

| Проверка | Значение |
|---|---:|
| Служебных строк отброшено при загрузке | 33 |
| Строк вне кредитной политики | 2 749 |
| Дубли по ключевым полям (passport, email, application_id, loan_id и др.) | 0 |
| Кредиты за пределами 2007–2018 | 0 |
| Заёмщики с `annual_income` NULL или 0 | 1 671 |
| Кредиты, нарушающие правило 50% дохода (исторические) | 51 835 |
| Залоги с покрытием < 80% | 84 171 |

Пропуски: `annual_income` — 4; `zip_code` — 1; `employment_title` — 7,39%; `employment_length` — 6,50%; `dti` — 0,08%; `revolving_util` — 0,08%; `next_payment_date` — 59,51%; `last_payment_date` — 0,11%; `listing_title` — 1,03%. Для nullable-полей это разрешено схемой и зафиксировано в карте данных.

---

## 10. Оптимизация и EXPLAIN ANALYZE

Методика: `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`, предварительно `DISCARD PLANS` и `SET plan_cache_mode = force_custom_plan`. Фаза **before** выполнена после удаления 21 вторичного индекса из блока `INDEXES` в `schema.sql`; фаза **after** — после их пересоздания. Полные планы сохранены в [docs/explain_before.json](docs/explain_before.json) и [docs/explain_after.json](docs/explain_after.json).

| Запрос | Индекс | Время до, мс | Время после, мс | Сканирование до → после |
|---|---|---:|---:|---|
| Q1. ТОП-5 по прибыли за 2018 | `idx_loans_issue_date_btree`, `idx_loans_issue_date_brin` | 2 694,8 | 2 560,8 | Seq Scan → Seq Scan |
| Q2. Залог < 80% | `idx_collaterals_loan`, PK `loans` | 694,8 | 649,2 | Seq Scan + Index Scan → Seq Scan + Index Scan |
| Q7. FTS `small & business` | `idx_loans_title_fts` (GIN) | 1 409,9 | **2,8** | Seq Scan → Bitmap Index Scan + Bitmap Heap Scan |
| Q8. Помесячная динамика | `idx_loans_issue_date_btree` | 339,5 | 324,2 | Seq Scan → Seq Scan |
| Q9. Списания D3–D5 | `idx_loans_status_subgrade` (B-tree) | 254,7 | **167,5** | Seq Scan → Bitmap Index Scan + Bitmap Heap Scan + Seq Scan |

Ускорение: Q7 — примерно в 500 раз; Q9 — примерно в 1,5 раза. Для Q1, Q2 и Q8 планы не изменились: запросы читают большую долю таблиц или агрегируют весь портфель; оптимизатор оставляет Seq Scan, и это ожидаемо. Дополнительно измерялись Q3 (2 003,4 → 1 835,2 мс) и Q4 (4 540,1 → 4 309,8 мс); их планы также остались последовательными сканами, что является осмысленным выводом о границах применимости индексов. 

Применённая оптимизация — **индексы** (B-tree, BRIN, GIN, частичный). Индексы Q7/Q9 дали основной эффект. В качестве следующего шага можно применить партицирование `loans` по году выдачи и/или материализовать тяжёлые агрегаты.

---

## 11. Статистика использования таблиц

Снимок — [docs/monitoring_report.txt](docs/monitoring_report.txt), запросы — [sql/monitoring.sql](sql/monitoring.sql).

Расширение: `pg_stat_statements` 1.10. Встроенные представления `pg_stat_user_tables`, `pg_stat_user_indexes`, `pg_statio_user_tables` использованы без дополнительных расширений.

### Размеры (после загрузки)

| Объект | Таблица | Индексы | Всего |
|---|---:|---:|---:|
| `borrowers` | 393 MB | 396 MB | 789 MB |
| `loans` | 265 MB | 229 MB | 494 MB |
| `loan_applications` | 228 MB | 128 MB | 355 MB |
| `mv_borrower_risk_profile` | 205 MB | 132 MB | 337 MB |
| `loan_servicing` | 206 MB | 99 MB | 304 MB |
| `credit_profiles` | 165 MB | 128 MB | 293 MB |
| `guarantors` | 68 MB | 61 MB | 129 MB |
| `collaterals` | 22 MB | 26 MB | 49 MB |

Размер базы — около 2,76 ГБ.

### Самые частые запросы (после рабочей нагрузки)

По `pg_stat_statements`: внутренние SELECT функции `fn_risk_level` (по 25 вызовов), обезличенный запрос заёмщика (10 вызовов), полный запрос заёмщика (5 вызовов). Внутренние запросы — это проверка дохода, суммы платежей по активным кредитам и `delinq_2yrs`; они появляются из-за вызова функции риска.

### Самые ресурсоёмкие запросы

| Операция | Вызовов | Всего, мс |
|---|---:|---:|
| `REFRESH MATERIALIZED VIEW CONCURRENTLY mv_borrower_risk_profile` | 1 | 32 508,7 |
| Запрос Q4 (оконный рейтинг по штатам) | 1 | 4 943,2 |
| Запрос Q1 (ТОП-5 по прибыли) | 1 | 2 260,5 |
| Запрос Q3 (портфель по целям/рейтингам) | 1 | 1 624,7 |
| Запрос Q2 (залог < 80%) | 1 | 613,6 |
| Запрос Q8 (динамика выдач) | 1 | 286,2 |
| Запрос Q9 (списания D3–D5) | 1 | 122,0 |
| Q7 (FTS) | 1 | 4,1 |

Выборка `pg_stat_user_tables` показывает, что последовательные сканирования остаются у `loans`, `borrowers`, `loan_servicing`; это согласуется с планами Q1/Q2/Q3/Q4/Q8. Индексные сканирования массово идут по PK- и FK-индексам при соединениях и проверках ссылочной целостности.

---

## 12. Структура репозитория

```text
.
├── docs/
│   ├── analysis/
│   │   ├── data_map.md
│   │   ├── access_matrix.md
│   │   ├── data_flow.png
│   │   ├── data_quality_report.txt
│   │   ├── dataset_selection.md
│   │   └── monitoring_report.txt
│   ├── diagrams/
│   │   └── er_diagram.png
│   ├── explain_before.json
│   ├── explain_after.json
│   └── test_results.json
├── sql/
│   ├── schema.sql
│   ├── seed.sql
│   ├── queries.sql
│   ├── triggers_functions.sql
│   ├── roles.sql
│   └── monitoring.sql
├── python/
│   ├── db_access.py
│   ├── load_lending_club.py
│   └── requirements.txt
├── scripts/
│   ├── make_diagrams.py
│   ├── benchmark.py
│   └── test_db.py
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
└── report.pdf
```

Дополнительно в корне может находиться исходный `accepted_2007_to_2018Q4.csv` (не коммитится).

---

## 13. Ограничения и направления развития

1. В исходном датасете нет постоянного идентификатора заёмщика: `member_id` пуст; в текущей выборке один кредит = один заёмщик. Схема поддерживает 1:N, но для повторных заёмщиков нужна отдельная синтетическая или внешняя идентификация.
2. Нет помесячной истории платежей: «последний год» в Q1 трактуется как когорта 2018 года; для точного расчёта за 12 месяцев потребуется таблица платежей с датами.
3. Залоги, поручители, ПДн и сотрудники — синтетические; их нельзя использовать как реальные сведения о людях.
4. Не загружались поля `url`, `desc`, `hardship_*`, `settlement_*`; это уменьшает риск утечки и объём данных.
5. Для production рекомендуется: TLS, шифрование/хеширование ПДн, отдельный DBA-логин, регулярные резервные копии и проверка восстановления, WORM-хранение `audit_log`, партицирование `loans` по году, реплика для аналитики.

---

## 14. Источники

- Kaggle: Lending Club Loan Data — https://www.kaggle.com/datasets/wordsforthewise/lending-club (CC0).
- PostgreSQL 16 Documentation — https://www.postgresql.org/docs/16/.
- Федеральный закон от 27.07.2006 № 152-ФЗ «О персональных данных».
- Федеральный закон от 27.07.2006 № 149-ФЗ «Об информации, информационных технологиях и о защите информации».
