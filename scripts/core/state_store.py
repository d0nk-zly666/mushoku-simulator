# -*- coding: utf-8 -*-
"""
分层状态机与周目生命周期门面 (core/state_store.py v7.0)
====================================================================
职责瘦身与向后兼容门面：
- 底层存储与账本快照 -> `core/storage.py`
- 状态补丁归约与差分 -> `core/state_patch.py`
- 存档编解码与章节抽出 -> `core/save_codec.py`
- 本模块聚焦周目全生命周期编排：建档（含 13 主角预设）、读档、快照、平行分叉、一键悔棋与迁移，
  同时 100% 向下兼容重导出全部旧公开符号，零破坏任何调用方。
"""

import glob
import json
import os
import re
import shutil
from typing import Any, Dict, List, Optional, Tuple

from .characters import resolve_characters
from .paths import (
    SAVES_DIR,
    atomic_write_json,
    atomic_write_text,
    get_current_md_path,
    get_runs_dir,
    get_slots_dir,
    now_iso,
    resolve_runtime_path,
    to_runtime_relpath,
)
from .presets import get_protagonist_preset, infer_birth_month
from .save_codec import (
    _parse_combat_line,
    extract_episode_meta_from_file,
    parse_markdown_save_to_state,
    parse_save_frontmatter,
    render_save_markdown,
    render_status_card,
)
from .schema import compute_exact_age, infer_season, normalize_npc, normalize_state
from .state_patch import (
    _parse_thread_spec,
    apply_state_patch,
    apply_state_patch_detailed,
    compute_state_delta,
)
from .storage import (
    _list_history_files,
    append_episode,
    append_roll,
    episodes_jsonl_path,
    get_active_run_id,
    history_dir,
    list_history_snapshots,
    load_episodes,
    load_rolls,
    record_history_snapshot,
    rolls_jsonl_path,
    run_dir,
    run_memory_db_path,
    save_episodes,
    save_rolls,
    set_active_run_id,
    state_json_path,
)

# 保持向后兼容的模块级常量与助手别名
CURRENT_MD_PATH = os.path.join(SAVES_DIR, "current.md")
ACTIVE_POINTER_PATH = os.path.join(SAVES_DIR, ".active_run")
_now_iso = now_iso
_atomic_write_text = atomic_write_text
_atomic_write_json = atomic_write_json


def load_run_state(run_id: str) -> Optional[Dict[str, Any]]:
    p = state_json_path(run_id)
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return normalize_state(json.load(f))


def load_active_state() -> Optional[Dict[str, Any]]:
    rid = get_active_run_id()
    if rid:
        st = load_run_state(rid)
        if st:
            return st
    cur_md = get_current_md_path()
    if os.path.exists(cur_md):
        st = parse_markdown_save_to_state(cur_md)
        if st and st.get("meta", {}).get("run_id"):
            save_run_state(st, render_current=False)
            set_active_run_id(st["meta"]["run_id"])
            return st
    return None


def save_run_state(
    state: Dict[str, Any],
    render_current: bool = True,
    set_active: bool = True,
) -> str:
    """持久化 state.json（自动归一化至 Schema v2），并按需渲染 saves/current.md"""
    state = normalize_state(state)
    rid = state["meta"]["run_id"]
    state["meta"]["updated_at"] = now_iso()

    s_path = state_json_path(rid)
    atomic_write_json(s_path, state)
    if set_active:
        set_active_run_id(rid)
    if render_current:
        md = render_save_markdown(state)
        atomic_write_text(get_current_md_path(), md)
    return s_path


def save_snapshot(
    name: Optional[str] = None,
    state: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """将当前周目同时保存为可读 Markdown + 结构化 JSON 快照到 saves/slots/"""
    st = normalize_state(state or load_active_state() or {})
    if not st or not st["meta"].get("run_id"):
        raise RuntimeError("当前无活跃存档可供保存快照")
    rid = st["meta"]["run_id"]
    year = st["time_location"]["year"]
    safe_name = (
        re.sub(r"[^\w\-\u4e00-\u9fff]+", "_", name.strip())
        if name
        else f"{rid}_{year}_t{st['meta']['turn']}"
    )
    slots_dir = get_slots_dir()
    os.makedirs(slots_dir, exist_ok=True)

    md_path = os.path.join(slots_dir, f"{safe_name}.md")
    js_path = os.path.join(slots_dir, f"{safe_name}.json")
    atomic_write_text(md_path, render_save_markdown(st, title_suffix=" · 快照"))
    atomic_write_json(js_path, st)
    return md_path, js_path


def create_new_run(
    run_id: str,
    protagonist: str,
    birth_year: int,
    start_year: int,
    start_month: int = 1,
    season: Optional[str] = None,
    region: str = "中央大陆",
    location: str = "布耶纳村",
    race_origin: str = "人族",
    identity: str = "",
    flaw: str = "待定",
    game_mode: str = "canon",
    output_mode: str = "file",
    canon_chapter_id: int = 0,
    danger_level: str = "白级(极度安全)",
    sword_styles: str = "未习得",
    magic_tiers: str = "未习得",
    touki: str = "未觉醒",
    special_eyes: str = "无",
    inventory: Optional[List[str]] = None,
    goals: Optional[List[str]] = None,
    birth_month: Optional[int] = None,
    starter_npcs: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """开启全新周目（/start）：自动归档旧档 -> 建目录 -> 初始化 Schema v2 状态机"""
    safe_rid = re.sub(r"[^\w\-]+", "_", run_id.strip())
    archived_old = None
    old_state = load_active_state()
    if old_state and old_state["meta"]["run_id"] != safe_rid:
        md_p, _ = save_snapshot(name=old_state["meta"]["run_id"], state=old_state)
        archived_old = md_p

    ch_dir_rel = f"chapters/{safe_rid}"
    os.makedirs(resolve_runtime_path(ch_dir_rel), exist_ok=True)
    os.makedirs(run_dir(safe_rid), exist_ok=True)

    resolved = resolve_characters(protagonist)
    char_id = resolved[0]["id"] if len(resolved) == 1 else None
    bm = birth_month if birth_month is not None else infer_birth_month(protagonist)
    age = compute_exact_age(birth_year, start_year, bm, start_month)
    norm_starter_npcs = [normalize_npc(n, default_turn=0) for n in (starter_npcs or []) if isinstance(n, dict) and n.get("name")]

    state: Dict[str, Any] = normalize_state({
        "meta": {
            "run_id": safe_rid,
            "turn": 0,
            "game_mode": game_mode,
            "output_mode": output_mode,
            "chapter_dir": ch_dir_rel,
            "last_chapter": "",
            "created_at": now_iso(),
            "updated_at": now_iso(),
        },
        "protagonist": {
            "name": protagonist,
            "char_id": char_id,
            "race_origin": race_origin,
            "birth_year": birth_year,
            "birth_month": bm,
            "age": age,
            "identity": identity or protagonist,
            "flaw": flaw,
        },
        "time_location": {
            "year": start_year,
            "month": start_month,
            "season": season or infer_season(start_month),
            "region": region,
            "location": location,
            "danger_level": danger_level,
        },
        "status": {
            "health": "健康",
            "injuries": [],
            "mental": "初临六面世界，心境清明",
            "mana_pct": 100,
            "mana_tier": "盈满",
        },
        "combat": {
            "sword_styles": sword_styles,
            "magic_tiers": magic_tiers,
            "touki": touki,
            "special_eyes": special_eyes,
        },
        "inventory": inventory or [],
        "currency": "",
        "canon": {
            "chapter_id": canon_chapter_id,
            "coverage": "interlude" if game_mode == "free" else "done",
            "node_desc": "新周目启程" if game_mode == "free" else f"正史起点（manifest ID: {canon_chapter_id}）",
            "divergence_pct": 100.0 if game_mode == "canon" else 0.0,
            "butterflies": [],
        },
        "goals": goals or ["立足当下，摸清周遭局势"],
        "threads": [],
        "npcs": norm_starter_npcs,
        "recent_summary": f"甲龙历 {start_year} 年，{protagonist}于{region}·{location}开启新的人生篇章。",
        "event_log": [
            {"when": f"甲龙历 {start_year} 年", "event": f"新周目启程：{protagonist}降生/立足于{location}"}
        ],
    })

    save_run_state(state, render_current=True, set_active=True)
    return state, archived_old


def create_new_run_from_preset(
    preset_name: str,
    run_id: Optional[str] = None,
    start_year: Optional[int] = None,
    start_month: Optional[int] = None,
    game_mode: str = "canon",
    output_mode: str = "file",
    overrides: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """根据 data/protagonist_presets.json 一键创建 100% 符合原著正史的开局周目"""
    preset = get_protagonist_preset(preset_name)
    if not preset:
        raise KeyError(f"未找到名为「{preset_name}」的原著主角预设（可用 preset 见 data/protagonist_presets.json）")
    ov = overrides or {}
    y = int(start_year if start_year is not None else preset["default_start_year"])
    m = int(start_month if start_month is not None else preset.get("default_start_month", 1))
    canon_name = preset["canonical_name"]
    rid = run_id or f"{canon_name}_{y}_{game_mode}"
    return create_new_run(
        run_id=rid,
        protagonist=canon_name,
        birth_year=int(ov.get("birth_year") if ov.get("birth_year") is not None else preset["birth_year"]),
        birth_month=int(ov.get("birth_month") if ov.get("birth_month") is not None else preset.get("birth_month", 1)),
        start_year=y,
        start_month=m,
        season=ov.get("season"),
        region=ov.get("region") or preset.get("region", "中央大陆"),
        location=ov.get("location") or preset.get("location", "布耶纳村"),
        race_origin=ov.get("race_origin") or preset.get("race_origin", "人族"),
        identity=ov.get("identity") or preset.get("identity", canon_name),
        flaw=ov.get("flaw") or preset.get("flaw", "待定"),
        game_mode=game_mode,
        output_mode=output_mode,
        canon_chapter_id=int(ov.get("canon_chapter_id") if ov.get("canon_chapter_id") is not None else preset.get("canon_chapter_id", 0)),
        danger_level=ov.get("danger_level") or preset.get("danger_level", "白级(极度安全)"),
        sword_styles=ov.get("sword_styles") or preset.get("sword_styles", "未习得"),
        magic_tiers=ov.get("magic_tiers") or preset.get("magic_tiers", "未习得"),
        touki=ov.get("touki") or preset.get("touki", "未觉醒"),
        special_eyes=ov.get("special_eyes") or preset.get("special_eyes", "无"),
        inventory=ov.get("inventory") if ov.get("inventory") is not None else list(preset.get("inventory", [])),
        goals=ov.get("goals") if ov.get("goals") is not None else list(preset.get("goals", [])),
        starter_npcs=list(preset.get("starter_npcs", [])),
    )


def load_run_or_slot(target: str) -> Tuple[Dict[str, Any], Optional[str]]:
    """切换至指定 run_id 或 saves/slots/<name>，切换前自动备份当前周目"""
    target_clean = target.strip().removesuffix(".md").removesuffix(".json")
    loaded_state = None
    slots_dir = get_slots_dir()

    if os.path.exists(state_json_path(target_clean)):
        loaded_state = load_run_state(target_clean)
    elif os.path.exists(os.path.join(slots_dir, f"{target_clean}.json")):
        with open(os.path.join(slots_dir, f"{target_clean}.json"), "r", encoding="utf-8") as f:
            loaded_state = normalize_state(json.load(f))
    elif os.path.exists(os.path.join(slots_dir, f"{target_clean}.md")):
        loaded_state = parse_markdown_save_to_state(os.path.join(slots_dir, f"{target_clean}.md"))
    else:
        raise FileNotFoundError(f"未找到名为「{target}」的周目或存档快照")

    if not loaded_state:
        raise RuntimeError(f"无法解析存档：{target}")

    archived_old = None
    old_state = load_active_state()
    if old_state and old_state["meta"]["run_id"] != loaded_state["meta"]["run_id"]:
        md_p, _ = save_snapshot(name=old_state["meta"]["run_id"], state=old_state)
        archived_old = md_p

    save_run_state(loaded_state, render_current=True, set_active=True)
    return loaded_state, archived_old


def list_runs_and_slots() -> Dict[str, Any]:
    active_rid = get_active_run_id()
    runs_dir = get_runs_dir()
    slots_dir = get_slots_dir()
    runs = []
    if os.path.exists(runs_dir):
        for rid in sorted(os.listdir(runs_dir)):
            st = load_run_state(rid)
            if not st:
                continue
            eps = load_episodes(rid)
            open_threads = sum(1 for t in st.get("threads", []) if t.get("status") == "open")
            runs.append({
                "run_id": rid,
                "active": rid == active_rid,
                "protagonist": st["protagonist"]["name"],
                "game_mode": st["meta"].get("game_mode", "canon"),
                "turn": st["meta"].get("turn", 0),
                "year": st["time_location"]["year"],
                "age": st["protagonist"]["age"],
                "episodes_logged": len(eps),
                "total_words": sum(e.get("word_count", 0) for e in eps),
                "open_threads": open_threads,
                "canon_chapter_id": st["canon"].get("chapter_id", 0),
                "parent_run_id": st["meta"].get("parent_run_id", ""),
                "forked_from_turn": st["meta"].get("forked_from_turn"),
            })
    slots = []
    if os.path.exists(slots_dir):
        seen = set()
        for f in sorted(os.listdir(slots_dir)):
            if not (f.endswith(".md") or f.endswith(".json")):
                continue
            stem = os.path.splitext(f)[0]
            if stem in seen:
                continue
            seen.add(stem)
            slots.append({
                "name": stem,
                "has_json": os.path.exists(os.path.join(slots_dir, stem + ".json")),
                "has_md": os.path.exists(os.path.join(slots_dir, stem + ".md")),
            })
    return {"active_run_id": active_rid, "runs": runs, "slots": slots}


def rollback_run(to_turn: Optional[int] = None) -> Dict[str, Any]:
    """一键悔棋回滚至上一个状态点（或指定轮次），同步恢复 episodes 与 rolls，撤回章节安全移入 _reverted/"""
    cur = load_active_state()
    if not cur:
        raise RuntimeError("当前无活跃周目")
    rid = cur["meta"]["run_id"]
    cur_turn = int(cur["meta"].get("turn", 0))
    snaps = _list_history_files(rid)
    if not snaps:
        raise RuntimeError(f"周目 `{rid}` 暂无可回滚的历史快照（历史快照会在每次 commit/set/timeskip 前自动记录）")

    chosen_idx = None
    chosen_rec = None
    if to_turn is not None:
        for idx in range(len(snaps) - 1, -1, -1):
            with open(snaps[idx], "r", encoding="utf-8") as f:
                rec = json.load(f)
            if int(rec.get("turn", -1)) == to_turn:
                chosen_idx = idx
                chosen_rec = rec
                break
        if chosen_idx is None or chosen_rec is None:
            raise FileNotFoundError(f"未找到第 {to_turn} 轮的历史回滚点")
    else:
        chosen_idx = len(snaps) - 1
        with open(snaps[chosen_idx], "r", encoding="utf-8") as f:
            chosen_rec = json.load(f)

    snap_path = snaps[chosen_idx]
    restored_state = normalize_state(chosen_rec["state"])
    restored_eps = chosen_rec.get("episodes", [])
    restored_rolls = chosen_rec.get("rolls", None)
    restored_turn = int(restored_state["meta"].get("turn", 0))

    ch_dir = resolve_runtime_path(cur["meta"].get("chapter_dir", f"chapters/{rid}"))
    reverted_files: List[str] = []
    if os.path.exists(ch_dir) and restored_turn < cur_turn:
        rev_dir = os.path.join(ch_dir, "_reverted")
        for fp in sorted(glob.glob(os.path.join(ch_dir, "第*话_*.md"))):
            m = re.search(r"第(\d+)话_", os.path.basename(fp))
            if m and int(m.group(1)) > restored_turn:
                os.makedirs(rev_dir, exist_ok=True)
                dst = os.path.join(rev_dir, os.path.basename(fp))
                shutil.move(fp, dst)
                reverted_files.append(to_runtime_relpath(dst))

    save_episodes(rid, restored_eps)
    if restored_rolls is not None:
        save_rolls(rid, restored_rolls)
    save_run_state(restored_state, render_current=True, set_active=True)

    for p in snaps[chosen_idx:]:
        try:
            os.remove(p)
        except OSError:
            pass

    return {
        "run_id": rid,
        "from_turn": cur_turn,
        "to_turn": restored_turn,
        "restored_from": os.path.basename(snap_path),
        "reverted_files": reverted_files,
        "rolls_restored": len(restored_rolls) if restored_rolls is not None else None,
        "state": restored_state,
    }


def fork_run(
    new_run_id: str,
    from_turn: Optional[int] = None,
    new_mode: Optional[str] = None,
    butterfly: str = "",
    switch: bool = True,
) -> Dict[str, Any]:
    """平行世界线分叉：从当前活跃周目克隆独立 IF 世界线（含章节、账本与 rolls），父周目 0 污染"""
    src_state = load_active_state()
    if not src_state:
        raise RuntimeError("当前无活跃周目可供分叉")
    src_rid = src_state["meta"]["run_id"]
    safe_new = re.sub(r"[^\w\-]+", "_", new_run_id.strip())
    if not safe_new or safe_new == src_rid:
        raise ValueError("新分支 run_id 非法或与当前周目重名")
    if os.path.exists(state_json_path(safe_new)):
        raise FileExistsError(f"周目 `{safe_new}` 已存在，请换一个新的分支名")

    src_eps = load_episodes(src_rid)
    src_rolls = load_rolls(src_rid)
    cur_turn = int(src_state["meta"].get("turn", 0))
    target_turn = from_turn if from_turn is not None else cur_turn
    if target_turn < 0 or target_turn > cur_turn:
        raise ValueError(f"分叉目标轮次 {target_turn} 超出当前周目范围 0~{cur_turn}")

    fork_state = normalize_state(src_state)
    fork_rolls = list(src_rolls)
    state_source = "current"

    if from_turn is not None and from_turn < cur_turn:
        found_hist = False
        for p in reversed(_list_history_files(src_rid)):
            with open(p, "r", encoding="utf-8") as f:
                hrec = json.load(f)
            if int(hrec.get("turn", -1)) == from_turn:
                fork_state = normalize_state(hrec["state"])
                src_eps = hrec.get("episodes", src_eps)
                if hrec.get("rolls") is not None:
                    fork_rolls = hrec["rolls"]
                state_source = "history"
                found_hist = True
                break
        if not found_hist:
            state_source = "episode_inferred"
            target_ep = next((e for e in reversed(src_eps) if int(e.get("turn", 0)) <= target_turn), None)
            if target_ep:
                if target_ep.get("year") is not None:
                    fork_state["time_location"]["year"] = int(target_ep["year"])
                    fork_state["protagonist"]["age"] = compute_exact_age(
                        int(fork_state["protagonist"]["birth_year"]),
                        int(target_ep["year"]),
                        fork_state["protagonist"].get("birth_month"),
                        target_ep.get("month"),
                    )
                if target_ep.get("month") is not None:
                    fork_state["time_location"]["month"] = int(target_ep["month"])
                    fork_state["time_location"]["season"] = infer_season(int(target_ep["month"]))
                if target_ep.get("location"):
                    fork_state["time_location"]["location"] = target_ep["location"]
                if target_ep.get("canon_ids"):
                    fork_state["canon"]["chapter_id"] = int(target_ep["canon_ids"][-1])
                if target_ep.get("summary"):
                    fork_state["recent_summary"] = target_ep["summary"]
            fork_rolls = [r for r in fork_rolls if r.get("turn") is None or int(r["turn"]) <= target_turn]

    new_ch_dir_rel = f"chapters/{safe_new}"
    src_ch_dir = resolve_runtime_path(src_state["meta"].get("chapter_dir", f"chapters/{src_rid}"))
    new_ch_dir = resolve_runtime_path(new_ch_dir_rel)
    os.makedirs(new_ch_dir, exist_ok=True)
    os.makedirs(run_dir(safe_new), exist_ok=True)

    copied_chapters = 0
    if os.path.exists(src_ch_dir):
        for fp in sorted(glob.glob(os.path.join(src_ch_dir, "第*话_*.md"))):
            m = re.search(r"第(\d+)话_", os.path.basename(fp))
            if m and int(m.group(1)) <= target_turn:
                shutil.copy2(fp, os.path.join(new_ch_dir, os.path.basename(fp)))
                copied_chapters += 1

    fork_eps = []
    for e in src_eps:
        if int(e.get("turn", 0)) <= target_turn:
            ne = dict(e)
            if ne.get("chapter_file"):
                ne["chapter_file"] = f"{new_ch_dir_rel}/{os.path.basename(ne['chapter_file'])}"
            fork_eps.append(ne)

    fork_state["meta"]["run_id"] = safe_new
    fork_state["meta"]["turn"] = target_turn
    fork_state["meta"]["parent_run_id"] = src_rid
    fork_state["meta"]["forked_from_turn"] = target_turn
    fork_state["meta"]["chapter_dir"] = new_ch_dir_rel
    fork_state["meta"]["last_chapter"] = fork_eps[-1]["chapter_file"] if fork_eps else ""
    fork_state["meta"]["created_at"] = now_iso()
    if new_mode in ("canon", "free"):
        fork_state["meta"]["game_mode"] = new_mode
    if butterfly:
        fork_state["canon"].setdefault("butterflies", []).append(butterfly)
        fork_state["canon"]["divergence_pct"] = max(0.0, float(fork_state["canon"].get("divergence_pct", 100.0)) - 10.0)
        fork_state["event_log"].insert(
            0,
            {"when": f"甲龙历 {fork_state['time_location']['year']} 年（世界线分叉）", "event": f"自 `{src_rid}` 第{target_turn}轮分叉：{butterfly}"},
        )

    if switch:
        save_snapshot(name=src_rid, state=src_state)

    save_episodes(safe_new, fork_eps)
    if fork_rolls:
        save_rolls(safe_new, fork_rolls)
    save_run_state(fork_state, render_current=switch, set_active=switch)

    return {
        "new_run_id": safe_new,
        "parent_run_id": src_rid,
        "fork_turn": target_turn,
        "state_source": state_source,
        "copied_chapters": copied_chapters,
        "copied_rolls": len(fork_rolls),
        "switched": switch,
        "game_mode": fork_state["meta"]["game_mode"],
        "state": fork_state,
    }


def migrate_workspace_saves() -> Dict[str, Any]:
    """将现有 saves/current.md、saves/slots/*.md 与 chapters/<run_id>/ 通用无损迁移至分层状态机（零特定周目硬编码）"""
    os.makedirs(get_runs_dir(), exist_ok=True)
    migrated_runs = []

    for md_p in sorted(glob.glob(os.path.join(get_slots_dir(), "*.md"))):
        st = parse_markdown_save_to_state(md_p)
        rid = st["meta"]["run_id"]
        if not os.path.exists(state_json_path(rid)):
            save_run_state(st, render_current=False, set_active=False)
        slot_js = os.path.splitext(md_p)[0] + ".json"
        if not os.path.exists(slot_js):
            atomic_write_json(slot_js, st)
        migrated_runs.append(rid)

    cur_md = get_current_md_path()
    if os.path.exists(cur_md):
        cur = parse_markdown_save_to_state(cur_md)
        rid = cur["meta"]["run_id"]
        save_run_state(cur, render_current=True, set_active=True)

        ch_dir = resolve_runtime_path(cur["meta"]["chapter_dir"])
        if os.path.exists(ch_dir):
            eps = []
            last_known_year = cur["time_location"].get("year")
            for fpath in sorted(glob.glob(os.path.join(ch_dir, "第*话_*.md"))):
                m = re.search(r"第(\d+)话_", os.path.basename(fpath))
                t_no = int(m.group(1)) if m else len(eps) + 1
                ep_rec = extract_episode_meta_from_file(
                    chapter_path=fpath,
                    turn=t_no,
                    protagonist=cur["protagonist"]["name"],
                )
                if ep_rec.get("year") is not None:
                    last_known_year = ep_rec["year"]
                else:
                    ep_rec["year"] = last_known_year
                eps.append(ep_rec)
            if eps:
                save_episodes(rid, eps)
        migrated_runs.append(f"{rid}(active)")

    return {"migrated": sorted(set(migrated_runs))}
