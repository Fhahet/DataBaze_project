#!/usr/bin/env python3
"""Сборка report.pdf по фактическим данным БД и результатам benchmark."""

from __future__ import annotations

import argparse
import html
import json
import os
from datetime import date
from pathlib import Path

import psycopg
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = Path(r"C:\Windows\Fonts")

# --- Шрифты с кириллицей -----------------------------------------------------
pdfmetrics.registerFont(TTFont("DejaVu", str(FONT_DIR / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DejaVu-Mono", str(FONT_DIR / "DejaVuSansMono.ttf")))
pdfmetrics.registerFontFamily(
    "DejaVu", normal="DejaVu", bold="DejaVu-Bold",
    italic="DejaVu", boldItalic="DejaVu-Bold",
)

DARK = colors.HexColor("#1f4e79")
MID = colors.HexColor("#2563eb")
LIGHT = colors.HexColor("#eef4fb")
GRID = colors.HexColor("#cbd5e1")
MUTED = colors.HexColor("#475569")
ACCENT = colors.HexColor("#0f6b6b")

BODY = ParagraphStyle(
    "Body", fontName="DejaVu", fontSize=9.8, leading=14.2,
    alignment=TA_JUSTIFY, spaceAfter=5,
)
BODY_SMALL = ParagraphStyle(
    "BodySmall", fontName="DejaVu", fontSize=8.4, leading=11.8,
    alignment=TA_JUSTIFY, spaceAfter=3, textColor=MUTED,
)
SOURCE = ParagraphStyle(
    "Source", fontName="DejaVu", fontSize=9.4, leading=13.2,
    alignment=TA_LEFT, spaceAfter=3,
)
H1 = ParagraphStyle(
    "H1", fontName="DejaVu-Bold", fontSize=15, leading=19,
    textColor=DARK, spaceBefore=8, spaceAfter=8, keepWithNext=True,
)
H2 = ParagraphStyle(
    "H2", fontName="DejaVu-Bold", fontSize=11, leading=14,
    textColor=colors.HexColor("#1e40af"), spaceBefore=9, spaceAfter=4, keepWithNext=True,
)
BULLET = ParagraphStyle(
    "Bullet", parent=BODY, leftIndent=12, bulletIndent=2, spaceAfter=2,
)
CAPTION = ParagraphStyle(
    "Caption", fontName="DejaVu", fontSize=8, leading=10.5,
    alignment=TA_CENTER, textColor=MUTED, spaceBefore=4, spaceAfter=10,
)
SMALL_TABLE = ParagraphStyle(
    "SmallTable", fontName="DejaVu", fontSize=7.4, leading=9.6,
)
SMALL_TABLE_RIGHT = ParagraphStyle(
    "SmallTableRight", parent=SMALL_TABLE, alignment=TA_RIGHT,
)
SMALL_TABLE_CENTER = ParagraphStyle(
    "SmallTableCenter", parent=SMALL_TABLE, alignment=TA_CENTER,
)
CODE = ParagraphStyle(
    "Code", fontName="DejaVu-Mono", fontSize=7.3, leading=9.6,
    textColor=colors.HexColor("#111827"), spaceBefore=2, spaceAfter=6,
)
TOC = ParagraphStyle(
    "TOC", fontName="DejaVu", fontSize=9.7, leading=14, leftIndent=8,
)


def esc(text) -> str:
    return html.escape(str(text))


def P(text: str, style=BODY):
    return Paragraph(text, style)


def bullets(items: list[str]):
    return [Paragraph(esc(item), BULLET, bulletText="•") for item in items]


def fmt_int(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def fmt_num(v, digits: int = 2) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):,.{digits}f}".replace(",", " ").replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def table(rows, widths, *, header=True, right_cols=(), center_cols=()):
    data = []
    for r_i, row in enumerate(rows):
        out = []
        for c_i, cell in enumerate(row):
            style = SMALL_TABLE
            if c_i in right_cols:
                style = SMALL_TABLE_RIGHT
            elif c_i in center_cols:
                style = SMALL_TABLE_CENTER
            out.append(Paragraph(esc(cell), style))
        data.append(out)
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("GRID", (0, 0), (-1, -1), 0.35, GRID),
    ]
    if header:
        style += [
            ("BACKGROUND", (0, 0), (-1, 0), DARK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ]
        for i in range(2, len(rows) + 1, 2):
            style.append(("BACKGROUND", (0, i - 1), (-1, i - 1), colors.HexColor("#f8fafc")))
    t.setStyle(TableStyle(style))
    return t


def figure(path: Path, width, caption: str, max_height=None):
    img = Image(str(path))
    iw, ih = img.imageWidth, img.imageHeight
    h = width * ih / iw
    if max_height is not None and h > max_height:
        h = max_height
        width = h * iw / ih
    img.drawWidth = width
    img.drawHeight = h
    img.hAlign = "CENTER"
    return [img, P(caption, CAPTION)]


# --- Загрузка фактов из БД / JSON -------------------------------------------

def load_facts(port: int, host: str, dbname: str, user: str, password: str) -> dict:
    facts: dict = {}
    with psycopg.connect(
        host=host, port=port, dbname=dbname, user=user, password=password
    ) as conn:
        tables = [
            "borrowers", "credit_profiles", "loan_applications", "loans",
            "loan_servicing", "collaterals", "guarantors", "employees",
            "loan_purposes", "loan_statuses", "loan_grade_rates",
            "collateral_types", "audit_log", "mv_borrower_risk_profile",
        ]
        facts["counts"] = {
            t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables
        }
        facts["db_size"] = conn.execute(
            "SELECT pg_size_pretty(pg_database_size(current_database()))"
        ).fetchone()[0]

        q1 = """
        WITH loan_result AS (
            SELECT l.loan_id, l.borrower_id, l.funded_amount, l.status_code,
                   s.outstanding_principal, s.total_principal_received,
                   (s.total_interest_received + s.total_late_fees + s.recoveries
                    - s.collection_recovery_fee
                    - CASE WHEN l.status_code IN ('CHARGED_OFF','POLICY_CO','DEFAULT')
                           THEN GREATEST(l.funded_amount - s.total_principal_received, 0)
                           ELSE 0 END) AS net_profit
            FROM loans l JOIN loan_servicing s USING (loan_id)
            WHERE l.issue_date >= DATE '2018-01-01' AND l.issue_date < DATE '2019-01-01'
        ), borrower_result AS (
            SELECT borrower_id, SUM(net_profit) AS net_profit,
                   SUM(outstanding_principal) AS total_outstanding
            FROM loan_result GROUP BY borrower_id
        )
        SELECT b.borrower_id, b.addr_state, round(br.net_profit,2),
               round(br.total_outstanding,2)
        FROM borrower_result br JOIN borrowers b USING (borrower_id)
        ORDER BY br.net_profit DESC LIMIT 5
        """
        facts["top5"] = conn.execute(q1).fetchall()
        facts["risk_dist"] = conn.execute(
            "SELECT risk_level, count(*), round(avg(annual_income),2), "
            "round(sum(total_outstanding),2) FROM mv_borrower_risk_profile "
            "GROUP BY risk_level ORDER BY risk_level"
        ).fetchall()
        facts["q2_count"] = conn.execute("""
            SELECT count(*) FROM (
                SELECT l.loan_id, SUM(c.estimated_value) v
                FROM collaterals c JOIN loans l USING (loan_id)
                GROUP BY l.loan_id, l.funded_amount
                HAVING SUM(c.estimated_value) < 0.8 * l.funded_amount
            ) t
        """).fetchone()[0]
        facts["q7_count"] = conn.execute("""
            SELECT count(*) FROM loans
            WHERE to_tsvector('english', coalesce(listing_title,''))
                  @@ to_tsquery('english','small & business')
        """).fetchone()[0]
        facts["q9"] = conn.execute("""
            SELECT l.sub_grade, count(*), round(sum(l.funded_amount),2),
                   round(sum(GREATEST(l.funded_amount - s.total_principal_received,0)),2),
                   round(sum(s.recoveries),2)
            FROM loans l JOIN loan_servicing s USING (loan_id)
            WHERE l.status_code='CHARGED_OFF' AND l.sub_grade IN ('D3','D4','D5')
            GROUP BY l.sub_grade ORDER BY l.sub_grade
        """).fetchall()
        facts["audit_count"] = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
        facts["audit_sample"] = conn.execute(
            "SELECT audit_id, db_user, table_name, operation, record_pk "
            "FROM audit_log ORDER BY audit_id DESC LIMIT 3"
        ).fetchall()
        facts["sizes"] = conn.execute("""
            SELECT relname, pg_size_pretty(pg_relation_size(relid)),
                   pg_size_pretty(pg_indexes_size(relid)),
                   pg_size_pretty(pg_total_relation_size(relid))
            FROM pg_statio_user_tables
            ORDER BY pg_total_relation_size(relid) DESC LIMIT 8
        """).fetchall()

    facts["bench_before"] = json.loads((ROOT / "docs" / "explain_before.json").read_text(encoding="utf-8"))
    facts["bench_after"] = json.loads((ROOT / "docs" / "explain_after.json").read_text(encoding="utf-8"))
    facts["tests"] = json.loads((ROOT / "docs" / "test_results.json").read_text(encoding="utf-8"))
    return facts


# --- Страницы ----------------------------------------------------------------

class ReportDoc(BaseDocTemplate):
    def __init__(self, filename, **kw):
        super().__init__(filename, pagesize=A4, **kw)

        cover_frame = Frame(2.2 * cm, 2.0 * cm, A4[0] - 4.4 * cm, A4[1] - 4.0 * cm, id="cover")
        portrait_frame = Frame(2.0 * cm, 2.0 * cm, A4[0] - 4.0 * cm, A4[1] - 4.0 * cm, id="portrait")
        ls = landscape(A4)
        landscape_frame = Frame(1.4 * cm, 1.5 * cm, ls[0] - 2.8 * cm, ls[1] - 3.0 * cm, id="landscape")

        self.addPageTemplates([
            PageTemplate(id="cover", frames=[cover_frame], onPage=self._cover, pagesize=A4),
            PageTemplate(id="portrait", frames=[portrait_frame], onPage=self._footer, pagesize=A4),
            PageTemplate(id="landscape", frames=[landscape_frame], onPage=self._footer, pagesize=ls),
        ])

    @staticmethod
    def _cover(canvas, doc):
        w, h = canvas._pagesize
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#1f4e79"))
        canvas.rect(0, h - 2.0 * cm, w, 2.0 * cm, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor("#2563eb"))
        canvas.rect(0, 0, w, 1.0 * cm, stroke=0, fill=1)
        canvas.restoreState()

    @staticmethod
    def _footer(canvas, doc):
        w, _h = canvas._pagesize
        canvas.saveState()
        canvas.setFont("DejaVu", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(1.4 * cm, 0.75 * cm, "База данных кредитной платформы • пояснительная записка")
        canvas.drawRightString(w - 1.4 * cm, 0.75 * cm, f"стр. {canvas.getPageNumber()}")
        canvas.setStrokeColor(GRID)
        canvas.setLineWidth(0.4)
        canvas.line(1.4 * cm, 1.05 * cm, w - 1.4 * cm, 1.05 * cm)
        canvas.restoreState()


def build_story(facts: dict) -> list:
    story = []
    tests = facts["tests"]

    # --- Обложка ---
    story += [
        Spacer(1, 1.5 * cm),
        P("ГРУППОВОЙ ПРОЕКТ ПО ДИСЦИПЛИНЕ «БАЗЫ ДАННЫХ»",
          ParagraphStyle("CoverTop", fontName="DejaVu-Bold", fontSize=11,
                         leading=15, alignment=TA_CENTER, textColor=MUTED)),
        Spacer(1, 1.2 * cm),
        P("База данных<br/>кредитной платформы",
          ParagraphStyle("CoverTitle", fontName="DejaVu-Bold", fontSize=27,
                         leading=34, alignment=TA_CENTER, textColor=DARK)),
        Spacer(1, 0.6 * cm),
        P("Пояснительная записка",
          ParagraphStyle("CoverSub", fontName="DejaVu", fontSize=15,
                         leading=21, alignment=TA_CENTER, textColor=ACCENT)),
        Spacer(1, 2.3 * cm),
        P("Датасет: Lending Club Loan Data (Kaggle, CC0)<br/>"
          "2 260 668 кредитов • 13 таблиц • PostgreSQL 16",
          ParagraphStyle("CoverData", fontName="DejaVu", fontSize=10,
                         leading=15, alignment=TA_CENTER, textColor=MUTED)),
        Spacer(1, 2.0 * cm),
        P("Выполнили:<br/>аналитик — ____________________<br/>"
          "администратор — ____________________<br/>"
          "разработчик — ____________________<br/><br/>"
          "Группа: ____________________",
          ParagraphStyle("CoverAuthors", fontName="DejaVu", fontSize=10.5,
                         leading=18, alignment=TA_CENTER)),
        Spacer(1, 1.0 * cm),
        P("2026", ParagraphStyle("CoverYear", fontName="DejaVu", fontSize=11,
                                 alignment=TA_CENTER, textColor=MUTED)),
        NextPageTemplate("portrait"),
        PageBreak(),
    ]

    # --- Содержание ---
    story.append(P("Содержание"))
    toc_items = [
        "1. Введение",
        "2. Датасет, предметная область и тема",
        "3. Карта данных и классификация",
        "4. Модель данных и ER-диаграмма",
        "5. Реализация базы данных",
        "6. Аналитические запросы и витрина",
        "7. Функции, процедуры и триггеры",
        "8. Роли и защита персональных данных",
        "9. Python-доступ и проверки качества",
        "10. Оптимизация и EXPLAIN ANALYZE",
        "11. Статистика использования таблиц",
        "12. Заключение",
        "13. Источники",
    ]
    for item in toc_items:
        story.append(P(item, TOC))
    story += [
        Spacer(1, 0.8 * cm),
        P("Файлы проекта: sql/schema.sql, sql/seed.sql, sql/queries.sql, "
          "sql/triggers_functions.sql, sql/roles.sql, python/db_access.py, "
          "python/load_lending_club.py, docs/analysis/data_map.md, "
          "docs/analysis/access_matrix.md, docs/diagrams/er_diagram.png.",
          BODY_SMALL),
        PageBreak(),
    ]

    # --- 1. Введение ---
    story.append(P("1. Введение"))
    story += [
        P("Цель проекта — спроектировать и реализовать базу данных для "
          "кредитной платформы, охватывающую полный цикл работы с данными: "
          "анализ предметной области, карту данных, нормализацию, ограничения "
          "целостности, индексы, представления, серверный код, разграничение "
          "доступа, программный доступ и оптимизацию запросов."),
        P("Работа выполнена на открытом датасете Lending Club (Kaggle, CC0). "
          "В ходе анализа из 2 260 701 строки исходного файла выделено "
          "2 260 668 реальных кредитов: 33 строки являются служебными итогами "
          "и отфильтрованы. Для реализации требований задания к персональным "
          "данным, залогам и поручителям добавлен явно помеченный синтетический "
          "слой; исходные сведения Lending Club не содержат прямых "
          "идентификаторов и залогов."),
        P("В результате созданы 13 таблиц, 21 вторичный индекс, 5 представлений, "
          "материализованная витрина, PL/pgSQL-функция риска, триггер лимита "
          "50% дохода и 8 триггеров аудита, 6 ролей PostgreSQL, Python-скрипт "
          "доступа и загрузчик 2,26 млн строк. Для 7 запросов сняты планы "
          "EXPLAIN ANALYZE до и после создания индексов; результаты и "
          "рекомендации приведены в разделах 10–11."),
    ]
    story += bullets([
        "Аналитик: карта данных, классификация ПДн/коммерческой тайны, матрица доступа, запросы.",
        "Администратор: DDL, индексы, функции, триггеры, роли, статистика, EXPLAIN.",
        "Разработчик: загрузка датасета, Python-доступ, транзакции, выгрузка витрины, quality-check.",
    ])

    # --- 2. Датасет, область, тема ---
    story.append(P("2. Датасет, предметная область и тема"))
    story.append(P("2.1. Выбор датасета"))
    story += [
        P("Рассмотрены источники из списка задания (Kaggle, HuggingFace, World Bank, IMF). "
          "Выбран <b>Lending Club Loan Data</b> на Kaggle: 2 260 701 строка, "
          "151 столбец, период 2007–2018Q4, лицензия CC0. После фильтрации "
          "служебных строк — 2 260 668 кредитов. Отклонённые заявки "
          "(rejected-файл, около 27,6 млн строк) для основного проекта не "
          "использовались: в них нет истории погашения и нет общего ключа с "
          "принятыми кредитами."),
        P("Файл проверен программно: 151 столбец; 2 260 668 записей с числовым "
          "id; 33 служебные строки; уникальность id; период issue_d 2007-06 — "
          "2018-12; member_id пуст на 100%. Последнее обстоятельство учтено в "
          "модели: borrower_id сгенерирован как суррогатный ключ (в учебной "
          "выборке совпадает с id кредита)."),
        P("Тема проекта — <b>«База данных кредитной платформы»</b>. "
          "Lending Club — P2P-платформа розничного кредитования: заёмщик "
          "подаёт заявку, платформа оценивает кредитоспособность, присваивает "
          "рейтинг и ставку, инвесторы финансируют кредит, затем платформа "
          "обслуживает долг, работает с просрочкой и списаниями. Пользователи "
          "системы: заёмщик, инвестор, кредитный аналитик, риск-менеджер, "
          "кредитный комитет, оператор, коллектор, внутренний аудитор, "
          "администратор БД. На данных принимаются решения об одобрении, "
          "сумме, сроке, ставке, уровне риска, обеспечении и взыскании."),
    ]
    story += figure(
        ROOT / "docs" / "analysis" / "data_flow.png",
        16.5 * cm,
        "Рис. 1. Поток данных: CSV → Python ETL → staging → PostgreSQL → роли и Python-доступ",
        max_height=9.0 * cm,
    )

    # --- 3. Карта данных ---
    story.append(P("3. Карта данных и классификация"))
    story += [
        P("Полная карта данных (около 100 атрибутов с источником, типом, "
          "примером, обязательностью, уникальностью и категорией) приведена в "
          "файле docs/analysis/data_map.md. Ниже — сводка по сущностям и "
          "категориям."),
    ]
    story.append(table(
        [
            ["Сущность / таблица", "Назначение", "Категория"],
            ["borrowers", "Заёмщики: ПДн, доход, занятость, жильё", "ПДн, КТ"],
            ["credit_profiles", "FICO, DTI, просрочки, счета", "ПДн, КТ"],
            ["loan_applications", "Заявки, цель, срок, решение", "КТ"],
            ["loans", "Договоры, ставка, статус, рейтинг", "КТ"],
            ["loan_servicing", "Остаток, проценты, возвраты", "КТ"],
            ["collaterals", "Залоги (синтетика)", "КТ"],
            ["guarantors", "Поручители (синтетика)", "ПДн, КТ"],
            ["employees", "Сотрудники (синтетика)", "ПДн, В"],
            ["loan_purposes, loan_statuses, loan_grade_rates, collateral_types", "Справочники", "О"],
            ["audit_log", "Журнал изменений", "В (может содержать ПДн/КТ)"],
        ],
        [4.7 * cm, 8.0 * cm, 3.3 * cm],
    ))
    story += [
        Spacer(1, 0.25 * cm),
        P("<b>Персональные данные (152-ФЗ):</b> ФИО, дата рождения, паспорт, "
          "телефон, email, адрес, доход, кредитный рейтинг, DTI, просрочки — "
          "в borrowers, credit_profiles, guarantors, employees, audit_log. "
          "В исходном Lending Club прямых идентификаторов нет, но есть "
          "квазиидентификаторы (штат, ZIP, доход, должность, FICO). "
          "Синтетические ПДн не являются данными реальных лиц."),
        P("<b>Коммерческая тайна:</b> суммы, ставки, сроки, платежи, рейтинги, "
          "скоринг, залоги, поручительства, взыскание, списания. "
          "<b>Открытые данные:</b> справочники, обезличенные агрегаты, "
          "метаданные датасета."),
    ]
    story.append(table(
        [
            ["Проблема", "Факт", "Решение"],
            ["Служебные строки", "33 строки с нечисловым id", "Отфильтрованы по Numeric(id)"],
            ["member_id", "100% NULL", "Не используется; borrower_id = id"],
            ["Статусы вне политики", "2 749 строк", "Сохранены; коды POLICY_FP/POLICY_CO"],
            ["Пропуски", "annual_income 4; zip 1; emp_title 7,39%; emp_length 6,50%; dti 0,08%", "NULL допускается схемой; зафиксировано в отчёте качества"],
            ["Дубли id", "0", "id — PK; дубли ключей проверены"],
            ["Правило 50% дохода", "51 835 исторических кредитов", "Данные загружены до включения триггера"],
        ],
        [3.7 * cm, 6.0 * cm, 6.3 * cm],
    ))

    # --- 4. Модель данных ---
    story.append(P("4. Модель данных и ER-диаграмма"))
    story += [
        P("Схема включает 13 таблиц. Основные сущности: borrowers (1:1 "
          "credit_profiles), loan_applications (1:1 loans), loans (1:1 "
          "loan_servicing; 1:N collaterals, guarantors), employees (1:N "
          "loan_applications). Справочники loan_purposes, loan_statuses, "
          "loan_grade_rates, collateral_types обеспечивают 3НФ: повторяющиеся "
          "коды заменены ссылками, а атрибуты зависят только от ключа своей "
          "сущности."),
        P("Особенность исходных данных: постоянного ID заёмщика нет "
          "(member_id пуст), поэтому в выборке один кредит соответствует "
          "одному заёмщику. Схема допускает 1:N на уровне foreign key, но для "
          "реальных повторных заёмщиков потребовалась бы внешняя "
          "идентификация. Залоги, поручители, ПДн и сотрудники — "
          "синтетические проектные расширения; они помечены в карте данных."),
        P("Итоговое количество строк: borrowers, credit_profiles, "
          "loan_applications, loans, loan_servicing — по 2 260 668; "
          "collaterals — 291 157; guarantors — 452 681; employees — 10. "
          "Материализованная витрина mv_borrower_risk_profile содержит "
          "2 260 668 строк и обновляется командой REFRESH MATERIALIZED VIEW "
          "CONCURRENTLY."),
        NextPageTemplate("landscape"),
        PageBreak(),
        P("ER-диаграмма (13 таблиц)", H1),
        *figure(
            ROOT / "docs" / "diagrams" / "er_diagram.png",
            26.0 * cm,
            "Рис. 2. ER-диаграмма: основные сущности, справочники, проектные расширения и журнал аудита",
            max_height=15.0 * cm,
        ),
        NextPageTemplate("portrait"),
        PageBreak(),
    ]

    # --- 5. Реализация БД ---
    story.append(P("5. Реализация базы данных"))
    story += [
        P("DDL-скрипт sql/schema.sql создаёт таблицы, ограничения и индексы. "
          "Использованы PRIMARY KEY, FOREIGN KEY, NOT NULL, UNIQUE и CHECK: "
          "суммы и ставки положительны, term_months равен 36 или 60, FICO в "
          "диапазоне 300–850, DTI в допустимых границах, коды статусов и "
          "purpose ссылаются на справочники, zip_code проверяется по формату "
          "999xx, даты рождения ограничены. Все FK снабжены индексами для "
          "соединений; для частичного индекса loan_servicing используется "
          "условие outstanding_principal > 0."),
        P("Созданы 21 вторичный индекс: B-tree по ключам соединений и фильтрам "
          "(status_code, sub_grade, borrower_id, дата), BRIN по issue_date и "
          "audit_log.changed_at, GIN по полнотекстовому полю listing_title и "
          "JSONB audit_log.old_data/new_data, частичный индекс по остатку. "
          "Представления: v_borrowers_masked, v_guarantors_masked, "
          "v_loan_portfolio_anonymized, v_loan_balance, v_risk_summary. "
          "Материализованное представление — mv_borrower_risk_profile."),
        P("Загрузка выполняется python/load_lending_club.py: pandas читает CSV "
          "порциями по 200 000 строк, фильтрует 33 служебные строки, пишет "
          "выбранные столбцы в UNLOGGED stg_loans через COPY, затем одной "
          "транзакцией раскладывает по таблицам. Синтетические ПДн, залоги, "
          "поручители и сотрудники генерируются детерминированно; "
          "исторические кредиты загружаются до включения триггера 50%."),
        P("Фактические объёмы после загрузки:"),
    ]
    story.append(table(
        [["Таблица", "Строк", "Назначение"]] +
        [
            ["borrowers", fmt_int(facts["counts"]["borrowers"]), "Заёмщики"],
            ["credit_profiles", fmt_int(facts["counts"]["credit_profiles"]), "Кредитный профиль"],
            ["loan_applications", fmt_int(facts["counts"]["loan_applications"]), "Заявки"],
            ["loans", fmt_int(facts["counts"]["loans"]), "Договоры"],
            ["loan_servicing", fmt_int(facts["counts"]["loan_servicing"]), "Обслуживание"],
            ["collaterals", fmt_int(facts["counts"]["collaterals"]), "Залоги (синтетика)"],
            ["guarantors", fmt_int(facts["counts"]["guarantors"]), "Поручители (синтетика)"],
            ["mv_borrower_risk_profile", fmt_int(facts["counts"]["mv_borrower_risk_profile"]), "Витрина риска"],
            ["audit_log", fmt_int(facts["counts"]["audit_log"]), "Журнал аудита (после тестов)"],
        ],
        [5.0 * cm, 3.5 * cm, 7.5 * cm], right_cols=(1,),
    ))

    # --- 6. Запросы ---
    story.append(P("6. Аналитические запросы и витрина"))
    story += [
        P("В sql/queries.sql реализованы 8 аналитических запросов, создание и "
          "обновление материализованного представления и вызов функции риска. "
          "Обязательные запросы: ТОП-5 заёмщиков по чистой прибыли (CTE + JOIN), "
          "залог меньше 80% суммы кредита (подзапрос), портфель по целям и "
          "рейтингам (JOIN + GROUP BY), оконный рейтинг по штатам, материализованная "
          "витрина. Дополнительно реализованы распределение риска, полнотекстовый "
          "поиск, помесячная динамика и анализ списаний D3–D5."),
        P("Методика «последнего года»: помесячной истории платежей в исходном "
          "датасете нет, поэтому для Q1 взята когорта кредитов, выданных в 2018 "
          "году (последний полный год данных). Формула чистой прибыли: "
          "проценты + поздние сборы + recoveries − комиссия за взыскание − "
          "непогашенный основной долг по списанным кредитам."),
        P("Пример результата Q1 (ТОП-5 за 2018 год):"),
    ]
    top_rows = [["borrower_id", "Штат", "Чистая прибыль", "Непогашенный долг"]]
    for r in facts["top5"]:
        top_rows.append([str(r[0]), str(r[1]), fmt_num(r[2]), fmt_num(r[3])])
    story.append(table(top_rows, [3.8 * cm, 2.2 * cm, 4.2 * cm, 4.2 * cm], right_cols=(0, 2, 3)))
    story += [
        Spacer(1, 0.2 * cm),
        P("Проверенные результаты: залоговое покрытие < 80% — "
          f"{fmt_int(facts['q2_count'])} кредитов; поиск small &amp; business — "
          f"{fmt_int(facts['q7_count'])} кредитов. Распределение риска по витрине: "
          "HIGH — 273 739, MEDIUM — 126 364, LOW — 1 860 565 заёмщиков. "
          "Витрина обновляется командой REFRESH MATERIALIZED VIEW CONCURRENTLY; "
          "уникальный индекс по borrower_id позволяет обновление без блокировки чтения."),
        P("Анализ списаний D3–D5 подтверждает, что кредиты этих рейтингов "
          "сформировали существенную потерю основного долга; значения по "
          "подрейтингам приведены в sql/queries.sql и доступны в БД."),
    ]

    # --- 7. Функции и триггеры ---
    story.append(P("7. Функции, процедуры и триггеры"))
    story += [
        P("7.1. Функция fn_risk_level(borrower_id) возвращает HIGH/MEDIUM/LOW. "
          "Она рассчитывает сумму ежемесячных платежей по активным кредитам, "
          "делит на среднемесячный доход (annual_income/12), учитывает "
          "дефолт по статусу и delinq_2yrs. Дефолт или доход NULL/0 дают HIGH; "
          "нагрузка > 0,5 — HIGH; > 0,3 или delinq_2yrs > 1 — MEDIUM. "
          "Функция SECURITY DEFINER: аналитик получает только уровень риска."),
    ]
    risk_rows = [["borrower_id", "Уровень в витрине", "Результат функции"]]
    for item in tests.get("fn_risk_level", []):
        risk_rows.append([str(item["borrower_id"]), item["matview_level"], item["function_level"]])
    story.append(table(risk_rows, [4.0 * cm, 5.0 * cm, 5.0 * cm], right_cols=(0,)))
    story += [
        Spacer(1, 0.2 * cm),
        P("7.2. Триггер trg_loans_limit (BEFORE INSERT OR UPDATE на loans) "
          "запрещает выдачу кредита более 50% годового дохода заёмщика. "
          "Для UPDATE проверка выполняется при изменении суммы или заёмщика; "
          "обновление статуса исторического договора не блокируется. "
          "Триггер выбрасывает понятную ошибку."),
        P("Фактическая проверка: попытка под risk_manager обновить кредит 55521 "
          f"(доход {fmt_num(tests['limit_trigger']['income'])}) на сумму "
          f"{fmt_num(tests['limit_trigger']['attempted_amount'])} завершилась ошибкой:<br/>"
          f"<font name='DejaVu-Mono' size='8'>{esc(tests['limit_trigger']['error'])}</font>"),
        P("Исторических договоров, нарушающих правило 50%, — 51 835. Поэтому "
          "seed/загрузка выполняются до включения триггера; правило действует "
          "для новых и изменяемых по сумме договоров. Это сознательное проектное "
          "решение, а не обход ограничения."),
        P("7.3. Триггеры аудита (8 таблиц: employees, borrowers, "
          "credit_profiles, loan_applications, loans, loan_servicing, "
          "collaterals, guarantors) пишут в audit_log актора, время, имя "
          "таблицы, операцию I/U/D, PK и old/new данные в JSONB. "
          "Функции SECURITY DEFINER, чтобы роли с DML не получали прямой "
          "INSERT в журнал. Актор определяется с учётом SET ROLE."),
    ]
    audit_row = tests.get("audit_trigger", {}).get("audit_row") or {}
    story.append(table(
        [
            ["Поле", "Значение тестовой записи"],
            ["application_id", str(tests.get("audit_trigger", {}).get("application_id", "—"))],
            ["db_user", str(audit_row.get("db_user", "—"))],
            ["table_name", str(audit_row.get("table_name", "—"))],
            ["operation", str(audit_row.get("operation", "—"))],
            ["old_data / new_data", f"{audit_row.get('has_old_data')} / {audit_row.get('has_new_data')}"],
        ],
        [5.0 * cm, 7.0 * cm],
    ))
    story.append(P("Тестовая транзакция аудита была откатана. В итоговой базе "
                   f"осталось {fmt_int(facts['audit_count'])} записей аудита от "
                   "демонстрационного платежа и batch-загрузки; они содержат "
                   "подтверждение работы триггеров.", BODY_SMALL))

    # --- 8. Роли и 152-ФЗ ---
    story.append(P("8. Роли и защита персональных данных"))
    story += [
        P("Созданы 6 NOLOGIN-ролей: credit_analyst, credit_operator, "
          "risk_manager, credit_committee, auditor, db_admin. В production к ним "
          "выдаётся членство от LOGIN-пользователей; пароли в репозитории не "
          "хранятся. Права выданы на схему, таблицы, представления, "
          "последовательности и функции; PUBLIC-доступ к объектам отозван."),
    ]
    story.append(table(
        [
            ["Роль", "Что разрешено", "Ключевые запреты"],
            ["credit_analyst", "Обезличенные VIEW, агрегаты, справочники, fn_risk_level", "Нет SELECT к borrowers, guarantors, credit_profiles, loans, audit_log, mv"],
            ["credit_operator", "SELECT заёмщиков/поручителей/заявок; INSERT/UPDATE loan_applications", "Нет DELETE; нет доступа к audit_log"],
            ["risk_manager", "SELECT портфеля и витрины; INSERT/UPDATE кредитных профилей, договоров, обслуживания, залогов, поручителей, заявок", "Нет DELETE; нет audit_log"],
            ["credit_committee", "SELECT полного портфеля, витрины, обезличенных VIEW", "Нет DML"],
            ["auditor", "SELECT audit_log, обезличенных и агрегированных VIEW", "Нет доступа к исходным ПДн-таблицам и DML"],
            ["db_admin", "Администрирование схемы и данных", "Действия регламентируются; в production — отдельная учётная запись"],
        ],
        [3.0 * cm, 8.2 * cm, 4.8 * cm],
    ))
    story += [
        Spacer(1, 0.15 * cm),
        P("Матрица доступа и требования защиты — docs/analysis/access_matrix.md. "
          "Для аналитика ФИО, паспорт, телефон, email не выдаются; дата рождения "
          "заменяется возрастом, доход — диапазоном, ZIP остаётся в формате 999xx. "
          "Поручители доступны только через v_guarantors_masked. Журнал аудита "
          "хранит старые и новые значения и доступен только auditor (и DBA). "
          "Для production предусмотрены TLS, шифрование/хеширование "
          "идентификаторов, резервное копирование и ограничение сроков хранения "
          "ПДн в соответствии с 152-ФЗ."),
        P("Фактические проверки запретов:"),
    ]
    role_rows = [["Роль", "Запрос", "Ожидание", "Фактический результат"]]
    selected = []
    for role, checks in tests.get("roles", {}).items():
        for c in checks:
            selected.append((role, c["sql"], "OK" if c["expected_ok"] else "DENIED", c))
    for role, sql, expected, c in selected:
        if expected == "DENIED":
            role_rows.append([role, sql, "denied", c["error"] or "—"])
    # Показываем компактно только ключевые запреты (первые 8).
    story.append(table(role_rows[:11], [2.9 * cm, 7.4 * cm, 1.5 * cm, 4.2 * cm]))
    story.append(P("Разрешённые операции также подтверждены: credit_analyst "
                   "читает v_borrowers_masked, v_risk_summary и вызывает "
                   "fn_risk_level; auditor читает audit_log; db_admin читает "
                   "borrowers.", BODY_SMALL))

    # --- 9. Python ---
    story.append(P("9. Python-доступ и проверки качества"))
    story += [
        P("python/db_access.py реализует: параметризованный SELECT по "
          "borrower_id (psycopg, %s-параметры), обновление в транзакции с "
          "откатом при ошибке, выгрузку MATERIALIZED VIEW в pandas DataFrame и "
          "CSV, batch-загрузку через staging и идемпотентный upsert, а также "
          "проверки качества (строки, NULL, дубли, контрольные суммы). "
          "Примеры команд приведены в README."),
        P("Проверено: apply-payment 66128 1.00 уменьшил остаток 5 815,31 → "
          "5 814,31 и создал запись аудита; apply-payment 54734 100.00 вернул "
          "ошибку «Сумма платежа 100.0 превышает остаток 0.00» и откатил "
          "транзакцию. export-mv выгрузил 2 260 668 строк и 12 колонок "
          "(CSV 144,3 МБ). batch загрузил 3 синтетических заёмщика и 3 заявки; "
          "повторный запуск не создал дублей, затем тестовые строки были "
          "удалены."),
        P("Паттерн работы с СУБД — staging → target с идемпотентным upsert; "
          "для большого датасета используется отдельный загрузчик "
          "load_lending_club.py: COPY в UNLOGGED staging и одна транзакция "
          "раскладки. Проверки качества: дублей по ключевым полям — 0; "
          "кредитов вне периода — 0; 33 служебные строки отфильтрованы; "
          "2 749 строк вне кредитной политики сохранены с отдельными кодами."),
    ]

    # --- 10. EXPLAIN ---
    story.append(P("10. Оптимизация и EXPLAIN ANALYZE"))
    story += [
        P("Методика: EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON); перед каждым "
          "запросом выполнялись DISCARD PLANS и SET plan_cache_mode = "
          "force_custom_plan. Фаза before снята после удаления 21 вторичного "
          "индекса; фаза after — после их пересоздания. Полные планы лежат в "
          "docs/explain_before.json и docs/explain_after.json."),
    ]
    before = {q["id"]: q for q in facts["bench_before"]["queries"]}
    after = {q["id"]: q for q in facts["bench_after"]["queries"]}
    selected_ids = ["q1_top5_profit", "q2_collateral", "q7_fts", "q8_monthly", "q9_charged_off"]
    scan_short = {
        "q1_top5_profit": "Seq Scan → Seq Scan",
        "q2_collateral": "Seq + Index → Seq + Index",
        "q7_fts": "Seq Scan → Bitmap Index + Bitmap Heap",
        "q8_monthly": "Seq Scan → Seq Scan",
        "q9_charged_off": "Seq Scan → Seq + Bitmap Index/Heap",
    }
    index_short = {
        "q1_top5_profit": "idx_loans_issue_date_*",
        "q2_collateral": "idx_collaterals_loan, PK loans",
        "q7_fts": "idx_loans_title_fts (GIN)",
        "q8_monthly": "idx_loans_issue_date_*",
        "q9_charged_off": "idx_loans_status_subgrade",
    }
    rows = [["Запрос", "Индекс", "До, мс", "После, мс", "Сканирование до → после"]]
    for qid in selected_ids:
        b, a = before[qid], after[qid]
        rows.append([
            b["title"].split(".", 1)[0] + ". " + b["title"].split(".", 1)[1].strip(),
            index_short[qid],
            fmt_num(b["execution_time_ms"], 1),
            fmt_num(a["execution_time_ms"], 1),
            scan_short[qid],
        ])
    story.append(table(rows, [5.1 * cm, 4.3 * cm, 1.7 * cm, 1.8 * cm, 3.5 * cm], right_cols=(2, 3)))
    story += [
        Spacer(1, 0.15 * cm),
        P("Q7 ускорился примерно в 500 раз, Q9 — примерно в 1,5 раза. Для Q1, "
          "Q2, Q8 планы не изменились: они читают большую долю таблиц или "
          "агрегируют весь портфель, поэтому Seq Scan остаётся оптимальным. "
          "Дополнительно измерялись Q3 (2 003,4 → 1 835,2 мс) и Q4 "
          "(4 540,1 → 4 309,8 мс); их планы также не изменились. Это "
          "подтверждает, что индексы эффективны для селективных предикатов "
          "(полнотекстовый поиск, status+sub_grade), но не заменяют "
          "агрегацию/партицирование для полных сканов."),
        P("Применённая оптимизация — индексы: GIN для FTS, B-tree "
          "(status_code, sub_grade), BRIN по датам, частичный индекс по "
          "остатку. Возможные следующие шаги: партицирование loans по году "
          "выдачи, материализация тяжёлых агрегатов, Covering-индексы для "
          "конкретных отчётов."),
    ]

    # --- 11. Статистика ---
    story.append(P("11. Статистика использования таблиц"))
    story += [
        P("Использовано расширение pg_stat_statements 1.10 (установлено с "
          "shared_preload_libraries); для статистики таблиц/индексов/диска "
          "применены встроенные представления PostgreSQL. Запросы диагностики — "
          "sql/monitoring.sql, снимок — docs/monitoring_report.txt."),
    ]
    size_rows = [["Объект", "Таблица", "Индексы", "Всего"]]
    for r in facts["sizes"]:
        size_rows.append([str(r[0]), str(r[1]), str(r[2]), str(r[3])])
    story.append(table(size_rows, [5.0 * cm, 3.0 * cm, 3.0 * cm, 3.0 * cm]))
    story += [
        Spacer(1, 0.2 * cm),
        P("Размер базы — " + facts["db_size"] + ". Самые ресурсоёмкие операции "
          "в рабочей нагрузке: REFRESH MATERIALIZED VIEW CONCURRENTLY "
          "(32 508,7 мс), Q4 (4 943,2 мс), Q1 (2 260,5 мс), Q3 (1 624,7 мс), "
          "Q2 (613,6 мс), Q8 (286,2 мс), Q9 (122,0 мс). Самые частые вызовы "
          "приходятся на внутренние SELECT функции fn_risk_level (по 25 "
          "вызовов), обезличенный запрос заёмщика (10) и полный запрос (5). "
          "По pg_stat_user_tables последовательные сканирования доминируют у "
          "loans, borrowers, loan_servicing; индексные сканирования — по PK/FK "
          "при соединениях. Эти наблюдения согласуются с планами EXPLAIN."),
        P("Индексы используются: GIN — полнотекстовый поиск; B-tree "
          "(status_code, sub_grade) — списания D3–D5; PK/FK — соединения и "
          "проверки ссылочной целостности. BRIN по issue_date и частичный "
          "индекс по outstanding_principal зарезервированы для будущих "
          "отчётных запросов."),
    ]

    # --- 12. Заключение ---
    story.append(P("12. Заключение"))
    story += [
        P("Проект полностью реализует требования задания: 13 таблиц и более "
          "2,26 млн строк, все виды ограничений, 21 вторичный индекс (B-tree, "
          "BRIN, GIN, частичный), 5 представлений и материализованная витрина, "
          "PL/pgSQL-функция и триггеры, 6 ролей с разными правами, "
          "Python-доступ с транзакциями, batch-загрузкой, выгрузкой pandas и "
          "проверками качества, а также EXPLAIN ANALYZE до и после индексов."),
        P("Главные ограничения: в исходном датасете нет постоянного ID "
          "заёмщика и помесячной истории платежей; залоги, поручители, ПДн и "
          "сотрудники синтетические. Эти ограничения явно зафиксированы в "
          "карте данных, README и настоящем отчёте. Направления развития: "
          "таблица платежей с датами, партицирование loans, шифрование ПДн "
          "в production, реплика для аналитики и регулярное обновление витрины."),
    ]

    # --- 13. Источники ---
    story.append(P("13. Источники"))
    story += [
        P("1. Kaggle: Lending Club Loan Data. https://www.kaggle.com/datasets/wordsforthewise/lending-club (CC0).", SOURCE),
        P("2. PostgreSQL 16 Documentation. https://www.postgresql.org/docs/16/.", SOURCE),
        P("3. Федеральный закон от 27.07.2006 № 152-ФЗ «О персональных данных».", SOURCE),
        P("4. Федеральный закон от 27.07.2006 № 149-ФЗ «Об информации, информационных технологиях и о защите информации».", SOURCE),
    ]

    return story


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.getenv("PGHOST", "localhost"))
    ap.add_argument("--port", type=int, default=int(os.getenv("PGPORT", "55432")))
    ap.add_argument("--dbname", default=os.getenv("PGDATABASE", "lending_club"))
    ap.add_argument("--user", default=os.getenv("PGUSER", "postgres"))
    ap.add_argument("--password", default=os.getenv("PGPASSWORD", "postgres"))
    ap.add_argument("--out", default=str(ROOT / "report.pdf"))
    args = ap.parse_args()

    facts = load_facts(args.port, args.host, args.dbname, args.user, args.password)
    story = build_story(facts)
    doc = ReportDoc(args.out, leftMargin=2 * cm, rightMargin=2 * cm,
                    topMargin=2 * cm, bottomMargin=2 * cm,
                    title="База данных кредитной платформы — пояснительная записка",
                    author="Групповой проект по базам данных")
    doc.build(story)
    print("saved", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
