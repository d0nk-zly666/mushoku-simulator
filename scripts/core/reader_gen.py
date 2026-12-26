# -*- coding: utf-8 -*-
"""
零依赖本地沉浸式轻小说阅读馆 & 冒险档案馆生成器 v6.0 (core/reader_gen.py)
====================================================================
架构解耦：
- 前端模板/样式/脚本独立维护于 scripts/core/reader_assets/ (template.html / styles.css / app.js)；
- 本模块仅负责采集 saves/runs/*、episodes.jsonl、rolls.jsonl、chapters/<run_id>/*.md、
  data/characters.json 与 data/world_events.json，并在构建时打包为单文件离线应用 reader/index.html
  （零服务器、无外链 CDN、双击浏览器即开）。
"""

import glob
import json
import os
import re
from typing import Any, Dict, List

from .characters import load_characters_index
from .paths import atomic_write_text, count_cn_chars, get_reader_dir, get_runs_dir, resolve_runtime_path
from .state_store import get_active_run_id, load_episodes, load_rolls, load_run_state
from .world_clock import load_world_events

READER_VERSION = "7.0"
ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reader_assets")


def _load_asset(filename: str) -> str:
    fpath = os.path.join(ASSETS_DIR, filename)
    if not os.path.exists(fpath):
        raise FileNotFoundError(f"缺少阅读馆前端资产文件: {fpath}")
    with open(fpath, "r", encoding="utf-8") as f:
        return f.read()


def _collect_glossary() -> Dict[str, Dict[str, Any]]:
    idx = load_characters_index()
    glossary: Dict[str, Dict[str, Any]] = {}
    for c in idx.get("characters", []):
        if c["id"] > 64:
            continue
        glossary[c["canonical_name"]] = {
            "id": c["id"],
            "name": c["canonical_name"],
            "title": c["display_title"],
            "identity": c.get("identity", ""),
            "catchphrases": c.get("catchphrases", ""),
            "tone": c.get("tone", ""),
            "high_freq": c.get("high_freq_lines", ""),
        }
    return glossary


def _collect_all_runs_payload() -> Dict[str, Any]:
    active_rid = get_active_run_id() or ""
    runs_data: List[Dict[str, Any]] = []

    runs_dir = get_runs_dir()
    if os.path.exists(runs_dir):
        for rid in sorted(os.listdir(runs_dir)):
            st = load_run_state(rid)
            if not st:
                continue
            eps = load_episodes(rid)
            ep_by_file = {os.path.basename(e.get("chapter_file", "")): e for e in eps}

            ch_dir = resolve_runtime_path(st["meta"].get("chapter_dir", f"chapters/{rid}"))
            chapters: List[Dict[str, Any]] = []
            if os.path.exists(ch_dir):
                for idx, fpath in enumerate(sorted(glob.glob(os.path.join(ch_dir, "*.md"))), start=1):
                    bn = os.path.basename(fpath)
                    with open(fpath, "r", encoding="utf-8") as f:
                        raw = f.read()
                    lines = raw.splitlines()
                    has_h1 = bool(lines and lines[0].startswith("# "))
                    ep_meta = ep_by_file.get(bn, {})
                    title = (
                        ep_meta.get("title")
                        or (lines[0].lstrip("# ").strip() if has_h1 else re.sub(r"^第\d+话_", "", os.path.splitext(bn)[0]))
                    )
                    body = "\n".join(lines[1:] if has_h1 else lines).strip()
                    wc = ep_meta.get("word_count") or count_cn_chars(body)
                    m_no = re.search(r"第(\d+)话", bn)
                    turn_no = ep_meta.get("turn") or (int(m_no.group(1)) if m_no else idx)
                    chapters.append({
                        "turn": turn_no,
                        "filename": bn,
                        "title": title,
                        "year": ep_meta.get("year"),
                        "location": ep_meta.get("location", ""),
                        "word_count": wc,
                        "dialogues": ep_meta.get("dialogues", 0),
                        "monologues": ep_meta.get("monologues", 0),
                        "cast": ep_meta.get("cast", []),
                        "summary": ep_meta.get("summary", ""),
                        "delta": ep_meta.get("delta", {}),
                        "body": body,
                    })
            chapters.sort(key=lambda x: x["turn"])
            runs_data.append({
                "run_id": rid,
                "active": rid == active_rid,
                "state": st,
                "chapters": chapters,
                "rolls": load_rolls(rid, limit=60),
                "total_words": sum(c["word_count"] for c in chapters),
            })

    return {
        "version": READER_VERSION,
        "active_run_id": active_rid,
        "runs": runs_data,
        "glossary": _collect_glossary(),
        "world_events": load_world_events(),
    }


def build_reader_app(out_path: str = "") -> Dict[str, Any]:
    target = out_path or os.path.join(get_reader_dir(), "index.html")
    payload = _collect_all_runs_payload()
    json_str = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    tpl = _load_asset("template.html")
    css = _load_asset("styles.css")
    js = _load_asset("app.js")

    html_out = (
        tpl.replace("__READER_CSS__", css)
        .replace("__APP_DATA_JSON__", json_str)
        .replace("__READER_JS__", js)
    )
    atomic_write_text(target, html_out)

    return {
        "version": READER_VERSION,
        "output": os.path.abspath(target),
        "runs_embedded": len(payload["runs"]),
        "total_chapters": sum(len(r["chapters"]) for r in payload["runs"]),
        "glossary_count": len(payload["glossary"]),
        "size_kb": round(os.path.getsize(target) / 1024, 1),
    }


if __name__ == "__main__":
    print(json.dumps(build_reader_app(), ensure_ascii=False, indent=2))
