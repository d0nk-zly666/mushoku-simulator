#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《无职转生：人生模拟器》核心游戏引擎 CLI v7.0 (turn_helper.py)
====================================================================
极简命令行解析与分发入口（所有子命令执行逻辑均位于 `scripts/core/cli_handlers.py`）。
"""

import argparse
import os
import sys
from typing import Any, Dict

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core import cli_handlers as handlers
from core import paths as core_paths
from core import state_store as ss_core

core_paths.ensure_utf8_stdout()

# 兼容旧调用方导入常量与助手
ROOT_DIR = core_paths.ROOT_DIR
KNOWLEDGE_DIR = core_paths.KNOWLEDGE_DIR
SAVES_DIR = core_paths.SAVES_DIR
DATA_DIR = core_paths.DATA_DIR


def parse_save_file(save_path: str) -> Dict[str, Any]:
    return ss_core.parse_save_frontmatter(save_path)


def _add_state_patch_args(parser: argparse.ArgumentParser, include_mode: bool = False) -> None:
    """commit 与 set 共享的单一状态补丁参数定义"""
    if include_mode:
        parser.add_argument("--mode", choices=["canon", "free"], help="切换 canon / free 模式")
        parser.add_argument("--output-mode", choices=["file", "chat"], help="切换 /file 或 /chat 输出模式")
    parser.add_argument("--canon-id", type=int, help="更新原著 manifest ID")
    parser.add_argument("--coverage", choices=["done", "half", "interlude"], help="原著覆盖状态")
    parser.add_argument("--node-desc", help="世界线节点描述")
    parser.add_argument("--year", type=int, help="更新当前甲龙历年份")
    parser.add_argument("--month", type=int, help="更新当前月份 (1~12)")
    parser.add_argument("--season", help="更新当前季节")
    parser.add_argument("--region", help="更新大区/国家")
    parser.add_argument("--location", help="更新具体地点")
    parser.add_argument("--danger", help="更新环境危机等级")
    parser.add_argument("--health", help="更新健康度")
    parser.add_argument("--mental", help="更新心智状态")
    parser.add_argument("--mana", type=int, help="更新魔力存量百分比 0~100")
    parser.add_argument("--currency", help="更新随身资金")
    parser.add_argument("--sword", help="更新剑术位阶")
    parser.add_argument("--magic", help="更新魔术位阶")
    parser.add_argument("--touki", help="更新斗气状态")
    parser.add_argument("--eyes", help="更新魔眼")
    parser.add_argument("--add-item", action="append", help="新增随身物（可多次传）")
    parser.add_argument("--remove-item", action="append", help="移除随身物（可多次传）")
    parser.add_argument("--goal-add", action="append", help="新增当前目标")
    parser.add_argument("--goal-done", action="append", help="完成并移除目标（关键词匹配）")
    parser.add_argument("--thread-add", action="append", help="登记伏笔/承诺（标题 或 标题|年份|关联NPC|备注）")
    parser.add_argument("--thread-resolve", action="append", help="回收伏笔（TH-001 或标题关键词）")
    parser.add_argument("--injury-add", action="append", help="记录新增伤残")
    parser.add_argument("--injury-heal", action="append", help="移除已愈伤势")
    parser.add_argument("--butterfly", action="append", help="记录一条正史偏离/蝴蝶效应")
    parser.add_argument("--npc-update", action="append", help="更新NPC羁绊与位置（角色名:阶段:关系:位置）")
    parser.add_argument("--npc-know", action="append", help="更新 NPC 已知情报（角色名:情报内容）")
    parser.add_argument("--npc-unaware", action="append", help="登记 NPC 信息差（角色名:未知秘密）")
    parser.add_argument("--npc-remove", action="append", help="移除退场 NPC（角色名）")
    parser.add_argument("--event", help="记入关键事件日志的一句话")
    parser.add_argument("--no-reader", action="store_true", help="跳过自动刷新阅读馆")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="《无职转生：人生模拟器》核心游戏引擎 CLI v7.0")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="回合前一键导演台本备课包")
    p_prep.add_argument("--save", help="指定存档路径（默认活跃 state.json）")
    p_prep.add_argument("--free", action="store_true", help="自由剧情 / 原著空白插曲模式")
    p_prep.add_argument("--topic", help="自由模式下顺带检索的知识库场景/势力/魔法关键词")
    p_prep.add_argument("--chapter-id", type=int, help="手动指定原著 Web 章节 ID")
    p_prep.add_argument("--year", type=int, help="手动指定甲龙历年份")
    p_prep.add_argument("--chars", help="手动指定出场/开口角色（逗号或空格分隔）")
    p_prep.add_argument("--compact", action="store_true", help="精简模式（等价 --budget compact）")
    p_prep.add_argument("--budget", choices=["compact", "standard", "full"], default="standard", help="Token 预算档位")
    p_prep.add_argument("--json", action="store_true")

    p_sec = sub.add_parser("section", help="按标题关键词动态切片读取 knowledge/01~08")
    p_sec.add_argument("module", help="模块编号（如 04、08）")
    p_sec.add_argument("heading", help="章节标题关键词")
    p_sec.add_argument("--json", action="store_true")

    p_lint = sub.add_parser("lint", help="章节写盘后上下文感知体检（支持 --fix 与 --all 全周目批量体检）")
    p_lint.add_argument("file", nargs="?", default=None, help="章节 Markdown 文件路径（--all 时可省略）")
    p_lint.add_argument("--all", action="store_true", help="批量体检指定/当前周目下的全部章节")
    p_lint.add_argument("--run-id", help="配合 --all 指定周目")
    p_lint.add_argument("--min-words", type=int, default=8000)
    p_lint.add_argument("--max-words", type=int, default=11500)
    p_lint.add_argument("--protagonist", help="主控角色名")
    p_lint.add_argument("--no-header-check", action="store_true")
    p_lint.add_argument("--no-state", action="store_true", help="禁用存档上下文与信息差检测")
    p_lint.add_argument("--fix", action="store_true", help="自动修复双引号与规范译名漂移")
    p_lint.add_argument("--add-header", help="配合 --fix 补齐缺失首行标题")
    p_lint.add_argument("--dry-run", action="store_true", help="配合 --fix 仅预览不写盘")
    p_lint.add_argument("--json", action="store_true")

    p_idx = sub.add_parser("build-index", help="自动生成 knowledge/_INDEX_AUTO.md 目录索引")
    p_idx.add_argument("-o", "--output")

    p_status = sub.add_parser("status", help="渲染精准『动态状态锚点卡 2.0』")
    p_status.add_argument("--run-id")
    p_status.add_argument("--json", action="store_true")

    p_runs = sub.add_parser("runs", help="列出所有周目与命名快照槽位")
    p_runs.add_argument("--json", action="store_true")

    p_start = sub.add_parser("start", help="开启全新周目（支持 --preset 13 位原著主角一键开局）")
    p_start.add_argument("--preset", help="使用原著主角预设开局（如 希露菲叶特 / 艾莉丝 / 洛琪希 / 鲁迪乌斯）")
    p_start.add_argument("--list-presets", action="store_true", help="列出全部可用原著主角开局预设")
    p_start.add_argument("--run-id", default=None)
    p_start.add_argument("--protagonist", default=None)
    p_start.add_argument("--birth-year", type=int, default=None)
    p_start.add_argument("--birth-month", type=int, default=None)
    p_start.add_argument("--year", type=int, default=None)
    p_start.add_argument("--month", type=int, default=None)
    p_start.add_argument("--season")
    p_start.add_argument("--region", default=None)
    p_start.add_argument("--location", default=None)
    p_start.add_argument("--race", default=None)
    p_start.add_argument("--identity", default=None)
    p_start.add_argument("--flaw", default=None)
    p_start.add_argument("--mode", choices=["canon", "free"], default="canon")
    p_start.add_argument("--output-mode", choices=["file", "chat"], default="file")
    p_start.add_argument("--canon-chapter-id", type=int, default=None)
    p_start.add_argument("--danger", default=None)
    p_start.add_argument("--sword", default=None)
    p_start.add_argument("--magic", default=None)
    p_start.add_argument("--touki", default=None)
    p_start.add_argument("--eyes", default=None)
    p_start.add_argument("--inventory", default="")
    p_start.add_argument("--goals", default="")
    p_start.add_argument("--no-reader", action="store_true")
    p_start.add_argument("--json", action="store_true")

    p_save = sub.add_parser("save", help="同步当前状态并生成 JSON+MD 双格式命名快照")
    p_save.add_argument("name", nargs="?", default=None)
    p_save.add_argument("--json", action="store_true")

    p_load = sub.add_parser("load", help="无损切换至指定周目或快照")
    p_load.add_argument("target", nargs="?", default=None)
    p_load.add_argument("--no-reader", action="store_true")
    p_load.add_argument("--json", action="store_true")

    p_roll = sub.add_parser("roll", help="真随机 D100 四维公开检定（对称生克 / 伤病读取 / 优劣势 / 可选扣魔）")
    p_roll.add_argument("action")
    p_roll.add_argument("--dc", type=int, default=50)
    p_roll.add_argument("--style")
    p_roll.add_argument("--enemy-style")
    p_roll.add_argument("--terrain", default="常规")
    p_roll.add_argument("--fatigue", choices=["轻度", "中度", "重度", "力竭"])
    p_roll.add_argument("--bonus", type=int, default=0)
    p_roll.add_argument("--advantage", action="store_true", help="优势检定 2d100 取高")
    p_roll.add_argument("--disadvantage", action="store_true", help="劣势检定 2d100 取低")
    p_roll.add_argument("--apply-mana", action="store_true", help="按建议消耗自动扣减当前存档魔力")
    p_roll.add_argument("--seed", type=int)
    p_roll.add_argument("--no-state", action="store_true")
    p_roll.add_argument("--no-log", action="store_true")
    p_roll.add_argument("--json", action="store_true")

    p_rec = sub.add_parser("recall", help="周目双轨历史记忆回溯（FTS5 增量缓存 + 状态记忆 + 章节正文）")
    p_rec.add_argument("keyword")
    p_rec.add_argument("--run-id")
    p_rec.add_argument("-n", "--limit", type=int, default=6)
    p_rec.add_argument("-C", "--context", type=int, default=2)
    p_rec.add_argument("--from-turn", type=int)
    p_rec.add_argument("--to-turn", type=int)
    p_rec.add_argument("--dialogue", action="store_true", help="仅匹配对白与内心独白")
    p_rec.add_argument("--no-state", action="store_true", help="仅扫章节正文")
    p_rec.add_argument("--json", action="store_true")

    p_com = sub.add_parser("commit", help="回合写后原子提交（--autofix -> 体检 -> 差分 -> 状态机 -> 账本 -> 阅读馆）")
    p_com.add_argument("file")
    p_com.add_argument("--turn", type=int)
    p_com.add_argument("--summary")
    p_com.add_argument("--cliffhanger")
    p_com.add_argument("--min-words", type=int, default=8000)
    p_com.add_argument("--max-words", type=int, default=11500)
    p_com.add_argument("--autofix", action="store_true", help="提交前先自动修复双引号与规范译名")
    p_com.add_argument("--no-header-check", action="store_true")
    p_com.add_argument("--force", action="store_true", help="忽略体检错误强制提交")
    p_com.add_argument("--snapshot", action="store_true", help="顺带生成里程碑快照")
    p_com.add_argument("--json", action="store_true")
    _add_state_patch_args(p_com, include_mode=False)

    p_fork = sub.add_parser("fork", help="克隆平行 IF 世界线分支（父档零污染）")
    p_fork.add_argument("new_run_id")
    p_fork.add_argument("--from-turn", type=int)
    p_fork.add_argument("--mode", choices=["canon", "free"], default="free")
    p_fork.add_argument("--butterfly", default="")
    p_fork.add_argument("--no-switch", action="store_true")
    p_fork.add_argument("--no-reader", action="store_true")
    p_fork.add_argument("--json", action="store_true")

    p_rb = sub.add_parser("rollback", help="一键悔棋回滚至上一状态点（撤回章节安全移入 _reverted/）")
    p_rb.add_argument("--to-turn", type=int)
    p_rb.add_argument("--no-reader", action="store_true")
    p_rb.add_argument("--json", action="store_true")

    p_set = sub.add_parser("set", help="直接原子更新状态机字段（模式/目标/伏笔/资金/伤势/NPC 信息差等）")
    p_set.add_argument("--json", action="store_true")
    _add_state_patch_args(p_set, include_mode=True)

    p_th = sub.add_parser("threads", help="管理周目未解伏笔与待收承诺（list / add / resolve）")
    p_th.add_argument("action", nargs="?", choices=["list", "add", "resolve"], default="list")
    p_th.add_argument("target", nargs="?", default=None)
    p_th.add_argument("--due-year", type=int)
    p_th.add_argument("--npcs", help="关联角色（逗号分隔）")
    p_th.add_argument("--note", help="补充备注")
    p_th.add_argument("--all", action="store_true", help="list 时同时显示已回收伏笔")
    p_th.add_argument("--no-reader", action="store_true")
    p_th.add_argument("--json", action="store_true")

    p_diff = sub.add_parser("diff", help="查看周目逐轮状态差分轨迹")
    p_diff.add_argument("--run-id")
    p_diff.add_argument("-n", "--last", type=int, default=8, help="展示最近 N 话（0 表示全部）")
    p_diff.add_argument("--json", action="store_true")

    p_stats = sub.add_parser("stats", help="查看周目叙事体量、角色出场、检定胜率与伏笔统计")
    p_stats.add_argument("--run-id")
    p_stats.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor", help="引擎运行态自检与一键无损自愈（Schema / 译名 / 账本 / memory.db / FTS5 / 阅读馆）")
    p_doc.add_argument("--fix", action="store_true", help="自动无损修复检测到的漂移项")
    p_doc.add_argument("--run-id", help="仅检查指定周目")
    p_doc.add_argument("--local-only", action="store_true", help="仅检查周目存档，跳过全局索引与阅读馆")
    p_doc.add_argument("--json", action="store_true")

    p_exp = sub.add_parser("export", help="将指定周目已写章节导出为整本离线 Markdown / TXT 电子书")
    p_exp.add_argument("--run-id")
    p_exp.add_argument("--format", choices=["md", "txt"], default="md")
    p_exp.add_argument("-o", "--output")
    p_exp.add_argument("--json", action="store_true")

    p_mig = sub.add_parser("migrate", help="将历史 Markdown 存档与章节迁移至分层状态机")
    p_mig.add_argument("--json", action="store_true")

    p_ts = sub.add_parser("timeskip", help="岁月流转结算底座（跨年世界大势、到期伏笔与 NPC 岁数推演）")
    p_ts.add_argument("--to-year", type=int, required=True)
    p_ts.add_argument("--to-month", type=int)
    p_ts.add_argument("--season")
    p_ts.add_argument("--location")
    p_ts.add_argument("--note")
    p_ts.add_argument("--apply", action="store_true")
    p_ts.add_argument("--no-reader", action="store_true")
    p_ts.add_argument("--json", action="store_true")

    p_rdr = sub.add_parser("build-reader", help="编译本地零依赖离线沉浸轻小说阅读馆 v7.0 (reader/index.html)")
    p_rdr.add_argument("-o", "--output")
    p_rdr.add_argument("--json", action="store_true")

    p_db = sub.add_parser("build-db", help="一键重建角色库、全卷时空表、双视角表与 SQLite FTS5 全文库")
    p_db.add_argument("--json", action="store_true")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    fn = handlers.COMMAND_DISPATCH.get(args.cmd)
    if fn:
        return fn(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
