# -*- coding: utf-8 -*-
"""
无职转生智能极速检索 CLI 工具 (query_lore.py v4.0)
================================================================================
薄型 CLI 包装器：核心领域检索与 FTS5 召回均位于 `scripts/core/lore_search.py`。
"""

import argparse
import json
import os
import re
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core import corpus_search as cs
from core import lore_search as ls
from core import paths as core_paths
from core import text_utils as tu

core_paths.ensure_utf8_stdout()

ROOT_DIR = core_paths.ROOT_DIR
KNOWLEDGE_DIR = core_paths.KNOWLEDGE_DIR
DATA_DIR = core_paths.DATA_DIR
ALIASES_FILE = core_paths.ALIASES_FILE
QA_FILE = core_paths.QA_FILE

_USE_COLOR = sys.stdout.isatty() and ("NO_COLOR" not in os.environ)


def _set_color_enabled(enabled: bool) -> None:
    global COLOR_RESET, COLOR_BOLD, COLOR_CYAN, COLOR_GREEN, COLOR_YELLOW, COLOR_RED, COLOR_MAGENTA
    if enabled:
        COLOR_RESET = "\033[0m"
        COLOR_BOLD = "\033[1m"
        COLOR_CYAN = "\033[36m"
        COLOR_GREEN = "\033[32m"
        COLOR_YELLOW = "\033[33m"
        COLOR_RED = "\033[31m"
        COLOR_MAGENTA = "\033[35m"
    else:
        COLOR_RESET = COLOR_BOLD = COLOR_CYAN = COLOR_GREEN = COLOR_YELLOW = COLOR_RED = COLOR_MAGENTA = ""


_set_color_enabled(_USE_COLOR)

# 向下兼容导出核心函数与词典常量
_ALIASES_DATA = tu.load_aliases_config()
GAIDEN_ALIASES = _ALIASES_DATA.get("gaiden_aliases", {})
CHARACTER_ALIASES = _ALIASES_DATA.get("character_aliases", {})
LORE_SYNONYM_GROUPS = _ALIASES_DATA.get("synonym_groups", [])
REDUNDANCY_STORY_ALIASES = _ALIASES_DATA.get("redundancy_story_aliases", {})

expand_lore_token = ls.expand_lore_token
get_knowledge_files = ls.get_knowledge_files
list_characters = ls.list_characters
query_character = ls.query_character
query_timeline = ls.query_timeline
query_dream = ls.query_dream
query_redundancy = ls.query_redundancy
query_qa = ls.query_qa
query_canon = ls.query_canon
query_keyword = ls.query_keyword


def print_character_list_cli(data):
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 《无职转生》64 位全员声音指纹人设总览表{COLOR_RESET}")
    print(f"收录角色总数: {data['count']}")
    print("-" * 60)
    for c in data["characters"]:
        print(f"  {COLOR_GREEN}[{c['id']:02d}]{COLOR_RESET} {c['title']}")
    print(f"\n{COLOR_YELLOW}提示：运行 `python scripts/query_lore.py -c <角色名/别名>` 可调取其声音指纹与反OOC禁令。{COLOR_RESET}")


def print_character_cli(data):
    query = data.get("query", "")
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 角色人设与声音指纹查询结果: [{query}]{COLOR_RESET}")
    print(f"匹配条数: {data['matched_count']}")
    print("-" * 60)
    if not data["results"]:
        print(f"{COLOR_YELLOW}未找到与 '{query}' 相关的角色档案。请尝试输入原著标准译名或常用别名（如：艾莉丝、奥尔斯帝德、洛琪希、保罗、泥沼、狂犬等）。{COLOR_RESET}")
        return
    for item in data["results"]:
        print(f"\n{COLOR_BOLD}{COLOR_GREEN}▶ {item['character']}{COLOR_RESET}")
        for s_title, s_content in item["sections"].items():
            color = COLOR_YELLOW if ("禁令" in s_title or "防OOC" in s_title or "OOC" in s_title) else COLOR_CYAN
            print(f"  {color}● {s_title}{COLOR_RESET}: {s_content}")


def print_timeline_cli(data):
    year = data.get("year", "")
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 甲龙历编年史大事记检索: [{year}]{COLOR_RESET}")
    print(f"匹配事件数: {data['matched_count']}")
    print("-" * 60)
    if not data["events"]:
        print(f"{COLOR_YELLOW}未检索到与 '{year}' 相关的正史记录。请尝试常用时间点：407(出生), 417(转移), 425(迷宫), 429(决战), 481(寿终), 500(拉普拉斯复活)。{COLOR_RESET}")
        return
    for ev in data["events"]:
        print(f"\n{COLOR_BOLD}{COLOR_GREEN}▶ 出处: {ev['file']} ➔ {ev['section']} (Line {ev['line_number']}){COLOR_RESET}")
        print(f"{ev['snippet']}")


def print_dream_cli(data):
    query = data.get("query", "")
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 人神（Hitogami）白色房间托梦机密查询: [{query}]{COLOR_RESET}")
    print(f"匹配托梦数: {data['matched_count']}")
    print("-" * 60)
    if not data["results"]:
        print(f"{COLOR_YELLOW}未找到匹配的托梦记录。可输入托梦序号（1~10）或关键词。{COLOR_RESET}")
        return
    for item in data["results"]:
        print(f"\n{COLOR_BOLD}{COLOR_YELLOW}▶ {item['dream_title']}{COLOR_RESET}")
        print(f"{item['body']}")


def print_redundancy_cli(data):
    query = data.get("query", "")
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 《蛇足篇》（Redundancy）经典故事与外传检索: [{query}]{COLOR_RESET}")
    print(f"匹配篇章数: {data['matched_count']}")
    print("-" * 60)
    if not data["results"]:
        print(f"{COLOR_YELLOW}未找到匹配的蛇足篇故事。可输入故事编号（1~8）或关键词。{COLOR_RESET}")
        return
    for item in data["results"]:
        print(f"\n{COLOR_BOLD}{COLOR_GREEN}▶ {item['id']}. {item['title']} {item['subtitle']}{COLOR_RESET}")
        print(f"{item['body']}")


def print_qa_cli(data):
    query = data.get("query", "")
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 典型高频问答判定库 (Q&A): [{query}]{COLOR_RESET}")
    print(f"匹配条目: {data['matched_count']}")
    print("-" * 60)
    if not data["results"]:
        print(f"{COLOR_YELLOW}未匹配到问答条目。可直接使用关键词全文搜索。{COLOR_RESET}")
        return
    for item in data["results"]:
        print(f"\n{COLOR_BOLD}{COLOR_GREEN}Q: {item['question']}{COLOR_RESET}")
        print(f"  {COLOR_YELLOW}核心判定{COLOR_RESET}: {item['answer_principle']}")
        print(f"  {COLOR_CYAN}直达锚点{COLOR_RESET}: {item['link_text']} ➔ {item['link_url']}")


def print_canon_cli(data):
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 【原史同调 / 顺应正史见证者模式】核心规范与每轮选项生成指南{COLOR_RESET}")
    print("-" * 60)
    print(f"{COLOR_BOLD}{COLOR_GREEN}▶ 核心定位{COLOR_RESET}: {data['mode']}")
    print(f"  {COLOR_YELLOW}第一原则{COLOR_RESET}: {data['core_principle']}")
    print(f"\n{COLOR_BOLD}{COLOR_GREEN}▶ 每轮末尾选项生成规范{COLOR_RESET}:")
    print(f"  {data['option_rule']}")
    print(f"  {COLOR_CYAN}示例格式{COLOR_RESET}: {data['example_option']}")
    print(f"\n{COLOR_BOLD}{COLOR_GREEN}▶ 快捷指令与别名{COLOR_RESET}:")
    print(f"  主指令: {COLOR_YELLOW}{data['command']}{COLOR_RESET} ｜ 兼容别名: {', '.join(data['aliases'])}")
    print(f"\n{COLOR_BOLD}{COLOR_GREEN}▶ 核心唤醒咒语{COLOR_RESET}:")
    print(f"  {data['awakening_incantation']}")


def print_keyword_cli(data):
    kw = data.get("keyword", "")
    print(f"\n{COLOR_BOLD}{COLOR_CYAN}❖ 全文知识库检索结果: [{kw}]{COLOR_RESET}")
    print(f"匹配切片: {data['matched_count']}")
    print("-" * 60)
    if not data["results"]:
        print(f"{COLOR_YELLOW}未找到包含 '{kw}' 的段落。{COLOR_RESET}")
        return

    raw_tokens = [t.strip() for t in re.split(r"[\s,，、]+", kw.strip()) if t.strip()]
    all_variants = []
    for t in raw_tokens:
        all_variants.extend(expand_lore_token(t))
    all_variants = sorted(set(all_variants), key=len, reverse=True)

    for hit in data["results"]:
        sec_info = f"{hit['h2']} > {hit['h3']}" if hit["h3"] else hit["h2"]
        print(f"\n{COLOR_BOLD}{COLOR_GREEN}▶ [{hit['file']}] {sec_info} (Line {hit['line_number']}){COLOR_RESET}")
        highlighted = hit["snippet"]
        if all_variants and COLOR_YELLOW:
            highlighted = tu.highlight_single_pass(highlighted, all_variants, left=f"{COLOR_YELLOW}{COLOR_BOLD}", right=COLOR_RESET)
        print(f"  {highlighted}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="《无职转生：人生模拟器》智能极速检索 CLI 工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("keyword", nargs="?", default=None, help="全文搜索的关键词")
    parser.add_argument("-k", "--keyword", dest="keyword_opt", help="全文搜索的关键词（等价位置参数）")
    parser.add_argument("--canon", "--canon-mode", action="store_true", dest="canon", help="原史同调核心规范")
    parser.add_argument("-c", "--character", dest="character", help="角色声音指纹与反 OOC 禁令")
    parser.add_argument("-d", "--dream", dest="dream", help="人神十次托梦机密档案")
    parser.add_argument("-r", "--redundancy", "-g", "--gaiden", dest="redundancy", help="《蛇足篇》与外传史料")
    parser.add_argument("-y", "--year", "--timeline", dest="year", help="甲龙历编年史大事件（支持跨年区间）")
    parser.add_argument("-q", "--qa", "--ask", dest="qa", help="典型高频问答判定库")
    parser.add_argument("-w", "--web", "--web-novel", dest="web_novel", action="store_true", help="联动检索 Web 版小说原文")
    parser.add_argument("--list", "--list-characters", action="store_true", dest="list_chars", help="列出全部 64 位角色清单")
    parser.add_argument("-m", "--module", dest="module", help="限制检索的模块编号")
    parser.add_argument("-n", "--limit", dest="limit", type=int, default=5, help="返回结果数量上限")
    parser.add_argument("--color", action="store_true", help="强制开启 ANSI 彩色输出")
    parser.add_argument("--no-color", action="store_true", help="强制关闭 ANSI 彩色输出")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")

    args = parser.parse_args()
    if args.color:
        _set_color_enabled(True)
    elif args.no_color:
        _set_color_enabled(False)

    if args.canon:
        data = query_canon()
        print(json.dumps(data, ensure_ascii=False, indent=2)) if args.json else print_canon_cli(data)
        return

    if args.list_chars:
        data = list_characters()
        print(json.dumps(data, ensure_ascii=False, indent=2)) if args.json else print_character_list_cli(data)
        return

    if args.character:
        data = query_character(args.character)
        novel_res, novel_fb = (cs.search_novel(keyword=args.character, limit=args.limit) if args.web_novel else (None, None))
        if args.json:
            payload = {"character": data, "web_novel": novel_res, "fallback_info": novel_fb} if args.web_novel else data
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print_character_cli(data)
            if args.web_novel and novel_res is not None:
                from query_novel import print_text_results
                print("\n" + "=" * 70)
                print("❖ 原著一手小说语料库 (Corpus) 对白与出场直调")
                print("=" * 70)
                print_text_results(novel_res, args.character, fallback_info=novel_fb)
        return

    if args.dream:
        data = query_dream(args.dream)
        print(json.dumps(data, ensure_ascii=False, indent=2)) if args.json else print_dream_cli(data)
        return

    if args.redundancy:
        data = query_redundancy(args.redundancy)
        print(json.dumps(data, ensure_ascii=False, indent=2)) if args.json else print_redundancy_cli(data)
        return

    if args.year:
        data = query_timeline(args.year)
        print(json.dumps(data, ensure_ascii=False, indent=2)) if args.json else print_timeline_cli(data)
        return

    if args.qa:
        data = query_qa(args.qa)
        print(json.dumps(data, ensure_ascii=False, indent=2)) if args.json else print_qa_cli(data)
        return

    kw = args.keyword or args.keyword_opt
    if kw:
        data = query_keyword(kw, module_filter=args.module, max_results=args.limit)
        novel_res, novel_fb = (cs.search_novel(keyword=kw, limit=args.limit) if args.web_novel else (None, None))
        if args.json:
            payload = {"lore": data, "web_novel": novel_res, "fallback_info": novel_fb} if args.web_novel else data
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print_keyword_cli(data)
            if args.web_novel and novel_res is not None:
                from query_novel import print_text_results
                print("\n" + "=" * 70)
                print("❖ 原著一手小说语料库 (Corpus) 同步匹配结果")
                print("=" * 70)
                print_text_results(novel_res, kw, fallback_info=novel_fb)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
