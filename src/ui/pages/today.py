"""Bugün: açılış sayfası. Önündeki sınavlar ve bugünün en çok üç işi (plan src/today.py ve src/ui/guide.py, ekran
src/ui/todayview.py). LLM çağrısı yok. Hafta işi doğrudan sınav başlatmaz: Derslerim'de o haftanın hazırlık ekranı
açılır, düzeyi ve sayıyı öğrenci seçer. Örnek ders plana girmez.
"""

import hashlib
import json
import time

import streamlit as st

from src import today
from src.ui import courseview, data, guide, style, todayview

_CSS = """<style>
.block-container { max-width: none; width: min(1240px, calc(100vw - 300px)); margin: 0 auto; padding-left: 2.5rem; padding-right: 2.5rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
</style>"""


def _payload() -> dict:
    courses = data.course_boards()
    days = data.mastery().get("calendar", [])[-7:]
    u = data.user()
    out = {"name": (u["name"] or u["username"]).split()[0], "covers": courseview.COVERS, "exams": today.exams(courses)[:6],
           "past": ([0] * 6 + [d["exam"] + d["cards"] for d in days[:-1]])[-6:],
           "now": [days[-1]["exam"], days[-1]["cards"]] if days else [0, 0], "jobs": guide.jobs(courses)}
    out["tok"] = hashlib.sha1(json.dumps([out, time.strftime("%Y%m%d")], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return out


def _act(raw: str, jobs: list[dict]) -> None:
    a = json.loads(raw)
    if a["do"] == "course":
        guide.open_course(a["id"])
    if a["do"] == "task" and a["i"] < len(jobs):
        guide.go(jobs[a["i"]])


def render() -> None:
    style.html(_CSS)
    out = _payload()
    if raw := todayview.view(key="today", data=out):
        _act(raw, out["jobs"])


render()
