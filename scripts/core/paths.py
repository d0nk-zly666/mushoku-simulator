# -*- coding: utf-8 -*-
"""
全工作区统一路径常量、运行时沙箱路由与基础原子 IO 助手 (core/paths.py)
====================================================================
设计原则：
- 只读语料与静态知识库（knowledge / corpus / data）恒定锚定在项目根目录 ROOT_DIR；
- 可变运行时数据（saves / chapters / reader）支持通过环境变量 `MT_RUNTIME_DIR`
  或上下文管理器 `override_runtime_root(path)` 路由到独立沙箱目录，
  让自动化测试与实验彻底零污染，永不触碰玩家真实存档。
"""

import contextlib
import datetime
import json
import os
import re
import sys
import time
import uuid
from typing import Any, Iterator, Optional

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(SCRIPTS_DIR)

# 静态/只读资产目录
KNOWLEDGE_DIR = os.path.join(ROOT_DIR, "knowledge")
CARDS_DIR = os.path.join(KNOWLEDGE_DIR, "_cards")
DATA_DIR = os.path.join(ROOT_DIR, "data")
CORPUS_DIR = os.path.join(ROOT_DIR, "corpus")
WEB_CORPUS_DIR = os.path.join(CORPUS_DIR, "web_novel")
GAIDEN_CORPUS_DIR = os.path.join(CORPUS_DIR, "gaiden")

# 默认运行时目录（保持向后兼容的模块级常量）
SAVES_DIR = os.path.join(ROOT_DIR, "saves")
RUNS_DIR = os.path.join(SAVES_DIR, "runs")
SLOTS_DIR = os.path.join(SAVES_DIR, "slots")
CHAPTERS_DIR = os.path.join(ROOT_DIR, "chapters")
READER_DIR = os.path.join(ROOT_DIR, "reader")

# 数据文件常量
ALIASES_FILE = os.path.join(DATA_DIR, "aliases.json")
DUAL_POV_FILE = os.path.join(DATA_DIR, "dual_pov.json")
QA_FILE = os.path.join(DATA_DIR, "qa.json")
CHARACTERS_FILE = os.path.join(DATA_DIR, "characters.json")
STYLE_RULES_FILE = os.path.join(DATA_DIR, "style_rules.json")
CANON_TIMELINE_FILE = os.path.join(DATA_DIR, "canon_timeline.json")
WORLD_EVENTS_FILE = os.path.join(DATA_DIR, "world_events.json")
PROTAGONIST_PRESETS_FILE = os.path.join(DATA_DIR, "protagonist_presets.json")
WORLD_DB_FILE = os.path.join(DATA_DIR, "world.db")

WEB_MANIFEST_FILE = os.path.join(WEB_CORPUS_DIR, "chapter_manifest.json")
GAIDEN_MANIFEST_FILE = os.path.join(GAIDEN_CORPUS_DIR, "gaiden_manifest.json")

_RUNTIME_OVERRIDE: Optional[str] = None
_CN_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


def get_runtime_root() -> str:
    """获取可变运行时根目录（优先进程内覆盖 > 环境变量 MT_RUNTIME_DIR > ROOT_DIR）"""
    if _RUNTIME_OVERRIDE:
        return os.path.abspath(_RUNTIME_OVERRIDE)
    env_dir = os.environ.get("MT_RUNTIME_DIR", "").strip()
    if env_dir:
        return os.path.abspath(env_dir)
    return ROOT_DIR


def get_saves_dir() -> str:
    return os.path.join(get_runtime_root(), "saves")


def get_runs_dir() -> str:
    return os.path.join(get_saves_dir(), "runs")


def get_slots_dir() -> str:
    return os.path.join(get_saves_dir(), "slots")


def get_chapters_dir() -> str:
    return os.path.join(get_runtime_root(), "chapters")


def get_reader_dir() -> str:
    return os.path.join(get_runtime_root(), "reader")


def get_current_md_path() -> str:
    return os.path.join(get_saves_dir(), "current.md")


def get_active_pointer_path() -> str:
    return os.path.join(get_saves_dir(), ".active_run")


def resolve_runtime_path(rel_or_abs: str) -> str:
    """将相对运行时路径解析到当前运行时根目录；绝对路径原样返回"""
    if os.path.isabs(rel_or_abs):
        return rel_or_abs
    return os.path.join(get_runtime_root(), rel_or_abs)


def to_runtime_relpath(path: str) -> str:
    """将路径规范化为相对当前运行时根目录的 POSIX 斜杠路径"""
    return os.path.relpath(os.path.abspath(path), get_runtime_root()).replace("\\", "/")


@contextlib.contextmanager
def override_runtime_root(path: str) -> Iterator[str]:
    """临时将所有可变存档/章节/阅读馆 IO 隔离到指定沙箱目录"""
    global _RUNTIME_OVERRIDE
    prev = _RUNTIME_OVERRIDE
    _RUNTIME_OVERRIDE = os.path.abspath(path)
    try:
        yield _RUNTIME_OVERRIDE
    finally:
        _RUNTIME_OVERRIDE = prev


def ensure_utf8_stdout() -> None:
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def now_iso() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def atomic_write_text(path: str, content: str) -> None:
    """原子写文本（同目录唯一 .tmp -> 带短重试 os.replace），防止中断与 Windows 文件锁冲突"""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
        last_err: Optional[OSError] = None
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                last_err = None
                break
            except PermissionError as err:
                last_err = err
                time.sleep(0.02 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def atomic_write_json(path: str, data: Any, indent: int = 2) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=indent) + "\n")


def load_json_safe(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return {} if default is None else default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def count_cn_chars(text: str) -> int:
    return len(_CN_CHAR_RE.findall(text or ""))
