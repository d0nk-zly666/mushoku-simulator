#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《无职转生：人生模拟器》全景小说原文与外传语料检索 CLI (query_novel.py v4.0)
================================================================================
薄型 CLI 包装器：核心检索、双视角伴随章解析与 FTS5 召回均位于 `scripts/core/corpus_search.py`。
"""

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core import corpus_search as cs
from core import paths as core_paths
from core import text_utils as tu

core_paths.ensure_utf8_stdout()

# 向下兼容导出核心常量与函数
BASE_DIR = core_paths.ROOT_DIR
DATA_DIR = core_paths.DATA_DIR
ALIASES_PATH = core_paths.ALIASES_FILE
DUAL_POV_PATH = core_paths.DUAL_POV_FILE
WEB_CORPUS_DIR = core_paths.WEB_CORPUS_DIR
GAIDEN_CORPUS_DIR = core_paths.GAIDEN_CORPUS_DIR
WEB_MANIFEST_PATH = core_paths.WEB_MANIFEST_FILE
GAIDEN_MANIFEST_PATH = core_paths.GAIDEN_MANIFEST_FILE

EQUIVALENT_GROUPS = tu.load_aliases_config().get("synonym_groups", [])
SYNONYM_MAP = tu.get_synonym_map()
DUAL_POV_WEB_MAP = cs.get_dual_pov_map()
MULTI_STOPWORDS = cs.MULTI_STOPWORDS
PURE_PARTICLES = cs.PURE_PARTICLES
PARTICLE_SPLIT_REGEX = cs.PARTICLE_SPLIT_REGEX
KNOWN_ENTITIES = tu.load_aliases_config().get("known_entities", [])

resolve_companions = cs.resolve_companions
expand_token_variants = cs.expand_token_variants
load_manifest = cs.load_manifest
read_chapter_content = cs.read_chapter_content
strip_stopwords = cs.strip_stopwords
parse_query = cs.parse_query
smart_decompose = cs.smart_decompose
highlight_tokens = cs.highlight_tokens
scan_chapter_for_tokens = cs.scan_chapter_for_tokens
search_novel = cs.search_novel


def print_text_results(
    results: List[Dict[str, Any]],
    keyword: str,
    fallback_info: Optional[Dict[str, Any]] = None,
) -> None:
    print("\n" + "=" * 80)
    print(f"❖ 《无职转生》小说语料极速检索报告 | 关键词: 「{keyword}」 | 命中章节数: {len(results)}")
    print("=" * 80)

    tokens, _ = parse_query(keyword)
    expanded_notes = []
    for t in tokens:
        vars_t = expand_token_variants(t)
        if len(vars_t) > 1:
            expanded_notes.append(f"「{t}」⇄ {vars_t}")
    if expanded_notes:
        print(f"🔗 [角色化名/译名同义词自动扩展]: {' ； '.join(expanded_notes)}")

    if fallback_info:
        mode = fallback_info.get("mode")
        if mode == "stem_strip":
            print(f"💡 [智能词干校准]: 原关键词「{fallback_info['original']}」无直接字面命中，已自动剥离首尾虚词，按「{fallback_info['target']}」执行检索：")
        elif mode == "subterm_cooccurrence":
            terms_str = " + ".join(f"【{t}】" for t in fallback_info["terms"])
            print(f"💡 [智能分词降级检索]: 原长短语「{fallback_info['original']}」无直接字面命中，已自动识别为核心词组 {terms_str} 展开共现检索：")
        elif mode == "auto_gaiden_expansion":
            print(f"💡 [外传库自动穿透]: 正传未直接命中「{fallback_info['original']}」，已自动穿透至外传语料库 (corpus/gaiden) 命中结果：")
        elif mode == "filter_restricted":
            ex_str = "、".join(fallback_info["examples"])
            print(f"💡 [范围过滤提示]: 当前指定的范围过滤 [{fallback_info['filters']}] 下未包含关键词「{keyword}」。")
            print(f"   但在全局范围内，该词在其他章节（如：{ex_str} 等）中存在！建议去除 {fallback_info['filters']} 参数进行全局检索。")
        print("-" * 80)

    if not results:
        print("未找到任何相关段落。请尝试缩短检索词、更换同义词或调整筛选范围。")
        print("=" * 80 + "\n")
        return

    web_manifest_by_id = {item["id"]: item for item in load_manifest("web")}
    gaiden_manifest_by_key = {
        f"{item.get('series_id', '')}/{item.get('chapter_id', item.get('id', 0))}": item
        for item in load_manifest("gaiden")
    }
    dual_map = cs.get_dual_pov_map()
    companion_alerts = []

    for idx, r in enumerate(results, 1):
        scope_tag = "[外传]" if r.get("scope") == "gaiden" else "[正传]"
        score_tag = f"匹配度: {r.get('score', 0)}" if r.get("score") else ""
        ch_id = r.get("chapter_id", 0)
        print(f"\n({idx}) {scope_tag} [ID:{ch_id:03d}] 【{r['volume']}】 {r['title']}  ({score_tag})")
        print(f"    - 对应正史/定位: {r.get('canonical_status', '')} | 章节字数: {r['word_count']:,} 字")
        print(f"    - 绝对路径 (供 read_file 直接读取): {r.get('absolute_path', r.get('relative_path', ''))}")
        print(f"    - 命中片段数: {r['matched_count']} 处 | 全文总行数: {r.get('total_lines', 0)} 行")

        if r.get("scope") == "web" and ch_id in dual_map:
            comps = resolve_companions(ch_id, web_manifest_by_id, gaiden_manifest_by_key)
            if comps:
                print("    - ⚠️ 【双视角/特典关联章节】（建议合流研读）：")
                for comp_desc, comp_abs in comps:
                    print(f"        ★ {comp_desc}")
                    print(f"          路径: {comp_abs}")
                    companion_alerts.append((comp_desc, comp_abs))

        print("    " + "-" * 74)

        if not keyword and "content_preview" in r:
            print("    [章节内容摘要]:")
            for pline in r["content_preview"].splitlines()[:15]:
                if pline.strip():
                    print(f"      {pline.strip()}")
            print(f"      ...... (完整正文请调用 read_file 直接研读: {r.get('absolute_path', '')})")
            continue

        for m_idx, m in enumerate(r["matches"], 1):
            line_info = (
                f"第 {m['line_num']} 行"
                if m["line_num"] == m.get("end_line_num", m["line_num"])
                else f"第 {m['line_num']}~{m.get('end_line_num')} 行"
            )
            prefix = "『台词/心声』" if m["type"] == "dialogue" else line_info
            print(f"    ▶ [片段 {m_idx} | {prefix}] 核心行: {m['text']}")
            if m.get("context"):
                print("      [段落共现切片]:")
                for cline in m["context"].splitlines():
                    print(f"      {cline}")

    print("\n" + "=" * 80)
    print("💡 [下一步：使用 read_file 研读命中章节]")
    for idx, r in enumerate(results[:2], 1):
        abs_p = r.get("absolute_path", "")
        tot_l = r.get("total_lines", 500)
        print(f"   ▶ 命中章 ({idx}): {r['title']} (共 {tot_l} 行) -> Path=\"{abs_p}\", StartLine=1, EndLine={min(tot_l, 800)}")
    if companion_alerts:
        print("   ⚠️ 双视角/特典伴随章（合流必读）：")
        seen_paths = set()
        for desc, cpath in companion_alerts:
            if cpath not in seen_paths:
                seen_paths.add(cpath)
                print(f"   ★ {desc}\n     -> Path=\"{cpath}\", StartLine=1, EndLine=800")
    print("=" * 80 + "\n")


def list_volumes() -> None:
    manifest = load_manifest("web")
    print("\n" + "=" * 80)
    print("❖ 《无职转生》Web 版正传全 24 卷与文库版映射清单")
    print("=" * 80)
    vol_dict: Dict[str, Dict[str, Any]] = {}
    for item in manifest:
        v = item["volume"]
        if v not in vol_dict:
            vol_dict[v] = {"num": item["volume_num"], "ln": item["light_novel_vol"], "count": 0, "words": 0}
        vol_dict[v]["count"] += 1
        vol_dict[v]["words"] += item["word_count"]

    for vname, info in sorted(vol_dict.items(), key=lambda x: x[1]["num"]):
        print(f"第 {info['num']:02d} 卷 | {vname:<32} | {info['count']:2d} 话 | {info['words']:,} 字 | 对应: {info['ln']}")
    print("=" * 80 + "\n")


def list_gaiden() -> None:
    manifest = load_manifest("gaiden")
    print("\n" + "=" * 80)
    print("❖ 《无职转生》外传与特典语料库 8 大分支清单")
    print("=" * 80)
    series_dict: Dict[str, Dict[str, Any]] = {}
    for item in manifest:
        s = item["series"]
        if s not in series_dict:
            series_dict[s] = {"id": item.get("series_id", ""), "canonical": item.get("canonical_status", ""), "count": 0, "words": 0}
        series_dict[s]["count"] += 1
        series_dict[s]["words"] += item["word_count"]

    for sname, info in series_dict.items():
        print(f"【{sname}】 | {info['count']:2d} 篇 | {info['words']:,} 字 | 定位: {info['canonical']}")
    print("=" * 80 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="《无职转生：人生模拟器》全景小说原文与外传极速检索 CLI 工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("keyword", nargs="?", default="", help="全文检索关键词")
    parser.add_argument("-k", "--keyword-opt", dest="keyword_opt", help="检索关键词（与位置参数等价）")
    parser.add_argument("--gaiden", action="store_true", help="检索外传与特典语料库")
    parser.add_argument("--all", action="store_true", help="双库正传+外传联搜")
    parser.add_argument("-v", "--volume", help="筛选正传卷次编号或卷名")
    parser.add_argument("-s", "--series", help="筛选外传系列名或系列代号")
    parser.add_argument("-c", "--chapter", help="筛选章节序号或标题关键词")
    parser.add_argument("-S", "--start-line", type=int, default=1, help="起始扫描行（1-indexed）")
    parser.add_argument("-m", "--max-matches", type=int, default=5, help="每章最大展示片段数")
    parser.add_argument("--dialogue", action="store_true", help="仅在对白与内心独白中检索")
    parser.add_argument("-n", "--limit", type=int, default=5, help="返回匹配章节数量上限")
    parser.add_argument("-C", "--context", type=int, default=2, help="命中行上下文行数")
    parser.add_argument("-W", "--window", type=int, default=5, help="多关键词共现窗口")
    parser.add_argument("--exact", action="store_true", help="严格字面精确匹配")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--list-volumes", action="store_true", help="列出正传 24 卷总览")
    parser.add_argument("--list-gaiden", action="store_true", help="列出外传 8 大分支总览")

    args = parser.parse_args()
    if args.list_volumes:
        list_volumes()
        return
    if args.list_gaiden:
        list_gaiden()
        return

    kw = args.keyword_opt or args.keyword
    if not kw and not args.chapter and not args.volume and not args.series:
        parser.print_help()
        return

    series_val = args.series
    start_line_val = args.start_line
    if series_val and series_val.strip().isdigit() and int(series_val.strip()) > 24:
        start_line_val = int(series_val.strip())
        series_val = None

    scope = "all" if args.all else ("gaiden" if (args.gaiden or series_val) else "web")
    results, fallback_info = search_novel(
        keyword=kw,
        scope=scope,
        volume=args.volume,
        series=series_val,
        chapter=args.chapter,
        dialogue_only=args.dialogue,
        limit=args.limit,
        context_lines=args.context,
        window_size=args.window,
        exact_mode=args.exact,
        start_line=start_line_val,
        max_matches=args.max_matches,
    )

    if args.json:
        output_payload = results
        if fallback_info:
            for item in output_payload:
                item["is_fallback"] = True
                item["fallback_info"] = fallback_info
        print(json.dumps(output_payload, ensure_ascii=False, indent=2))
    else:
        print_text_results(results, kw, fallback_info)


if __name__ == "__main__":
    main()
