# -*- coding: utf-8 -*-
"""
原著主角声明式开局预设与基准出生档案引擎 (core/presets.py)
====================================================================
职责：
1. 从 data/protagonist_presets.json（带 mtime 感知缓存）加载 13 位原著主角档案；
2. 消除 schema.py / state_store.py 中散落的硬编码特例（如希露菲出生月份）；
3. 支持 `turn_helper.py start --preset <角色名>` 一键生成 100% 符合原著正史的开局参数、
   初始战力、随身物、目标以及带信息差护栏的开场 NPC。
"""

import copy
import os
from typing import Any, Dict, List, Optional

from .paths import PROTAGONIST_PRESETS_FILE, load_json_safe

_PRESETS_CACHE: Optional[Dict[str, Any]] = None
_PRESETS_MTIME: float = -1.0


def load_protagonist_presets(force_reload: bool = False) -> Dict[str, Dict[str, Any]]:
    """mtime 感知加载 data/protagonist_presets.json"""
    global _PRESETS_CACHE, _PRESETS_MTIME
    mtime = os.path.getmtime(PROTAGONIST_PRESETS_FILE) if os.path.exists(PROTAGONIST_PRESETS_FILE) else -1.0
    if _PRESETS_CACHE is not None and not force_reload and mtime == _PRESETS_MTIME:
        return _PRESETS_CACHE
    raw = load_json_safe(PROTAGONIST_PRESETS_FILE, default={})
    _PRESETS_CACHE = raw.get("presets", {}) if isinstance(raw, dict) else {}
    _PRESETS_MTIME = mtime
    return _PRESETS_CACHE


def list_protagonist_presets() -> List[Dict[str, Any]]:
    presets = load_protagonist_presets()
    return [
        {
            "canonical_name": k,
            "aliases": v.get("aliases", []),
            "birth_year": v.get("birth_year"),
            "birth_month": v.get("birth_month", 1),
            "default_start_year": v.get("default_start_year"),
            "canon_chapter_id": v.get("canon_chapter_id", 0),
            "region": v.get("region", ""),
            "location": v.get("location", ""),
        }
        for k, v in presets.items()
    ]


def get_protagonist_preset(name_or_alias: str) -> Optional[Dict[str, Any]]:
    """按规范名或别名精确检索主角开局预设"""
    q = str(name_or_alias or "").strip()
    if not q:
        return None
    ql = q.lower()
    presets = load_protagonist_presets()
    if q in presets:
        return copy.deepcopy(presets[q])
    for key, rec in presets.items():
        if key.lower() == ql:
            return copy.deepcopy(rec)
        for alias in rec.get("aliases", []):
            if str(alias).lower() == ql:
                return copy.deepcopy(rec)
    # 温和前缀/包含匹配（仅针对长度 >= 2 的中文名）
    if len(q) >= 2:
        for key, rec in presets.items():
            if key in q or q in key:
                return copy.deepcopy(rec)
    return None


def infer_birth_month(protagonist_name: str, fallback: int = 1) -> int:
    """根据主角声明式预设推断准确出生月份（消除硬编码判断）"""
    preset = get_protagonist_preset(protagonist_name)
    if preset and isinstance(preset.get("birth_month"), int) and 1 <= preset["birth_month"] <= 12:
        return int(preset["birth_month"])
    return fallback
