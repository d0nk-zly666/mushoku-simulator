# -*- coding: utf-8 -*-
"""
零依赖 SQLite FTS5 全文检索引擎 v6.0 (core/world_db.py)
====================================================================
纯 Python 标准库 sqlite3 + FTS5 构建本地数据库 data/world.db：
- 索引全部 445 篇原著语料（283 正传 + 162 外传，挂接时空/POV 元数据）；
- 索引 knowledge/01~08 全量设定切片与 28 项世界时钟事件；
- 【v6 新增】源数据指纹校验（check_world_db_freshness），彻底消除知识库/语料修改后的静默陈旧索引；
- 【v6 新增】fts_search_lore 支持关键词居中切片与精准绝对行号定位，告别盲截前 420 字。
"""

import glob
import hashlib
import json
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from .paths import (
    ALIASES_FILE,
    CANON_TIMELINE_FILE,
    DUAL_POV_FILE,
    GAIDEN_CORPUS_DIR,
    GAIDEN_MANIFEST_FILE,
    KNOWLEDGE_DIR,
    PROTAGONIST_PRESETS_FILE,
    STYLE_RULES_FILE,
    WEB_CORPUS_DIR,
    WEB_MANIFEST_FILE,
    WORLD_DB_FILE,
    WORLD_EVENTS_FILE,
)
from .text_utils import extract_centered_snippet, strip_frontmatter

_CN_RUN_RE = re.compile(r"[\u4e00-\u9fff]+|[a-zA-Z0-9]+")
WORLD_DB_VERSION = "7.0"


def tokenize_zh_bigrams(text: str) -> str:
    """将中英文混合文本切分为空格分隔的 中文2-gram + 英文词元，供 FTS5 精准索引与检索"""
    if not text:
        return ""
    tokens: List[str] = []
    for seg in _CN_RUN_RE.findall(text.lower()):
        if seg[0].isascii():
            tokens.append(seg)
        else:
            n = len(seg)
            if n == 1:
                tokens.append(seg)
            else:
                for i in range(n - 1):
                    tokens.append(seg[i : i + 2])
    return " ".join(tokens)


def build_fts_match_expr(token_variant_groups: List[List[str]]) -> str:
    """将多词同义变体组转换为安全的 FTS5 MATCH 布尔表达式"""
    group_clauses = []
    for grp in token_variant_groups:
        or_parts = []
        for v in grp:
            toks = tokenize_zh_bigrams(v).split()
            if not toks:
                continue
            if len(toks) == 1:
                or_parts.append(f'"{toks[0]}"')
            else:
                or_parts.append('"' + " ".join(toks) + '"')
        if or_parts:
            group_clauses.append("(" + " OR ".join(dict.fromkeys(or_parts)) + ")")
    return " AND ".join(group_clauses)


def compute_sources_fingerprint() -> str:
    """基于知识库 01~08、核心配置 JSON 与语料 manifest 的体积与修改时间计算确定性指纹 (<1ms)"""
    h = hashlib.sha256()
    watched: List[str] = sorted(glob.glob(os.path.join(KNOWLEDGE_DIR, "0[1-8]_*.md")))
    watched.extend([
        WEB_MANIFEST_FILE,
        GAIDEN_MANIFEST_FILE,
        WORLD_EVENTS_FILE,
        CANON_TIMELINE_FILE,
        ALIASES_FILE,
        DUAL_POV_FILE,
        STYLE_RULES_FILE,
        PROTAGONIST_PRESETS_FILE,
    ])
    for fp in watched:
        if os.path.exists(fp):
            st = os.stat(fp)
            h.update(f"{os.path.basename(fp)}:{st.st_size}:{int(st.st_mtime)}|".encode("utf-8"))
        else:
            h.update(f"{os.path.basename(fp)}:MISSING|".encode("utf-8"))
    return h.hexdigest()[:24]


def check_world_db_freshness(db_path: str = WORLD_DB_FILE) -> Dict[str, Any]:
    """检测 data/world.db 是否存在且与当前知识库/语料源保持新鲜同步"""
    if not os.path.exists(db_path):
        return {
            "exists": False,
            "fresh": False,
            "version": "",
            "built_at": "",
            "reason": "data/world.db 不存在，请运行 `python scripts/turn_helper.py build-db`",
        }
    expected_fp = compute_sources_fingerprint()
    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        rows = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        stored_fp = rows.get("source_fingerprint", "")
        version = rows.get("version", "")
        built_at = rows.get("built_at", "")
        if not stored_fp:
            return {
                "exists": True,
                "fresh": False,
                "version": version,
                "built_at": built_at,
                "reason": "索引缺少源指纹（旧版库），建议运行 `turn_helper.py build-db` 升级",
            }
        fresh = stored_fp == expected_fp
        return {
            "exists": True,
            "fresh": fresh,
            "version": version,
            "built_at": built_at,
            "corpus_docs": int(rows.get("corpus_docs", "0") or 0),
            "lore_sections": int(rows.get("lore_sections", "0") or 0),
            "reason": "索引与源数据一致" if fresh else "检测到知识库或语料清单已更新，world.db 需要重建",
        }
    except Exception as e:
        return {
            "exists": True,
            "fresh": False,
            "version": "",
            "built_at": "",
            "reason": f"读取索引元数据失败: {e}",
        }
    finally:
        if conn is not None:
            conn.close()


def build_world_db(db_path: str = WORLD_DB_FILE) -> Dict[str, Any]:
    """幂等重建 data/world.db（全 445 篇原著 + 8 大知识库切片 + 世界时钟 + 源数据指纹）"""
    t0 = time.time()
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    tmp_db = f"{db_path}.{os.getpid()}.tmp"
    if os.path.exists(tmp_db):
        os.remove(tmp_db)

    conn = sqlite3.connect(tmp_db)
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            PRAGMA journal_mode = OFF;
            PRAGMA synchronous = OFF;

            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);

            CREATE TABLE corpus_docs (
                doc_id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                chapter_id INTEGER NOT NULL,
                series_id TEXT DEFAULT '',
                volume TEXT,
                volume_num INTEGER DEFAULT 0,
                title TEXT,
                rel_path TEXT,
                word_count INTEGER DEFAULT 0,
                year_start INTEGER,
                year_end INTEGER,
                pov TEXT DEFAULT '',
                arc TEXT DEFAULT ''
            );

            CREATE VIRTUAL TABLE corpus_fts USING fts5(
                title_tok,
                body_tok,
                content='',
                tokenize='unicode61'
            );

            CREATE TABLE lore_sections (
                sec_id INTEGER PRIMARY KEY AUTOINCREMENT,
                module TEXT,
                filename TEXT,
                h2 TEXT,
                h3 TEXT,
                start_line INTEGER,
                end_line INTEGER,
                content TEXT
            );

            CREATE VIRTUAL TABLE lore_fts USING fts5(
                heading_tok,
                body_tok,
                content='',
                tokenize='unicode61'
            );

            CREATE TABLE world_events (
                id TEXT PRIMARY KEY,
                year INTEGER,
                season TEXT,
                region TEXT,
                title TEXT,
                impact TEXT,
                visibility TEXT,
                hitogami_related INTEGER,
                can_butterfly INTEGER
            );
            """
        )

        timeline_by_id: Dict[int, Dict[str, Any]] = {}
        if os.path.exists(CANON_TIMELINE_FILE):
            with open(CANON_TIMELINE_FILE, "r", encoding="utf-8") as f:
                tl = json.load(f)
            timeline_by_id = {int(x["id"]): x for x in tl.get("chapters", [])}

        doc_count = 0
        if os.path.exists(WEB_MANIFEST_FILE):
            with open(WEB_MANIFEST_FILE, "r", encoding="utf-8") as f:
                web_list = json.load(f)
            for item in web_list:
                cid = int(item["id"])
                fpath = os.path.join(WEB_CORPUS_DIR, item["relative_path"])
                if not os.path.exists(fpath):
                    continue
                with open(fpath, "r", encoding="utf-8") as f:
                    body = strip_frontmatter(f.read())
                tm = timeline_by_id.get(cid, {})
                cur.execute(
                    """INSERT INTO corpus_docs
                    (scope, chapter_id, series_id, volume, volume_num, title, rel_path, word_count, year_start, year_end, pov, arc)
                    VALUES (?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        "web",
                        cid,
                        item.get("volume", ""),
                        int(item.get("volume_num", 0)),
                        item.get("title", ""),
                        item["relative_path"],
                        int(item.get("word_count", 0)),
                        tm.get("year_start"),
                        tm.get("year_end"),
                        tm.get("pov", "鲁迪乌斯"),
                        tm.get("arc", ""),
                    ),
                )
                doc_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO corpus_fts (rowid, title_tok, body_tok) VALUES (?, ?, ?)",
                    (doc_id, tokenize_zh_bigrams(item.get("title", "")), tokenize_zh_bigrams(body)),
                )
                doc_count += 1

        if os.path.exists(GAIDEN_MANIFEST_FILE):
            with open(GAIDEN_MANIFEST_FILE, "r", encoding="utf-8") as f:
                g_list = json.load(f)
            for item in g_list:
                rel_p = item.get("rel_path", "")
                fpath = os.path.join(GAIDEN_CORPUS_DIR, rel_p)
                if not os.path.exists(fpath):
                    continue
                with open(fpath, "r", encoding="utf-8") as f:
                    body = strip_frontmatter(f.read())
                cur.execute(
                    """INSERT INTO corpus_docs
                    (scope, chapter_id, series_id, volume, volume_num, title, rel_path, word_count, year_start, year_end, pov, arc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, '', ?)""",
                    (
                        "gaiden",
                        int(item.get("chapter_id", 0)),
                        item.get("series_id", ""),
                        item.get("series", ""),
                        int(item.get("chapter_id", 0)),
                        item.get("title", ""),
                        rel_p,
                        int(item.get("word_count", 0)),
                        item.get("canonical_status", "外传"),
                    ),
                )
                doc_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO corpus_fts (rowid, title_tok, body_tok) VALUES (?, ?, ?)",
                    (doc_id, tokenize_zh_bigrams(item.get("title", "")), tokenize_zh_bigrams(body)),
                )
                doc_count += 1

        lore_count = 0
        for fpath in sorted(glob.glob(os.path.join(KNOWLEDGE_DIR, "0[1-8]_*.md"))):
            bn = os.path.basename(fpath)
            mod = bn[:2]
            with open(fpath, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
            cur_h2 = ""
            cur_h3 = ""
            sec_start = 1
            buf: List[str] = []

            def _flush(end_lno: int) -> None:
                nonlocal lore_count
                text_block = "\n".join(buf).strip()
                body_only = "\n".join(x for x in buf if not x.strip().startswith("#")).strip()
                if len(body_only) < 20:
                    return
                cur.execute(
                    "INSERT INTO lore_sections (module, filename, h2, h3, start_line, end_line, content) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (mod, bn, cur_h2, cur_h3, sec_start, end_lno, text_block),
                )
                sid = cur.lastrowid
                cur.execute(
                    "INSERT INTO lore_fts (rowid, heading_tok, body_tok) VALUES (?, ?, ?)",
                    (sid, tokenize_zh_bigrams(f"{cur_h2} {cur_h3}"), tokenize_zh_bigrams(text_block)),
                )
                lore_count += 1

            for idx, ln in enumerate(lines, start=1):
                if ln.startswith("## "):
                    _flush(idx - 1)
                    cur_h2 = ln.lstrip("#").strip()
                    cur_h3 = ""
                    sec_start = idx
                    buf = [ln]
                elif ln.startswith("### "):
                    _flush(idx - 1)
                    cur_h3 = ln.lstrip("#").strip()
                    sec_start = idx
                    buf = [ln]
                else:
                    buf.append(ln)
            _flush(len(lines))

        ev_count = 0
        if os.path.exists(WORLD_EVENTS_FILE):
            with open(WORLD_EVENTS_FILE, "r", encoding="utf-8") as f:
                evs = json.load(f).get("events", [])
            for ev in evs:
                cur.execute(
                    "INSERT OR REPLACE INTO world_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        ev["id"],
                        int(ev["year"]),
                        ev.get("season", ""),
                        ev.get("region", ""),
                        ev.get("title", ""),
                        ev.get("impact", ""),
                        ev.get("visibility", ""),
                        1 if ev.get("hitogami_related") else 0,
                        1 if ev.get("can_butterfly") else 0,
                    ),
                )
                ev_count += 1

        fp = compute_sources_fingerprint()
        cur.execute("INSERT OR REPLACE INTO meta VALUES ('version', ?)", (WORLD_DB_VERSION,))
        cur.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', ?)", (time.strftime("%Y-%m-%d %H:%M:%S"),))
        cur.execute("INSERT OR REPLACE INTO meta VALUES ('source_fingerprint', ?)", (fp,))
        cur.execute("INSERT OR REPLACE INTO meta VALUES ('corpus_docs', ?)", (str(doc_count),))
        cur.execute("INSERT OR REPLACE INTO meta VALUES ('lore_sections', ?)", (str(lore_count),))
        conn.commit()
    finally:
        conn.close()

    os.replace(tmp_db, db_path)
    elapsed_ms = round((time.time() - t0) * 1000)
    size_mb = round(os.path.getsize(db_path) / (1024 * 1024), 2)
    return {
        "db_path": db_path,
        "version": WORLD_DB_VERSION,
        "source_fingerprint": fp,
        "corpus_docs": doc_count,
        "lore_sections": lore_count,
        "world_events": ev_count,
        "size_mb": size_mb,
        "elapsed_ms": elapsed_ms,
    }


def fts_filter_corpus_keys(
    token_variant_groups: List[List[str]],
    scope: str = "web",
    db_path: str = WORLD_DB_FILE,
) -> Optional[Set[Tuple[str, str]]]:
    """利用 FTS5 极速过滤包含所有逻辑 token（含同义词变体）的语料候选键 {(scope, rel_path)}"""
    if not os.path.exists(db_path):
        return None
    expr = build_fts_match_expr(token_variant_groups)
    if not expr:
        return None
    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cur = conn.cursor()
        if scope == "all":
            sql = """
                SELECT d.scope, d.rel_path
                FROM corpus_fts f
                JOIN corpus_docs d ON d.doc_id = f.rowid
                WHERE corpus_fts MATCH ?
            """
            rows = cur.execute(sql, (expr,)).fetchall()
        else:
            sql = """
                SELECT d.scope, d.rel_path
                FROM corpus_fts f
                JOIN corpus_docs d ON d.doc_id = f.rowid
                WHERE corpus_fts MATCH ? AND d.scope = ?
            """
            rows = cur.execute(sql, (expr, scope)).fetchall()
        return {(r[0], r[1]) for r in rows}
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()


def fts_search_lore(
    token_variant_groups: List[List[str]],
    module_filter: Optional[str] = None,
    limit: int = 8,
    db_path: str = WORLD_DB_FILE,
) -> Optional[List[Dict[str, Any]]]:
    """利用 FTS5 BM25 召回知识库切片，并自动居中截取真实命中行与上下文"""
    if not os.path.exists(db_path):
        return None
    expr = build_fts_match_expr(token_variant_groups)
    if not expr:
        return None
    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cur = conn.cursor()
        params: List[Any] = [expr]
        where_mod = ""
        if module_filter:
            where_mod = "AND s.module = ?"
            params.append(str(module_filter).zfill(2))
        params.append(limit)
        sql = f"""
            SELECT s.filename, s.h2, s.h3, s.start_line, s.content, bm25(lore_fts, 3.0, 1.0) AS rank
            FROM lore_fts f
            JOIN lore_sections s ON s.sec_id = f.rowid
            WHERE lore_fts MATCH ? {where_mod}
            ORDER BY rank
            LIMIT ?
        """
        rows = cur.execute(sql, params).fetchall()
        out = []
        for fn, h2, h3, sl, content, rank in rows:
            abs_line, matched_line, snippet = extract_centered_snippet(
                content,
                token_variant_groups,
                base_line=int(sl),
                max_chars=420,
                context_lines=2,
            )
            out.append({
                "file": fn,
                "h2": h2,
                "h3": h3,
                "line_number": abs_line,
                "section_start_line": int(sl),
                "matched_line": matched_line,
                "snippet": snippet,
                "bm25": round(float(rank), 3),
            })
        return out
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    print(json.dumps(build_world_db(), ensure_ascii=False, indent=2))
