# -*- coding: utf-8 -*-
"""
引擎自检与无损自愈诊断模块 (core/doctor.py)
====================================================================
一键诊断（并可选 --fix 无损修复）运行态漂移：
1. 逐周目校验 state.json Schema v2 完整度与年龄/纪年/路径自洽；
2. 探测 state.json 文本字段（NPC 认知、摘要、事件日志）里的旧译名漂移（如 札诺巴->扎诺巴）；
3. 核查 episodes.jsonl 与 chapters/<run_id>/*.md 同步度、字数与出场人物准确性（清理旧版误判角色）；
4. 核查 data/world.db 源数据指纹新鲜度与 reader/index.html 同步状态；
5. --fix 模式安全执行升级/译名净化/账本重算/索引重建，绝不删改玩家正文或手写摘要。
"""

import glob
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from . import characters as ch_core
from . import presets as presets_core
from . import reader_gen as reader_core
from . import run_index as run_idx_core
from . import schema as schema_core
from . import state_store as ss_core
from . import world_db as db_core
from .paths import (
    PROTAGONIST_PRESETS_FILE,
    STYLE_RULES_FILE,
    get_reader_dir,
    get_runs_dir,
    load_json_safe,
    resolve_runtime_path,
)


def _normalize_terms_in_text(text: str, rules: List[Dict[str, str]]) -> Tuple[str, int]:
    if not text:
        return text, 0
    total = 0
    out = text
    for r in rules:
        wrong, pref = r["wrong"], r["preferred"]
        cnt = out.count(wrong)
        if cnt > 0:
            out = out.replace(wrong, pref)
            total += cnt
    return out, total


def _clean_state_terms(st: Dict[str, Any], rules: List[Dict[str, str]]) -> int:
    total = 0
    st["recent_summary"], c = _normalize_terms_in_text(st.get("recent_summary", ""), rules)
    total += c
    for ev in st.get("event_log", []):
        ev["event"], c = _normalize_terms_in_text(ev.get("event", ""), rules)
        total += c
    for npc in st.get("npcs", []):
        npc["name"], c = _normalize_terms_in_text(npc.get("name", ""), rules)
        total += c
        npc["notes"], c = _normalize_terms_in_text(npc.get("notes", ""), rules)
        total += c
        new_k = []
        for item in npc.get("knows", []):
            fixed, c = _normalize_terms_in_text(item, rules)
            total += c
            new_k.append(fixed)
        npc["knows"] = new_k
        new_u = []
        for item in npc.get("unaware_of", []):
            fixed, c = _normalize_terms_in_text(item, rules)
            total += c
            new_u.append(fixed)
        npc["unaware_of"] = new_u
    return total


def run_doctor(fix: bool = False, run_id: Optional[str] = None, check_global: bool = True) -> Dict[str, Any]:
    style_cfg = load_json_safe(STYLE_RULES_FILE, default={})
    term_rules = style_cfg.get("preferred_terms", [])

    issues: List[Dict[str, Any]] = []
    fixes: List[str] = []

    runs_dir = get_runs_dir()
    active_rid = ss_core.get_active_run_id()
    target_runs: List[str] = []
    if run_id:
        target_runs = [run_id]
    elif os.path.exists(runs_dir):
        target_runs = sorted(
            d for d in os.listdir(runs_dir)
            if os.path.exists(ss_core.state_json_path(d))
        )

    runs_checked = 0
    any_state_changed = False

    for rid in target_runs:
        s_path = ss_core.state_json_path(rid)
        if not os.path.exists(s_path):
            issues.append({"scope": rid, "severity": "ERROR", "message": f"周目 `{rid}` 缺少 state.json"})
            continue
        runs_checked += 1
        with open(s_path, "r", encoding="utf-8") as f:
            raw_state = json.load(f)

        val = schema_core.validate_state(raw_state, check_files=True)
        for e in val["errors"]:
            issues.append({"scope": rid, "severity": "ERROR", "message": e})
        for w in val["warnings"]:
            issues.append({"scope": rid, "severity": "WARN", "message": w})

        state_dirty = raw_state.get("schema_version") != schema_core.STATE_SCHEMA_VERSION
        norm_st = schema_core.normalize_state(raw_state)

        # 检测 state.json 内部译名漂移
        probe_copy = json.loads(json.dumps(norm_st))
        drift_cnt = _clean_state_terms(probe_copy, term_rules)
        if drift_cnt > 0:
            issues.append({
                "scope": rid,
                "severity": "WARN",
                "message": f"state.json 含 {drift_cnt} 处非规范异译名（如 札诺巴/路克 等）",
            })
            if fix:
                norm_st = probe_copy
                state_dirty = True
                fixes.append(f"`{rid}`: 净化 state.json 内 {drift_cnt} 处规范译名")

        if fix and state_dirty:
            ss_core.save_run_state(norm_st, render_current=(rid == active_rid), set_active=(rid == active_rid))
            any_state_changed = True
            fixes.append(f"`{rid}`: 已同步 state.json 至 Schema v{schema_core.STATE_SCHEMA_VERSION}")

        # 核查 chapters/ 与 episodes.jsonl 一致性 + 重算出场人物去噪
        ch_dir = resolve_runtime_path(norm_st["meta"].get("chapter_dir", f"chapters/{rid}"))
        eps = ss_core.load_episodes(rid)
        ep_by_file = {os.path.basename(e.get("chapter_file", "")): e for e in eps}
        ch_files = sorted(glob.glob(os.path.join(ch_dir, "第*话_*.md"))) if os.path.exists(ch_dir) else []

        if ch_files:
            rebuilt_eps: List[Dict[str, Any]] = []
            ep_drifts = 0
            prot_name = norm_st["protagonist"]["name"]
            for idx, fp in enumerate(ch_files, start=1):
                bn = os.path.basename(fp)
                m = re.search(r"第(\d+)话_", bn)
                t_no = int(m.group(1)) if m else idx
                old = ep_by_file.get(bn)
                fresh = ss_core.extract_episode_meta_from_file(
                    chapter_path=fp,
                    turn=t_no,
                    protagonist=prot_name,
                    year=old.get("year") if old else None,
                    month=old.get("month") if old else None,
                    location=old.get("location", "") if old else "",
                    canon_ids=old.get("canon_ids", []) if old else [],
                    summary=old.get("summary", "") if old else "",
                    cliffhanger=old.get("cliffhanger", "") if old else "",
                )
                if not old:
                    ep_drifts += 1
                    issues.append({"scope": rid, "severity": "WARN", "message": f"章节 `{bn}` 未记入 episodes.jsonl"})
                else:
                    if old.get("cast", []) != fresh.get("cast", []) or old.get("word_count") != fresh.get("word_count"):
                        ep_drifts += 1
                rebuilt_eps.append(fresh)

            if ep_drifts > 0:
                issues.append({
                    "scope": rid,
                    "severity": "WARN",
                    "message": f"episodes.jsonl 有 {ep_drifts} 话元数据（出场人物/字数/漏记）与磁盘正文存在漂移",
                })
                if fix:
                    ss_core.save_episodes(rid, rebuilt_eps)
                    any_state_changed = True
                    fixes.append(f"`{rid}`: 无损刷新 {len(rebuilt_eps)} 话 episodes.jsonl 账本与出场人物（保留全部摘要与钩子）")

            # 核查周目增量 FTS5 记忆缓存 memory.db 新鲜度
            mem_status = run_idx_core.check_run_memory_db(rid)
            if not mem_status["fresh"]:
                issues.append({"scope": f"{rid}/memory.db", "severity": "WARN", "message": mem_status["reason"]})
                if fix:
                    sync_res = run_idx_core.sync_run_memory_db(rid)
                    fixes.append(f"`{rid}`: 增量同步周目 FTS5 记忆缓存 ({sync_res['indexed_docs']} 话)")

    # 全局配置、FTS5 新鲜度与阅读馆新鲜度检查
    db_status = None
    if check_global:
        if not os.path.exists(PROTAGONIST_PRESETS_FILE) or len(presets_core.load_protagonist_presets(force_reload=True)) < 12:
            issues.append({"scope": "presets", "severity": "ERROR", "message": "data/protagonist_presets.json 缺失或主角预设不足 12 位"})

        db_status = db_core.check_world_db_freshness()
        if not db_status["fresh"]:
            issues.append({"scope": "world.db", "severity": "WARN", "message": db_status["reason"]})
            if fix:
                db_core.build_world_db()
                fixes.append("重建 data/world.db FTS5 全文索引并写入最新源指纹")
                db_status = db_core.check_world_db_freshness()

        reader_html = os.path.join(get_reader_dir(), "index.html")
        reader_stale = not os.path.exists(reader_html)
        if not reader_stale and active_rid and os.path.exists(ss_core.state_json_path(active_rid)):
            r_mtime = os.path.getmtime(reader_html)
            s_mtime = os.path.getmtime(ss_core.state_json_path(active_rid))
            if s_mtime > r_mtime + 2:
                reader_stale = True
        if reader_stale or any_state_changed:
            if reader_stale:
                issues.append({"scope": "reader", "severity": "WARN", "message": "reader/index.html 缺失或落后于最新存档"})
            if fix:
                reader_core.build_reader_app()
                fixes.append("同步重建本地沉浸阅读馆 reader/index.html")

    has_error = any(i["severity"] == "ERROR" for i in issues)
    status = "FIXED" if (fix and fixes and not has_error) else ("ERROR" if has_error else ("WARN" if issues else "HEALTHY"))
    return {
        "status": status,
        "runs_checked": runs_checked,
        "issues_count": len(issues),
        "issues": issues,
        "fixes_applied": fixes,
        "world_db": db_status,
    }


def print_doctor_report(rep: Dict[str, Any]) -> None:
    icon = "✅" if rep["status"] in ("HEALTHY", "FIXED") else ("⚠️" if rep["status"] == "WARN" else "❌")
    print("=" * 72)
    print(f"{icon} 引擎运行态自检诊断 [{rep['status']}] | 已检周目: {rep['runs_checked']} 个 | 发现项: {rep['issues_count']}")
    print("=" * 72)
    if rep["issues"]:
        print("\n▶ 诊断明细：")
        for it in rep["issues"]:
            badge = "❌" if it["severity"] == "ERROR" else "⚠️"
            print(f"  {badge} [{it['scope']}] {it['message']}")
    else:
        print("  ✓ 所有周目状态机、剧情账本、FTS5 索引与阅读馆均处于健康同步态。")
    if rep["fixes_applied"]:
        print("\n🔧 已自动修复：")
        for fx in rep["fixes_applied"]:
            print(f"  ✓ {fx}")
    elif rep["issues"]:
        print("\n💡 可运行 `python scripts/turn_helper.py doctor --fix` 一键无损修复以上漂移项。")
    print("=" * 72)
