#!/usr/bin/env python3
"""Рисунок 4 для отчёта ДЗ1: разложение времени по слоям."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


operations = [
    "GET /api/loans",
    "GET /api/loans\n?status=overdue",
    "GET /api/loans\n?q=книга",
    "GET /api/loans/1",
    "GET /api/summary",
]
db_ms = [6.00, 6.72, 322.65, 0.67, 168.41]
app_ms = [2.54, 3.14, 6.97, 1.22, 712.23]


fig, ax = plt.subplots(figsize=(10, 5))
x = np.arange(len(operations))
width = 0.6

ax.bar(x, db_ms, width, label="В базе данных", color="#1f6f54")
ax.bar(x, app_ms, width, bottom=db_ms,
       label="В коде приложения", color="#e08a3c")

ax.set_ylabel("Время ответа, мс", fontsize=12)
ax.set_title("Разложение времени ответа на слои (рабочий объём, 80 000 выдач)",
             fontsize=13)
ax.set_xticks(x)
ax.set_xticklabels(operations, fontsize=10)
ax.legend(fontsize=11)
ax.grid(axis="y", linestyle="--", alpha=0.4)

for i in range(len(operations)):
    total = db_ms[i] + app_ms[i]
    ax.text(i, total + max(db_ms) * 0.02, f"{total:.1f} мс",
            ha="center", fontsize=9, fontweight="bold")

plt.tight_layout()
out = Path(__file__).resolve().parents[1] / "Рисунок_4.png"
plt.savefig(out, dpi=200, bbox_inches="tight")
print(f"Сохранено: {out}")
