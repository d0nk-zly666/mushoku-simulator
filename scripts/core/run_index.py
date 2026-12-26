# -*- coding: utf-8 -*-
"""
周目章节增量 SQLite FTS5 记忆索引引擎 (core/run_index.py)
====================================================================
职责：
- 在 `saves/runs/<run_id>/memory.db` 为每个周目维护轻量级、自愈、按 mtime/size 增量同步的 FTS5 索引；
- 解决长周目（几十至上百话）下 `recall` 每次全盘读取全部章节 Markdown 的 I/O 瓶颈；
- 完全遵循 `paths.py` 的 `MT_RUNTIME_DIR` 沙箱路由，绝不污染真实存档。
"""

import glob
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from .paths import resolve_runtime_path
from .storage import load_episodes, run_dir, run_memory_db_path, state_json_path
from .world_db import build_fts_match_expr, tokenize_zh_bigrams

RUN_MEMORY_DB_VERSION = "2.0"


def _ensure_schema(conn: sqlite3.Connection) -> None:
    # 若旧版曾使用 content='' 无内容 FTS5 表，自动迁移重建为支持真删除/更新的标准 FTS5 表
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'version'").fetchone()
        if row and row[0] != RUN_MEMORY_DB_VERSION:
            conn.executescript("DROP TABLE IF EXISTS chapter_fts; DROP TABLE IF EXISTS chapter_docs;")
    except sqlite3.OperationalError:
        pass
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS chapter_docs (
            doc_id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT UNIQUE NOT NULL,
            turn INTEGER,
            title TEXT DEFAULT '',
            mtime_ns INTEGER NOT NULL,
            size INTEGER NOT NULL
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS chapter_fts USING fts5(
            title_tok,
            body_tok,
            tokenize='unicode61'
        );
        """
    )


def _get_run_chapter_dir(run_id: str) -> str:
    sp = state_json_path(run_id)
    if os.path.exists(sp):
        import json
        try:
            with open(sp, "r", encoding="utf-8") as f:
                st = json.load(f)
            rel = st.get("meta", {}).get("chapter_dir")
            if rel:
                return resolve_runtime_path(rel)
        except Exception:
            pass
    return resolve_runtime_path(f"chapters/{run_id}")


def sync_run_memory_db(run_id: str, force_rebuild: bool = False) -> Dict[str, Any]:
    """增量同步指定周目的章节 FTS5 缓存（仅重索引新增或修改的章节，<1ms 稳态耗时）"""
    t0 = time.time()
    rdir = run_dir(run_id)
    os.makedirs(rdir, exist_ok=True)
    db_path = run_memory_db_path(run_id)

    if force_rebuild and os.path.exists(db_path):
        try:
            os.remove(db_path)
        except OSError:
            pass

    ch_dir = _get_run_chapter_dir(run_id)
    eps = load_episodes(run_id)
    ep_by_file = {os.path.basename(e.get("chapter_file", "")): e for e in eps}

    disk_files: Dict[str, Tuple[str, int, int]] = {}
    if os.path.exists(ch_dir):
        for fp in sorted(glob.glob(os.path.join(ch_dir, "*.md"))):
            bn = os.path.basename(fp)
            st = os.stat(fp)
            disk_files[bn] = (fp, int(st.st_mtime_ns), int(st.st_size))

    conn = sqlite3.connect(db_path)
    added = 0
    updated = 0
    removed = 0
    try:
        _ensure_schema(conn)
        cur = conn.cursor()
        existing = {
            row[1]: (int(row[0]), int(row[2]), int(row[3]))
            for row in cur.execute("SELECT doc_id, filename, mtime_ns, size FROM chapter_docs").fetchall()
        }

        # 删除已移出/回滚的章节记录
        for old_fn, (doc_id, _, _) in list(existing.items()):
            if old_fn not in disk_files:
                cur.execute("DELETE FROM chapter_fts WHERE rowid = ?", (doc_id,))
                cur.execute("DELETE FROM chapter_docs WHERE doc_id = ?", (doc_id,))
                removed += 1

        # 新增或增量更新变化的章节
        for bn, (fp, mtime_ns, size) in disk_files.items():
            prev = existing.get(bn)
            if prev and prev[1] == mtime_ns and prev[2] == size:
                continue
            with open(fp, "r", encoding="utf-8") as f:
                text = f.read()
            ep_meta = ep_by_file.get(bn, {})
            m_no = re.search(r"第(\d+)话", bn)
            turn_no = ep_meta.get("turn") or (int(m_no.group(1)) if m_no else None)
            title = ep_meta.get("title") or os.path.splitext(bn)[0]

            if prev:
                doc_id = prev[0]
                cur.execute(
                    "UPDATE chapter_docs SET turn = ?, title = ?, mtime_ns = ?, size = ? WHERE doc_id = ?",
                    (turn_no, title, mtime_ns, size, doc_id),
                )
                cur.execute("DELETE FROM chapter_fts WHERE rowid = ?", (doc_id,))
                cur.execute(
                    "INSERT INTO chapter_fts (rowid, title_tok, body_tok) VALUES (?, ?, ?)",
                    (doc_id, tokenize_zh_bigrams(title), tokenize_zh_bigrams(text)),
                )
                updated += 1
            else:
                cur.execute(
                    "INSERT INTO chapter_docs (filename, turn, title, mtime_ns, size) VALUES (?, ?, ?, ?, ?)",
                    (bn, turn_no, title, mtime_ns, size),
                )
                doc_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO chapter_fts (rowid, title_tok, body_tok) VALUES (?, ?, ?)",
                    (doc_id, tokenize_zh_bigrams(title), tokenize_zh_bigrams(text)),
                )
                added += 1

        cur.execute("INSERT OR REPLACE INTO meta VALUES ('version', ?)", (RUN_MEMORY_DB_VERSION,))
        cur.execute("INSERT OR REPLACE INTO meta VALUES ('synced_at', ?)", (time.strftime("%Y-%m-%d %H:%M:%S"),))
        cur.execute("INSERT OR REPLACE INTO meta VALUES ('indexed_docs', ?)", (str(len(disk_files)),))
        conn.commit()
    finally:
        conn.close()

    return {
        "run_id": run_id,
        "db_path": db_path,
        "indexed_docs": len(disk_files),
        "added": added,
        "updated": updated,
        "removed": removed,
        "elapsed_ms": round((time.time() - t0) * 1000, 1),
    }


def check_run_memory_db(run_id: str) -> Dict[str, Any]:
    """检测周目 memory.db 是否与当前 chapters/<run_id>/*.md 保持同步"""
    db_path = run_memory_db_path(run_id)
    ch_dir = _get_run_chapter_dir(run_id)
    disk_files: Dict[str, Tuple[int, int]] = {}
    if os.path.exists(ch_dir):
        for fp in sorted(glob.glob(os.path.join(ch_dir, "*.md"))):
            st = os.stat(fp)
            disk_files[os.path.basename(fp)] = (int(st.st_mtime_ns), int(st.st_size))

    if not disk_files:
        return {"exists": os.path.exists(db_path), "fresh": True, "disk_docs": 0, "indexed_docs": 0, "reason": "该周目暂无章节"}
    if not os.path.exists(db_path):
        return {"exists": False, "fresh": False, "disk_docs": len(disk_files), "indexed_docs": 0, "reason": "尚未建立周目 FTS5 记忆缓存 memory.db"}

    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        rows = conn.execute("SELECT filename, mtime_ns, size FROM chapter_docs").fetchall()
        idx_map = {r[0]: (int(r[1]), int(r[2])) for r in rows}
        fresh = idx_map == disk_files
        return {
            "exists": True,
            "fresh": fresh,
            "disk_docs": len(disk_files),
            "indexed_docs": len(idx_map),
            "reason": "周目记忆索引同步" if fresh else "章节正文已变动，memory.db 待增量刷新",
        }
    except Exception as e:
        return {"exists": True, "fresh": False, "disk_docs": len(disk_files), "indexed_docs": 0, "reason": f"索引异常: {e}"}
    finally:
        if conn is not None:
            conn.close()


def fts_filter_run_chapters(
    run_id: str,
    token_variant_groups: List[List[str]],
    from_turn: Optional[int] = None,
    to_turn: Optional[int] = None,
    auto_sync: bool = True,
) -> Optional[Dict[str, float]]:
    """
    利用周目 memory.db FTS5 毫秒级召回候选章节及 BM25 相关性分（返回 {filename: bm25_score}）。
    遇到单字词或索引不可用时返回 None 交由上层透明回退全盘扫。
    """
    if not token_variant_groups or not all(any(len(v) >= 2 for v in grp) for grp in token_variant_groups):
        return None
    if auto_sync:
        sync_run_memory_db(run_id)
    db_path = run_memory_db_path(run_id)
    if not os.path.exists(db_path):
        return None
    expr = build_fts_match_expr(token_variant_groups)
    if not expr:
        return None

    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        clauses = ["chapter_fts MATCH ?"]
        params: List[Any] = [expr]
        if from_turn is not None:
            clauses.append("(d.turn IS NULL OR d.turn >= ?)")
            params.append(int(from_turn))
        if to_turn is not None:
            clauses.append("(d.turn IS NULL OR d.turn <= ?)")
            params.append(int(to_turn))
        sql = f"""
            SELECT d.filename, bm25(chapter_fts, 2.5, 1.0) AS rank
            FROM chapter_fts f
            JOIN chapter_docs d ON d.doc_id = f.rowid
            WHERE {' AND '.join(clauses)}
        """
        rows = conn.execute(sql, params).fetchall()
        return {str(r[0]): float(r[1]) for r in rows}
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()
