-- =============================================================================
-- Диагностика и статистика использования БД.
-- Для «самых частых/ресурсоёмких запросов» установлено расширение
-- pg_stat_statements (shared_preload_libraries = pg_stat_statements).
-- Остальные представления (pg_stat_user_tables, pg_statio_user_tables,
-- pg_stat_user_indexes) встроены в PostgreSQL и расширений не требуют.
-- =============================================================================

-- 0. Установленные расширения
SELECT extname, extversion
FROM pg_extension
ORDER BY extname;

-- 1. Размеры таблиц, индексов и TOAST
SELECT
    relname AS table_name,
    pg_size_pretty(pg_relation_size(relid)) AS table_size,
    pg_size_pretty(pg_indexes_size(relid)) AS indexes_size,
    pg_size_pretty(pg_total_relation_size(relid)) AS total_size
FROM pg_catalog.pg_statio_user_tables
ORDER BY pg_total_relation_size(relid) DESC;

-- 2. Активность таблиц: последовательные и индексные сканирования, изменения
SELECT
    schemaname,
    relname,
    seq_scan,
    seq_tup_read,
    idx_scan,
    idx_tup_fetch,
    n_tup_ins,
    n_tup_upd,
    n_tup_del
FROM pg_stat_user_tables
ORDER BY seq_tup_read DESC;

-- 3. Использование индексов
SELECT
    schemaname,
    relname AS table_name,
    indexrelname AS index_name,
    idx_scan,
    idx_tup_read,
    idx_tup_fetch,
    pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_stat_user_indexes
ORDER BY idx_scan DESC, idx_tup_read DESC;

-- 4. Кэш/дисковые чтения по таблицам
SELECT
    schemaname,
    relname,
    heap_blks_read,
    heap_blks_hit,
    idx_blks_read,
    idx_blks_hit,
    toast_blks_read,
    toast_blks_hit
FROM pg_statio_user_tables
ORDER BY heap_blks_read DESC;

-- 5. Самые частые запросы
SELECT
    calls,
    round(total_exec_time::numeric, 2) AS total_exec_ms,
    round(mean_exec_time::numeric, 2) AS mean_exec_ms,
    rows,
    left(query, 180) AS query
FROM pg_stat_statements
WHERE query NOT ILIKE '%pg_stat_statements%'
ORDER BY calls DESC
LIMIT 20;

-- 6. Самые ресурсоёмкие запросы по суммарному времени
SELECT
    calls,
    round(total_exec_time::numeric, 2) AS total_exec_ms,
    round(mean_exec_time::numeric, 2) AS mean_exec_ms,
    rows,
    left(query, 180) AS query
FROM pg_stat_statements
WHERE query NOT ILIKE '%pg_stat_statements%'
ORDER BY total_exec_time DESC
LIMIT 20;

-- 7. Общий размер базы
SELECT
    current_database() AS database,
    pg_size_pretty(pg_database_size(current_database())) AS size;
