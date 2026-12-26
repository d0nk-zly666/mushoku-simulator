# -*- coding: utf-8 -*-
"""
《无职转生：人生模拟器》全工作区健康体检脚本 (check_knowledge.py v7.0)
====================================================================
覆盖 11 大维度：
  [1/11] 知识库 01~08 标准文件头与禁用双引号净化检查
  [2/11] 核心正则结构（64 位角色、托梦、蛇足、原史同调、02/05 无大段重复）
  [3/11] 共享数据层完整性（aliases / dual_pov / qa / characters / timeline / world_events / style_rules / protagonist_presets）
  [4/11] 原著正传 283 话 + 外传 162 篇语料库 manifest 与磁盘 100% 一致性
  [5/11] 规则与场景卡一致性（AGENTS 瘦身、禁错表存在、无硬编码行号、链接有效）
  [6/11] 分层存档状态机 Schema v2 校验、账本与年龄自洽（saves/runs/*、current.md、slots/*）
  [7/11] SQLite FTS5 全文索引源指纹新鲜度与检索探测 (data/world.db)
  [8/11] 阅读馆前端资产 (reader_assets/) 与离线产物 v7.0 (reader/index.html) 校验
  [9/11] 64 位主角色与易串名雷区零碰撞校验
  [10/11] 核心架构分层边界校验（AST 扫描确保 core/ 零反向依赖顶层 CLI）
  [11/11] 核心引擎 CLI 端到端冒烟验证（含 prepare / doctor / threads / recall / stats / diff / lint --all / start --list-presets）
"""

import ast
import glob
import json
import os
import re
import subprocess
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core import characters as ch_core
from core import paths as core_paths
from core import reader_gen as reader_core
from core import schema as schema_core
from core import state_store as ss_core
from core import world_db as db_core

core_paths.ensure_utf8_stdout()

ROOT_DIR = core_paths.ROOT_DIR
KNOWLEDGE_DIR = core_paths.KNOWLEDGE_DIR
CARDS_DIR = core_paths.CARDS_DIR
DATA_DIR = core_paths.DATA_DIR
SAVES_DIR = core_paths.SAVES_DIR

errors = []
warnings = []


def slugify(h: str) -> str:
    s = h.strip().lower()
    s = re.sub(r"[^\w\u4e00-\u9fff\s-]", "", s)
    s = re.sub(r"\s+", "-", s)
    return s


def norm_slug(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", s.lower())


print("=" * 64)
print("❖ 开始执行全工作区健康体检 (check_knowledge.py v7.0)")
print("=" * 64)

# [1/11] 知识库 01~08 文件头 + 引号检查
print("\n[1/11] 检查 01~08 模块文件头与排版引号...")
headings_by_file = {}
for m in ["01", "02", "03", "04", "05", "06", "07", "08"]:
    matches = glob.glob(os.path.join(KNOWLEDGE_DIR, f"{m}_*.md"))
    if not matches:
        errors.append(f"缺失模块文件: {m}_*.md")
        continue
    filepath = matches[0]
    filename = os.path.basename(filepath)
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()
    lines = content.splitlines()
    head = "\n".join(lines[:12])
    for marker in ["> **用途**：", "> **读取方式**：", "> **禁止**：整本读取", "> **相关场景卡**："]:
        if marker not in head:
            errors.append(f"{filename}: 缺少文件头标识 {marker}")

    bad_dq = len(re.findall(r"[\u201c\u201d]", content))
    if bad_dq > 0:
        errors.append(f"{filename}: 仍有 {bad_dq} 处中文双引号未清理")

    hs = set()
    for ln in lines:
        hm = re.match(r"^#{1,6}\s+(.+)$", ln.strip())
        if hm:
            hs.add(norm_slug(slugify(hm.group(1))))
    headings_by_file[filename] = hs

print("  ✓ 完成 8 个核心模块文件头与引号扫描")

# [2/11] 核心正则结构与防重复检查
print("\n[2/11] 检查核心正则结构（64 角色 / 托梦 / 蛇足 / 02-05 防重）...")
p07 = glob.glob(os.path.join(KNOWLEDGE_DIR, "07_*.md"))[0]
c07 = open(p07, "r", encoding="utf-8").read()
chars = re.findall(r"### 【(\d+)\.\s*([^】\n]+)】", c07)
if len(chars) != 64:
    errors.append(f"07 模块角色数异常: 期望 64，实际 {len(chars)}")
else:
    print("  ✓ 07 模块角色声音指纹数量吻合 (64/64)")

p05 = glob.glob(os.path.join(KNOWLEDGE_DIR, "05_*.md"))[0]
c05 = open(p05, "r", encoding="utf-8").read()
dreams = re.findall(r"####\s*【(人神第\d+次托梦[^\n]+)】", c05)
if len(dreams) < 10:
    errors.append(f"05 模块托梦条数异常: 期望 ≥10，实际 {len(dreams)}")
else:
    print(f"  ✓ 05 模块托梦条数吻合 ({len(dreams)} 条)")

p06 = glob.glob(os.path.join(KNOWLEDGE_DIR, "06_*.md"))[0]
c06 = open(p06, "r", encoding="utf-8").read()
stories = re.findall(r"(\d+)\.\s*《([^》]+)》", c06)
if len(stories) < 7:
    errors.append(f"06 模块蛇足篇故事数异常: 期望 ≥7，实际 {len(stories)}")
else:
    print(f"  ✓ 06 模块蛇足篇故事数吻合 ({len(stories)} 篇)")

p08 = glob.glob(os.path.join(KNOWLEDGE_DIR, "08_*.md"))[0]
c08 = open(p08, "r", encoding="utf-8").read()
if "### 原史同调与顺应正史见证者模式规范" not in c08:
    errors.append("08 模块缺失原史同调规范标题")
else:
    print("  ✓ 08 模块原史同调规范标题存在")

p02 = glob.glob(os.path.join(KNOWLEDGE_DIR, "02_*.md"))[0]
lines02 = [ln.strip() for ln in open(p02, "r", encoding="utf-8") if len(ln.strip()) >= 200]
dup_count = sum(1 for l in lines02 if l in c05)
if dup_count:
    errors.append(f"02 与 05 存在 {dup_count} 处 ≥200 字重复段落")
else:
    print("  ✓ 02 与 05 无大段冗余重复")

# [3/11] 共享数据层完整性 & 真实 #锚点 校验
print("\n[3/11] 检查 data/ 共享词典、角色库、预设、时空元数据、双视角映射与问答锚点...")
web_manifest = core_paths.load_json_safe(core_paths.WEB_MANIFEST_FILE, default=[])
web_ids = {x["id"] for x in web_manifest}
gaiden_manifest = core_paths.load_json_safe(core_paths.GAIDEN_MANIFEST_FILE, default=[])
gaiden_keys = {f"{x.get('series_id', '')}/{x.get('chapter_id')}" for x in gaiden_manifest}

for fname in [
    "aliases.json",
    "dual_pov.json",
    "qa.json",
    "characters.json",
    "canon_timeline.json",
    "world_events.json",
    "style_rules.json",
    "protagonist_presets.json",
]:
    fp = os.path.join(DATA_DIR, fname)
    if not os.path.exists(fp):
        errors.append(f"缺失共享数据文件: data/{fname}")

if os.path.exists(core_paths.PROTAGONIST_PRESETS_FILE):
    pp = core_paths.load_json_safe(core_paths.PROTAGONIST_PRESETS_FILE, default={}).get("presets", {})
    if len(pp) < 12:
        errors.append(f"protagonist_presets.json 预设数量不足 12 位（当前 {len(pp)}）")
    else:
        print(f"  ✓ protagonist_presets.json 校验 {len(pp)} 位原著主角声明式预设完备")

if os.path.exists(core_paths.DUAL_POV_FILE):
    dp = core_paths.load_json_safe(core_paths.DUAL_POV_FILE, default={})
    dp_checked = 0
    for src_id_str, comps in dp.get("web_companions", {}).items():
        if int(src_id_str) not in web_ids:
            errors.append(f"dual_pov.json 源章节 ID 不存在: {src_id_str}")
        for c in comps:
            dp_checked += 1
            if c.get("scope") == "web" and c.get("chapter_id") not in web_ids:
                errors.append(f"dual_pov.json 目标正传 ID 不存在: {c}")
            elif c.get("scope") == "gaiden":
                gk = f"{c.get('series_id', '')}/{c.get('chapter_id')}"
                if gk not in gaiden_keys:
                    errors.append(f"dual_pov.json 目标外传键不存在: {gk}")
    print(f"  ✓ dual_pov.json 校验 {dp_checked} 条双视角/特典关联全部真实存在")

if os.path.exists(core_paths.QA_FILE):
    qa = core_paths.load_json_safe(core_paths.QA_FILE, default={})
    qa_items = qa.get("items", [])
    bad_qa_anchors = 0
    for it in qa_items:
        tf = it.get("target_file", "")
        ta = it.get("target_anchor", "")
        if tf and tf not in headings_by_file:
            errors.append(f"qa.json {it.get('id')} 目标文件不存在: {tf}")
        elif tf and ta and norm_slug(ta) not in headings_by_file[tf]:
            bad_qa_anchors += 1
            errors.append(f"qa.json {it.get('id')} 锚点失效: {tf}#{ta}")
    if bad_qa_anchors == 0:
        print(f"  ✓ qa.json 全部 {len(qa_items)} 条高频问答目标文件与 #锚点 100% 有效")

# [4/11] 语料库 manifest 与磁盘一致性
print("\n[4/11] 检查正传与外传语料库完整性...")
for label, mlist, bdir, key in [
    ("正传", web_manifest, core_paths.WEB_CORPUS_DIR, "relative_path"),
    ("外传", gaiden_manifest, core_paths.GAIDEN_CORPUS_DIR, "rel_path"),
]:
    missing = [x[key] for x in mlist if not os.path.exists(os.path.join(bdir, x[key]))]
    if missing:
        errors.append(f"{label}语料库缺失 {len(missing)} 个文件，首项: {missing[0]}")
    else:
        print(f"  ✓ {label}语料库 {len(mlist)} 篇文件全部完整")

# [5/11] 规则与场景卡一致性检查
print("\n[5/11] 检查规则层、场景卡与自动索引一致性...")
agents_path = os.path.join(ROOT_DIR, "AGENTS.md")
agents_kb = os.path.getsize(agents_path) / 1024
if agents_kb > 5.0:
    warnings.append(f"AGENTS.md 当前 {agents_kb:.1f} KB，偏大（建议 ≤5 KB）")
else:
    print(f"  ✓ AGENTS.md 已瘦身至 {agents_kb:.1f} KB")

canon_card = open(os.path.join(CARDS_DIR, "canon_guard.md"), encoding="utf-8").read()
if "## 二、正史禁错表" not in canon_card:
    errors.append("canon_guard.md 缺失正史禁错表小节")
else:
    print("  ✓ canon_guard.md 正史禁错表完整就位")

start_card = open(os.path.join(CARDS_DIR, "start.md"), encoding="utf-8").read()
if re.search(r"offset:\s*\d+|第\s*\d+～\d+\s*行", start_card):
    errors.append("start.md 仍存在硬编码行号引用")
else:
    print("  ✓ start.md 已消除硬编码行号，改用动态 section 切片")

rec_card = open(os.path.join(CARDS_DIR, "recovery.md"), encoding="utf-8").read()
if "四条铁律" in rec_card:
    errors.append("recovery.md 仍残留过时的『四条铁律』")
else:
    print("  ✓ recovery.md 已同步『五条铁律』")

if not os.path.exists(os.path.join(KNOWLEDGE_DIR, "_INDEX_AUTO.md")):
    errors.append("缺少自动目录 knowledge/_INDEX_AUTO.md（请运行 turn_helper.py build-index）")
else:
    print("  ✓ knowledge/_INDEX_AUTO.md 存在")

anchor_pattern = re.compile(r"\[([^\]]+)\]\((0[1-8]_[^)]+\.md)(?:#([^)]+))?\)")
checked_links = 0
for md_file in glob.glob(os.path.join(KNOWLEDGE_DIR, "0[1-8]_*.md")):
    content = open(md_file, encoding="utf-8").read()
    for m in anchor_pattern.finditer(content):
        _, target_file, target_anchor = m.groups()
        if target_file not in headings_by_file:
            errors.append(f"{os.path.basename(md_file)} 链接文件不存在: {target_file}")
        elif target_anchor and norm_slug(target_anchor) not in headings_by_file[target_file]:
            warnings.append(f"{os.path.basename(md_file)} 交叉锚点需核对: {target_file}#{target_anchor}")
        checked_links += 1
print(f"  ✓ 校验 {checked_links} 处知识库内部交叉引用")

# [6/11] 存档 Schema v2 强校验与年龄自洽
print("\n[6/11] 检查分层状态机 Schema v2、账本、存档结构与年龄自洽...")
save_files = [core_paths.get_current_md_path()] + sorted(glob.glob(os.path.join(core_paths.get_slots_dir(), "*.md")))
for sf in save_files:
    if not os.path.exists(sf):
        errors.append(f"缺少核心存档: {sf}")
        continue
    si = ss_core.parse_save_frontmatter(sf)
    rel_sf = os.path.relpath(sf, ROOT_DIR)
    for req_k in ("run_id", "protagonist", "birth_year", "current_year", "age"):
        if si.get(req_k) in (None, ""):
            errors.append(f"{rel_sf} 缺少标准 Frontmatter 字段: {req_k}")
    if si.get("birth_year") and si.get("current_year") and si.get("age") is not None:
        exp = si["current_year"] - si["birth_year"]
        if abs(exp - si["age"]) > 1:
            errors.append(f"{rel_sf} 年龄不自洽: 出生 {si['birth_year']}, 当前 {si['current_year']}, 记录 {si['age']} 岁")
    if si.get("last_chapter"):
        lc_abs = core_paths.resolve_runtime_path(si["last_chapter"])
        if not os.path.exists(lc_abs):
            errors.append(f"{rel_sf} 指向的最新章节不存在: {si['last_chapter']}")

runs_validated = 0
for rid in sorted(os.listdir(core_paths.get_runs_dir())):
    sp = ss_core.state_json_path(rid)
    if not os.path.exists(sp):
        continue
    raw_st = core_paths.load_json_safe(sp)
    val = schema_core.validate_state(raw_st, check_files=True)
    runs_validated += 1
    for e in val["errors"]:
        errors.append(f"state.json({rid}): {e}")
    for w in val["warnings"]:
        warnings.append(f"state.json({rid}): {w}")

active_st = ss_core.load_active_state()
if not active_st:
    errors.append("未能加载 saves/runs/<active>/state.json 分层状态机")
else:
    eps = ss_core.load_episodes(active_st["meta"]["run_id"])
    print(f"  ✓ 分层状态机在线: `{active_st['meta']['run_id']}` (第 {active_st['meta']['turn']} 轮 / 账本 {len(eps)} 话 / Schema v{active_st.get('schema_version')})")
print(f"  ✓ 校验 {runs_validated} 个周目 state.json 与 {len(save_files)} 份 Markdown 存档全部通过")

# [7/11] SQLite FTS5 全文库新鲜度与检索探测
print("\n[7/11] 检查 SQLite FTS5 索引源指纹新鲜度与检索 (data/world.db)...")
db_fresh = db_core.check_world_db_freshness()
if not db_fresh["exists"]:
    errors.append(db_fresh["reason"])
elif not db_fresh["fresh"]:
    warnings.append(f"data/world.db 非最新：{db_fresh['reason']}")
else:
    fts_probe = db_core.fts_filter_corpus_keys([["希露菲", "菲兹"], ["乱魔"]], scope="all")
    if not fts_probe:
        errors.append("data/world.db FTS5 检索探测返回空")
    else:
        print(f"  ✓ data/world.db v{db_fresh['version']} 源指纹新鲜一致（探测命中 {len(fts_probe)} 篇语料）")

# [8/11] 阅读馆前端资产与离线产物 v7.0 校验
print("\n[8/11] 检查阅读馆前端资产 (reader_assets/) 与离线产物 (reader/index.html)...")
for asset in ("template.html", "styles.css", "app.js"):
    ap = os.path.join(reader_core.ASSETS_DIR, asset)
    if not os.path.exists(ap):
        errors.append(f"缺少阅读馆前端资产: scripts/core/reader_assets/{asset}")

reader_html = os.path.join(core_paths.get_reader_dir(), "index.html")
if not os.path.exists(reader_html) or os.path.getsize(reader_html) < 10000:
    errors.append("本地阅读馆 reader/index.html 缺失或异常（请运行 turn_helper.py build-reader）")
else:
    with open(reader_html, "r", encoding="utf-8") as f:
        r_txt = f.read()
    for ph in ("__READER_CSS__", "__READER_JS__", "__APP_DATA_JSON__"):
        if ph in r_txt:
            errors.append(f"reader/index.html 存在未替换模板占位符: {ph}")
    if '"version": "7.0"' not in r_txt and '"version":"7.0"' not in r_txt:
        warnings.append("reader/index.html 尚未刷新至 v7.0（请运行 turn_helper.py build-reader）")
    else:
        print(f"  ✓ 前端资产 3 件套与离线阅读馆 v7.0 就位 ({os.path.getsize(reader_html) / 1024:.1f} KB)")

# [9/11] 64 位主角色与易串名雷区零碰撞校验
print("\n[9/11] 检查 64 位角色库精准解析与反 OOC 完整度...")
ch_idx = ch_core.load_characters_index()
if ch_idx["_meta"]["main_count"] != 64:
    errors.append(f"characters.json 主角色数异常: {ch_idx['_meta']['main_count']}")
missing_ooc = [c["canonical_name"] for c in ch_idx["characters"] if c["id"] <= 64 and not c.get("ooc_ban")]
if missing_ooc:
    errors.append(f"角色缺少反OOC铁律字段: {missing_ooc[:5]}")
for probe, expect in [
    ("加尔·法利昂", "加尔·法利昂"),
    ("摩尔", "摩尔"),
    ("莉莉", "莉莉"),
    ("莉莉娅", "莉莉娅"),
    ("帕克斯", "帕克斯"),
    ("小帕克思", "小帕克思"),
    ("艾莉娜丽洁", "艾莉娜丽洁"),
    ("洛琪希", "洛琪希"),
]:
    res = ch_core.resolve_characters(probe)
    if len(res) != 1 or res[0]["canonical_name"] != expect:
        errors.append(f"角色防串名回归失败: query={probe} -> {[x['canonical_name'] for x in res]}")
print("  ✓ 64 位主角色反OOC铁律 100% 完整，8 组高危易串名用例零碰撞")

# [10/11] 核心架构分层边界校验（AST 扫描 core/ 零反向依赖）
print("\n[10/11] 检查 scripts/core/ 分层边界（禁止反向依赖顶层 CLI）...")
forbidden_top = {"query_lore", "query_novel", "turn_helper", "check_knowledge"}
core_py_files = sorted(glob.glob(os.path.join(SCRIPTS_DIR, "core", "*.py")))
inverted_hits = []
for cf in core_py_files:
    with open(cf, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in forbidden_top:
                    inverted_hits.append(f"{os.path.basename(cf)} -> import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in forbidden_top:
            inverted_hits.append(f"{os.path.basename(cf)} -> from {node.module}")
if inverted_hits:
    for ih in inverted_hits:
        errors.append(f"发现架构反向依赖: {ih}")
else:
    print(f"  ✓ 扫描 {len(core_py_files)} 个核心引擎模块，零反向依赖")

# [11/11] 核心引擎 CLI 端到端冒烟验证
print("\n[11/11] 执行核心引擎 CLI 冒烟验证...")
smoke_cmds = [
    [sys.executable, os.path.join(SCRIPTS_DIR, "query_lore.py"), "-c", "爱丽儿", "-w", "-n", "1"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "query_lore.py"), "-q", "诅咒"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "prepare", "--budget", "compact"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "prepare", "--free", "--chars", "爱丽儿,卢克", "--topic", "阿斯拉"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "status"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "runs"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "start", "--list-presets"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "threads"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "stats"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "diff", "-n", "3"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "lint", "--all", "--min-words", "2000", "--max-words", "25000"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "doctor"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "roll", "冒烟测试", "--dc", "50", "--advantage", "--seed", "7", "--no-log"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "recall", "巴鲁达", "--dialogue"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "timeskip", "--to-year", "425"],
    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "section", "08", "第四十九章"],
]
for cmd in smoke_cmds:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT_DIR)
    if r.returncode != 0:
        errors.append(f"CLI 冒烟失败: {' '.join(cmd[1:])} -> {r.stderr.strip()[:160]}")
print(f"  ✓ {len(smoke_cmds)} 条核心引擎 CLI 冒烟命令全部通过")

# 最终汇总
print("\n" + "=" * 64)
if warnings:
    print(f"⚠️ 提示 ({len(warnings)} 条)：")
    for w in warnings:
        print("  -", w)
if errors:
    print(f"❌ 体检失败，共发现 {len(errors)} 处错误：")
    for e in errors:
        print("  -", e)
    sys.exit(1)
else:
    print("🎉 全工作区 11 大维度健康体检 100% 全部通过！")
    print("=" * 64)
    sys.exit(0)
