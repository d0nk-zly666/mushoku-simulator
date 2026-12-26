# -*- coding: utf-8 -*-
"""
周目底层原子持久化与账本/快照仓库 (core/storage.py)
====================================================================
从 state_store.py 解耦的纯存储层：
- 周目目录与文件路径映射（state.json / episodes.jsonl / rolls.jsonl / history/ / memory.db）；
- 活跃周目指针读写（.active_run）；
- 剧情账本 episodes.jsonl 与公开检定 rolls.jsonl 的原子读写；
- 回滚快照（history/snap_*.json，滚动保留最近 30 份）。
"""

import datetime
import glob
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .paths import (
    atomic_write_json,
    atomic_write_text,
    get_active_pointer_path,
    get_current_md_path,
    get_runs_dir,
    now_iso,
)


def run_dir(run_id: str) -> str:
    return os.path.join(get_runs_dir(), run_id)


def state_json_path(run_id: str) -> str:
    return os.path.join(run_dir(run_id), "state.json")


def episodes_jsonl_path(run_id: str) -> str:
    return os.path.join(run_dir(run_id), "episodes.jsonl")


def rolls_jsonl_path(run_id: str) -> str:
    return os.path.join(run_dir(run_id), "rolls.jsonl")


def run_memory_db_path(run_id: str) -> str:
    return os.path.join(run_dir(run_id), "memory.db")


def history_dir(run_id: str) -> str:
    return os.path.join(run_dir(run_id), "history")


def get_active_run_id() -> Optional[str]:
    ptr_path = get_active_pointer_path()
    if os.path.exists(ptr_path):
        with open(ptr_path, "r", encoding="utf-8") as f:
            val = f.read().strip()
        if val and os.path.exists(state_json_path(val)):
            return val
    cur_md = get_current_md_path()
    if os.path.exists(cur_md):
        with open(cur_md, "r", encoding="utf-8") as f:
            text = f.read()
        m = re.search(r"^run_id\s*:\s*([^\n]+)$", text, re.MULTILINE)
        if m:
            return m.group(1).strip().strip("'\"")
    return None


def set_active_run_id(run_id: str) -> None:
    atomic_write_text(get_active_pointer_path(), run_id.strip() + "\n")


def load_episodes(run_id: str) -> List[Dict[str, Any]]:
    p = episodes_jsonl_path(run_id)
    if not os.path.exists(p):
        return []
    out: List[Dict[str, Any]] = []
    with open(p, "r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln))
            except Exception:
                continue
    return out


def save_episodes(run_id: str, episodes: List[Dict[str, Any]]) -> str:
    p = episodes_jsonl_path(run_id)
    content = "\n".join(json.dumps(ep, ensure_ascii=False) for ep in episodes)
    if content:
        content += "\n"
    atomic_write_text(p, content)
    return p


def append_episode(run_id: str, episode: Dict[str, Any]) -> str:
    eps = load_episodes(run_id)
    replaced = False
    for idx, old in enumerate(eps):
        if old.get("turn") == episode.get("turn") or (
            old.get("chapter_file") and old.get("chapter_file") == episode.get("chapter_file")
        ):
            eps[idx] = episode
            replaced = True
            break
    if not replaced:
        eps.append(episode)
    eps.sort(key=lambda x: x.get("turn", 0))
    return save_episodes(run_id, eps)


def load_rolls(run_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    p = rolls_jsonl_path(run_id)
    if not os.path.exists(p):
        return []
    out: List[Dict[str, Any]] = []
    with open(p, "r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln))
            except Exception:
                continue
    return out[-limit:] if limit is not None else out


def save_rolls(run_id: str, rolls: List[Dict[str, Any]]) -> str:
    p = rolls_jsonl_path(run_id)
    content = "\n".join(json.dumps(r, ensure_ascii=False) for r in rolls)
    if content:
        content += "\n"
    atomic_write_text(p, content)
    return p


def append_roll(run_id: str, roll_rec: Dict[str, Any]) -> str:
    rolls = load_rolls(run_id)
    rolls.append(roll_rec)
    return save_rolls(run_id, rolls)


def _list_history_files(run_id: str) -> List[str]:
    """按写入时间与单调序号返回全部回滚快照（兼容旧版 turn_*.json 与新版 snap_*.json）"""
    hdir = history_dir(run_id)
    if not os.path.exists(hdir):
        return []
    files = glob.glob(os.path.join(hdir, "snap_*.json")) + glob.glob(os.path.join(hdir, "turn_*.json"))

    def _sort_key(fp: str) -> Tuple[int, str]:
        bn = os.path.basename(fp)
        m_seq = re.match(r"^snap_(\d+)_", bn)
        if m_seq:
            return (1, f"{int(m_seq.group(1)):09d}_{bn}")
        return (0, bn)

    return sorted(set(files), key=_sort_key)


def list_history_snapshots(run_id: str) -> List[Dict[str, Any]]:
    out = []
    for p in _list_history_files(run_id):
        try:
            with open(p, "r", encoding="utf-8") as f:
                rec = json.load(f)
            out.append({
                "file": os.path.basename(p),
                "path": p,
                "turn": int(rec.get("turn", 0)),
                "label": rec.get("label", ""),
                "recorded_at": rec.get("recorded_at", ""),
            })
        except Exception:
            continue
    return out


def record_history_snapshot(state: Dict[str, Any], label: str = "auto") -> str:
    """在状态变更前自动留存完整回滚点（state + episodes + rolls），滚动保留最近 30 份"""
    rid = state["meta"]["run_id"]
    hdir = history_dir(rid)
    os.makedirs(hdir, exist_ok=True)

    existing = _list_history_files(rid)
    next_seq = 1
    for fp in existing:
        m = re.match(r"^snap_(\d+)_", os.path.basename(fp))
        if m:
            next_seq = max(next_seq, int(m.group(1)) + 1)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    turn = int(state["meta"].get("turn", 0))
    safe_lbl = re.sub(r"[^\w\-]+", "_", label)
    snap_path = os.path.join(hdir, f"snap_{next_seq:06d}_t{turn:04d}_{ts}_{safe_lbl}.json")
    payload = {
        "schema_version": 2,
        "recorded_at": now_iso(),
        "label": label,
        "turn": turn,
        "state": state,
        "episodes": load_episodes(rid),
        "rolls": load_rolls(rid),
    }
    atomic_write_json(snap_path, payload)

    all_snaps = _list_history_files(rid)
    if len(all_snaps) > 30:
        for old_p in all_snaps[:-30]:
            try:
                os.remove(old_p)
            except OSError:
                pass
    return snap_path
