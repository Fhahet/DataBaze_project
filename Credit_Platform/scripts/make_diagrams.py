#!/usr/bin/env python3
"""Генерирует docs/diagrams/er_diagram.png и docs/analysis/data_flow.png."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Patch
from matplotlib.path import Path as MplPath


ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# ER diagram
# ---------------------------------------------------------------------------

MAIN = "#1f4e79"
REF = "#0f6b6b"
EXT = "#3d7a3d"
AUDIT = "#7a3d5a"


def table_specs() -> dict[str, dict]:
    return {
        "borrowers": {
            "x": 0.6, "y": 11.2, "color": MAIN,
            "title": "borrowers (заёмщики)",
            "fields": [
                ("PK", "borrower_id"), ("", "first_name"), ("", "last_name"),
                ("", "birth_date"), ("UQ", "passport_no"), ("", "phone"),
                ("UQ", "email"), ("", "addr_state"), ("", "zip_code"),
                ("", "home_ownership"), ("", "annual_income"),
                ("", "employment_title"), ("", "employment_length"),
                ("", "verification_status"),
            ],
        },
        "credit_profiles": {
            "x": 0.6, "y": 4.9, "color": MAIN,
            "title": "credit_profiles",
            "fields": [
                ("PK/FK", "borrower_id"), ("", "fico_low"), ("", "fico_high"),
                ("", "dti"), ("", "delinq_2yrs"), ("", "inquiries_6m"),
                ("", "open_accounts"), ("", "public_records"),
                ("", "revolving_balance"), ("", "revolving_util"),
                ("", "total_accounts"), ("", "earliest_credit_line"),
            ],
        },
        "loan_applications": {
            "x": 6.2, "y": 11.2, "color": MAIN,
            "title": "loan_applications",
            "fields": [
                ("PK", "application_id"), ("FK", "borrower_id"),
                ("FK", "assigned_officer_id"), ("", "requested_amount"),
                ("", "requested_term_months"), ("FK", "purpose_code"),
                ("", "application_type"), ("", "application_date"),
                ("", "decision"), ("", "decision_date"),
            ],
        },
        "loans": {
            "x": 11.8, "y": 11.2, "color": MAIN,
            "title": "loans (договоры)",
            "fields": [
                ("PK", "loan_id"), ("FK/UQ", "application_id"),
                ("FK", "borrower_id"), ("FK", "sub_grade"),
                ("", "funded_amount"), ("", "investor_funded_amount"),
                ("", "term_months"), ("", "interest_rate"),
                ("", "installment"), ("", "issue_date"),
                ("FK", "status_code"), ("", "listing_title"),
            ],
        },
        "loan_servicing": {
            "x": 17.4, "y": 11.2, "color": MAIN,
            "title": "loan_servicing",
            "fields": [
                ("PK/FK", "loan_id"), ("", "outstanding_principal"),
                ("", "total_payment"), ("", "total_principal_received"),
                ("", "total_interest_received"), ("", "total_late_fees"),
                ("", "recoveries"), ("", "collection_recovery_fee"),
                ("", "last_payment_date"), ("", "last_payment_amount"),
                ("", "next_payment_date"),
            ],
        },
        "collaterals": {
            "x": 11.8, "y": 4.9, "color": EXT,
            "title": "collaterals (залог)",
            "fields": [
                ("PK", "collateral_id"), ("FK", "loan_id"),
                ("FK", "collateral_type_id"), ("", "estimated_value"),
                ("", "valuation_date"), ("", "valuation_company"),
            ],
        },
        "guarantors": {
            "x": 6.2, "y": 4.9, "color": EXT,
            "title": "guarantors (поручители)",
            "fields": [
                ("PK", "guarantor_id"), ("FK", "loan_id"),
                ("", "full_name"), ("", "birth_date"),
                ("UQ", "passport_no"), ("", "phone"), ("", "email"),
                ("", "relationship"), ("", "annual_income"),
                ("", "guarantee_amount"),
            ],
        },
        "employees": {
            "x": 6.2, "y": 16.3, "color": EXT,
            "title": "employees",
            "fields": [
                ("PK", "employee_id"), ("", "full_name"), ("", "position"),
                ("", "branch"), ("UQ", "email"), ("", "hired_at"),
            ],
        },
        "loan_purposes": {
            "x": 0.6, "y": 16.3, "color": REF,
            "title": "loan_purposes",
            "fields": [
                ("PK", "purpose_code"), ("", "purpose_name"), ("", "is_business"),
            ],
        },
        "loan_statuses": {
            "x": 11.8, "y": 16.3, "color": REF,
            "title": "loan_statuses",
            "fields": [
                ("PK", "status_code"), ("UQ", "source_status"),
                ("", "status_description"), ("", "is_final"),
                ("", "is_default"), ("", "is_active"),
            ],
        },
        "loan_grade_rates": {
            "x": 17.4, "y": 16.3, "color": REF,
            "title": "loan_grade_rates",
            "fields": [
                ("PK", "sub_grade"), ("", "grade"),
                ("", "min_interest_rate"), ("", "max_interest_rate"),
            ],
        },
        "collateral_types": {
            "x": 17.4, "y": 4.9, "color": REF,
            "title": "collateral_types",
            "fields": [
                ("PK", "collateral_type_id"), ("UQ", "type_code"), ("", "type_name"),
            ],
        },
        "audit_log": {
            "x": 23.0, "y": 4.9, "color": AUDIT,
            "title": "audit_log",
            "fields": [
                ("PK", "audit_id"), ("", "changed_at"), ("", "db_user"),
                ("", "table_name"), ("", "operation"), ("", "record_pk"),
                ("", "old_data JSONB"), ("", "new_data JSONB"),
            ],
        },
    }


def field_height(n: int) -> float:
    return 0.45 + 0.255 * n + 0.10


class Boxes:
    def __init__(self, ax, specs):
        self.ax = ax
        self.specs = specs
        self.bounds = {}
        for name, spec in specs.items():
            w = 4.0
            h = field_height(len(spec["fields"]))
            x, y = spec["x"], spec["y"]
            # body
            body = FancyBboxPatch(
                (x, y - h), w, h,
                boxstyle="round,pad=0.02,rounding_size=0.08",
                linewidth=1.0, edgecolor="#444444", facecolor="#ffffff", zorder=2,
            )
            ax.add_patch(body)
            # header
            header = FancyBboxPatch(
                (x, y - 0.42), w, 0.42,
                boxstyle="round,pad=0.02,rounding_size=0.08",
                linewidth=0, facecolor=spec["color"], zorder=3,
            )
            ax.add_patch(header)
            # redraw header top corners; body border remains visible
            ax.text(x + w / 2, y - 0.21, spec["title"], color="white",
                    fontsize=8.0, fontweight="bold", ha="center", va="center", zorder=4)
            for i, (marker, field) in enumerate(spec["fields"]):
                yy = y - 0.60 - i * 0.255
                color = "#9b1c1c" if marker.startswith("PK") else (
                    "#1d4ed8" if marker.startswith("FK") else
                    "#6b21a8" if "UQ" in marker else "#333333"
                )
                left = x + 0.12
                if marker:
                    ax.text(left, yy, f"{marker} {field}", fontsize=6.1,
                            family="DejaVu Sans Mono", color=color, ha="left",
                            va="center", zorder=4)
                else:
                    ax.text(left + 0.28, yy, field, fontsize=6.1,
                            family="DejaVu Sans Mono", color="#333333",
                            ha="left", va="center", zorder=4)
            self.bounds[name] = {
                "x": x, "y": y, "w": w, "h": h,
                "top": y, "bottom": y - h, "left": x, "right": x + w,
                "cx": x + w / 2, "cy": y - h / 2,
            }

    def point(self, name: str, side: str, frac: float = 0.5):
        b = self.bounds[name]
        if side == "top":
            return (b["left"] + b["w"] * frac, b["top"])
        if side == "bottom":
            return (b["left"] + b["w"] * frac, b["bottom"])
        if side == "left":
            return (b["left"], b["top"] - b["h"] * frac)
        if side == "right":
            return (b["right"], b["top"] - b["h"] * frac)
        raise ValueError(side)


def draw_edge(ax, pts, labels=None, rad=0.0, color="#4b5563", dashed=False):
    """Draw a polyline / curved edge and optional cardinality labels."""
    if len(pts) == 2:
        patch = FancyArrowPatch(
            pts[0], pts[1], arrowstyle="-", linewidth=1.1, color=color,
            connectionstyle=f"arc3,rad={rad}", zorder=1,
        )
        ax.add_patch(patch)
    else:
        codes = [MplPath.MOVETO] + [MplPath.LINETO] * (len(pts) - 1)
        path = MplPath(pts, codes)
        patch = FancyArrowPatch(
            path=path, arrowstyle="-", linewidth=1.1, color=color, zorder=1,
        )
        ax.add_patch(patch)
    if labels:
        # labels: [(fraction_along, text), ...] for two-point edges
        for frac, text in labels:
            x = pts[0][0] + (pts[-1][0] - pts[0][0]) * frac
            y = pts[0][1] + (pts[-1][1] - pts[0][1]) * frac
            ax.text(x, y, text, fontsize=8.5, fontweight="bold", color="#111827",
                    ha="center", va="center", zorder=5,
                    bbox=dict(boxstyle="circle,pad=0.15", facecolor="white",
                              edgecolor="none", alpha=0.95))


def make_er():
    fig, ax = plt.subplots(figsize=(28, 18))
    ax.set_xlim(0, 28)
    ax.set_ylim(0, 18)
    ax.axis("off")
    ax.set_facecolor("#f8fafc")
    fig.patch.set_facecolor("white")

    specs = table_specs()
    boxes = Boxes(ax, specs)

    # Legend
    legend_handles = [
        Patch(facecolor=MAIN, label="Основные сущности"),
        Patch(facecolor=REF, label="Справочники"),
        Patch(facecolor=EXT, label="Проектные расширения (синтетика)"),
        Patch(facecolor=AUDIT, label="Аудит"),
    ]
    ax.legend(handles=legend_handles, loc="upper right", bbox_to_anchor=(0.995, 0.995),
              fontsize=9, frameon=True, ncol=2)

    ax.text(14, 17.55, "ER-диаграмма БД «Кредитная платформа»",
            ha="center", va="center", fontsize=17, fontweight="bold", color="#111827")
    ax.text(14, 17.05, "13 таблиц: основные сущности, справочники, проектные расширения и журнал аудита",
            ha="center", va="center", fontsize=9.5, color="#4b5563")

    # main chain
    draw_edge(ax, [boxes.point("borrowers", "right", 0.35),
                   boxes.point("loan_applications", "left", 0.35)],
              labels=[(0.12, "1"), (0.88, "N")])
    draw_edge(ax, [boxes.point("loan_applications", "right", 0.40),
                   boxes.point("loans", "left", 0.40)],
              labels=[(0.12, "1"), (0.88, "1")])
    draw_edge(ax, [boxes.point("loans", "right", 0.35),
                   boxes.point("loan_servicing", "left", 0.35)],
              labels=[(0.12, "1"), (0.88, "1")])

    # borrowers 1:N loans (route below loan_applications)
    p1 = boxes.point("borrowers", "right", 0.75)
    p2 = boxes.point("loans", "left", 0.70)
    mid_y = 6.85
    draw_edge(ax, [p1, (p1[0] + 0.35, p1[1]), (p1[0] + 0.35, mid_y),
                   (p2[0] - 0.35, mid_y), (p2[0] - 0.35, p2[1]), p2],
              labels=[(0.02, "1"), (0.98, "N")])

    # borrowers 1:1 credit_profiles
    draw_edge(ax, [boxes.point("borrowers", "bottom", 0.50),
                   boxes.point("credit_profiles", "top", 0.50)],
              labels=[(0.15, "1"), (0.85, "1")])

    # employees 1:N applications
    draw_edge(ax, [boxes.point("employees", "bottom", 0.75),
                   boxes.point("loan_applications", "top", 0.70)],
              labels=[(0.15, "1"), (0.85, "N")])

    # loan_purposes 1:N applications
    draw_edge(ax, [boxes.point("loan_purposes", "bottom", 0.80),
                   boxes.point("loan_applications", "top", 0.20)],
              labels=[(0.15, "1"), (0.85, "N")], rad=-0.15)

    # loan_statuses 1:N loans
    draw_edge(ax, [boxes.point("loan_statuses", "bottom", 0.70),
                   boxes.point("loans", "top", 0.70)],
              labels=[(0.15, "1"), (0.85, "N")])

    # loan_grade_rates 1:N loans
    draw_edge(ax, [boxes.point("loan_grade_rates", "bottom", 0.20),
                   boxes.point("loans", "top", 0.95)],
              labels=[(0.15, "1"), (0.85, "N")], rad=0.12)

    # loans 1:N collaterals
    draw_edge(ax, [boxes.point("loans", "bottom", 0.45),
                   boxes.point("collaterals", "top", 0.45)],
              labels=[(0.15, "1"), (0.85, "N")])

    # loans 1:N guarantors
    draw_edge(ax, [boxes.point("loans", "bottom", 0.12),
                   boxes.point("guarantors", "top", 0.85)],
              labels=[(0.15, "1"), (0.85, "N")], rad=0.08)

    # collateral_types 1:N collaterals
    draw_edge(ax, [boxes.point("collateral_types", "left", 0.40),
                   boxes.point("collaterals", "right", 0.40)],
              labels=[(0.15, "1"), (0.85, "N")])

    # audit_log note
    audit = boxes.bounds["audit_log"]
    ax.text(audit["cx"], audit["bottom"] - 0.28,
            "Заполняется AFTER-триггерами при INSERT/UPDATE/DELETE\n"
            "на employees, borrowers, credit_profiles, loan_applications,\n"
            "loans, loan_servicing, collaterals, guarantors",
            ha="center", va="top", fontsize=7.3, color="#4b5563", style="italic")

    ax.text(0.4, 0.45,
            "PK — первичный ключ; FK — внешний ключ; UQ — уникальный ключ; "
            "1 : N / 1 : 1 — кардинальность связей.",
            fontsize=8.5, color="#374151", ha="left", va="bottom")

    out = ROOT / "docs" / "diagrams" / "er_diagram.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("saved", out)


# ---------------------------------------------------------------------------
# Data flow diagram
# ---------------------------------------------------------------------------

def node(ax, x, y, w, h, text, color, title=None, fontsize=8.5):
    box = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.03,rounding_size=0.10",
        linewidth=1.1, edgecolor=color, facecolor="#ffffff", zorder=2,
    )
    ax.add_patch(box)
    if title:
        ax.add_patch(FancyBboxPatch(
            (x, y + h - 0.42), w, 0.42,
            boxstyle="round,pad=0.03,rounding_size=0.10",
            linewidth=0, facecolor=color, zorder=3,
        ))
        ax.text(x + w / 2, y + h - 0.21, title, ha="center", va="center",
                fontsize=fontsize + 0.5, fontweight="bold", color="white", zorder=4)
        ax.text(x + w / 2, y + (h - 0.42) / 2, text, ha="center", va="center",
                fontsize=fontsize, color="#111827", zorder=4)
    else:
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
                fontsize=fontsize, color="#111827", zorder=4)


def arrow(ax, p1, p2, color="#475569", rad=0.0, dashed=False):
    arr = FancyArrowPatch(
        p1, p2, arrowstyle="-|>", mutation_scale=11,
        linewidth=1.3, color=color, zorder=1,
        connectionstyle=f"arc3,rad={rad}",
        linestyle="--" if dashed else "-",
    )
    ax.add_patch(arr)


def make_flow():
    fig, ax = plt.subplots(figsize=(17, 9))
    ax.set_xlim(0, 17)
    ax.set_ylim(0, 9)
    ax.axis("off")
    ax.set_facecolor("#f8fafc")
    fig.patch.set_facecolor("white")

    ax.text(8.5, 8.65, "Поток данных проекта «База данных кредитной платформы»",
            ha="center", va="center", fontsize=16, fontweight="bold", color="#111827")

    # top row
    node(ax, 0.4, 6.25, 3.0, 1.45,
         "accepted_2007_to_2018Q4.csv\n2 260 668 кредитов\n+ 33 служебные строки",
         "#475569", title="Источник (Kaggle, CC0)")
    node(ax, 3.9, 6.25, 3.2, 1.45,
         "chunksize = 200 000\nфильтр id: только числовой\nотбор ~40 столбцов",
         "#1f4e79", title="python/load_lending_club.py")
    node(ax, 7.6, 6.25, 3.0, 1.45,
         "UNLOGGED-таблица\n41 текстовый столбец\nCOPY из CSV-потока",
         "#0f6b6b", title="stg_loans (staging)")
    node(ax, 11.1, 6.25, 3.0, 1.45,
         "13 таблиц + VIEW + MV\n2 260 668 кредитов\nANALYZE после загрузки",
         "#3d7a3d", title="PostgreSQL 16")

    arrow(ax, (3.4, 6.97), (3.9, 6.97))
    arrow(ax, (7.1, 6.97), (7.6, 6.97))
    arrow(ax, (10.6, 6.97), (11.1, 6.97))

    # bottom row
    node(ax, 0.4, 2.55, 3.0, 1.45,
         "ПДн (ФИО, паспорт, телефон, email)\nзалоги, поручители,\nсотрудники",
         "#6b21a8", title="Синтетические расширения")
    node(ax, 3.9, 2.55, 3.0, 1.45,
         "credit_analyst, credit_operator,\nrisk_manager, credit_committee,\nauditor, db_admin",
         "#1e40af", title="Роли PostgreSQL")
    node(ax, 7.35, 2.55, 3.0, 1.45,
         "db_user, table_name,\noperation, record_pk,\nстарые и новые данные",
         "#7a3d5a", title="audit_log")
    node(ax, 11.1, 2.55, 3.0, 1.45,
         "триггер лимита 50% дохода\nаудит INSERT / UPDATE / DELETE\nold_data / new_data JSONB",
         "#9a3412", title="Триггеры и функции")

    # Синтетика и роли поставляют данные/права в основную БД (пунктир).
    arrow(ax, (1.9, 4.0), (11.7, 6.25), color="#6b21a8", dashed=True)
    arrow(ax, (5.4, 4.0), (12.0, 6.25), color="#1e40af", dashed=True)
    # Триггеры работают поверх основной БД и пишут журнал аудита.
    arrow(ax, (12.6, 6.25), (12.6, 4.0), color="#9a3412")
    # Триггеры пишут в журнал аудита (audit_log находится левее).
    arrow(ax, (11.1, 3.27), (10.35, 3.27), color="#9a3412")

    # side box: Python access
    node(ax, 14.3, 4.7, 2.5, 2.25,
         "db_access.py\nSELECT по borrower_id\nтранзакция + rollback\nbatch / quality\nэкспорт MV → pandas",
         "#2563eb", title="Python-доступ", fontsize=7.8)
    arrow(ax, (14.1, 6.6), (14.3, 6.6), color="#2563eb")
    node(ax, 14.3, 2.55, 2.5, 1.45,
         "CSV / DataFrame\nотчётность",
         "#475569", title="Выгрузка")
    arrow(ax, (15.55, 4.7), (15.55, 4.0), color="#2563eb")

    # quality box
    node(ax, 0.4, 0.35, 7.2, 1.2,
         "строки, пропуски, дубли по ключам,\n"
         "служебные строки (33), строки вне политики (2 749)",
         "#475569", title="Контроль качества данных", fontsize=8.0)

    out = ROOT / "docs" / "analysis" / "data_flow.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("saved", out)


if __name__ == "__main__":
    make_er()
    make_flow()
