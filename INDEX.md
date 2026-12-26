# INDEX · 路由表与引擎速查（L1/L2 入口）

> 本文件只做**意图 → 场景卡 → 引擎命令/知识库切片**路由，不含知识正文。
> 精确章节目录自动生成于 [knowledge/_INDEX_AUTO.md](file:///e:/无职转生/knowledge/_INDEX_AUTO.md)。常驻规则见 [AGENTS.md](file:///e:/无职转生/AGENTS.md)。

## 一、意图路由

| 玩家意图 | 场景卡 | 引擎 / CLI 工具 |
|---|---|---|
| 开局建卡 / 新周目 | [start](file:///e:/无职转生/knowledge/_cards/start.md) | `turn_helper.py section 08 第四十九章`、`section 04 第七章`、`turn_helper.py start` |
| 日常推进 / 自由支线 / 空白插曲 | [daily](file:///e:/无职转生/knowledge/_cards/daily.md) | `turn_helper.py prepare --free --chars ... --topic ...` |
| 正史节点 / `/canon` / `/sync` | [canon_guard](file:///e:/无职转生/knowledge/_cards/canon_guard.md) | `turn_helper.py prepare`；`query_novel.py`；联网补漏 |
| NPC 开口对白 | [npc_voice](file:///e:/无职转生/knowledge/_cards/npc_voice.md) | `query_lore.py -c <角色>`（精准零串名，含完整反OOC） |
| 战斗 / 检定 `/roll` | [combat](file:///e:/无职转生/knowledge/_cards/combat.md) | `turn_helper.py roll "<行动>" --dc <数> --style ... --enemy-style ...` |
| 人神托梦 / 使徒 | [hitogami](file:///e:/无职转生/knowledge/_cards/hitogami.md) | `query_lore.py -d <1~10>` |
| 快进结算 | [timeskip](file:///e:/无职转生/knowledge/_cards/timeskip.md) | `turn_helper.py timeskip --to-year <年> [--apply]` |
| 存档 / 读档 / 切周目 / 状态 | [save_load](file:///e:/无职转生/knowledge/_cards/save_load.md) | `turn_helper.py status` / `runs` / `save` / `load` |
| 回溯本周目历史剧情与伏笔 | — | `turn_helper.py recall "<关键词>"` |
| 篇幅 / 文风 / 写盘 / 状态卡 | [output_format](file:///e:/无职转生/knowledge/_cards/output_format.md) | `turn_helper.py commit <章节文件> ...`（自动 lint + 落盘 + 刷阅读馆） |
| 校准纠偏 | [recovery](file:///e:/无职转生/knowledge/_cards/recovery.md) | `turn_helper.py lint`、`canon_guard.md` 禁错表 |
| 家族谱系 / 蛇足篇 | — | `query_lore.py -r <1~8或关键词>` |
| 地理 / 货币 / 势力 / 危险度 | — | `turn_helper.py section 01/04 <标题>` |

## 二、工作区模块与数据层一览

| 模块 / 目录 | 主题与职责 | 规模 |
|---|---|---|
| `knowledge/01~08` | 世界观、编年史、魔学剑派、势力、托梦、蛇足、64 角色声音指纹、规则 | 8 卷 ~450 KB |
| `data/characters.json` | 64 主角色 + 2 组合档案统一结构化库（404 精确别名，零串名） | 自动编译 |
| `data/canon_timeline.json` | 全 24 卷 283 话时空年份、POV 与节奏元数据 | 283 话 |
| `data/dual_pov.json` | 全 24 卷 48 源章 / 87 条主线 ⇄ 外传特典双视角雷达 | 87 条 |
| `data/world_events.json` | 太古~甲龙历 500 年世界时钟不可逆大事件表 | 28 项 |
| `data/style_rules.json` | 全库统一译名、口癖漂移与 10 条正史禁错规则表 | 自动体检 |
| `data/protagonist_presets.json` | 13 位原著主角声明式开局预设（生年月/战力/缺陷/初始NPC） | 一键开局 |
| `data/world.db` | 本地 SQLite FTS5 全文索引库 v7.0（445 语料 + 设定切片，~1ms 召回） | 可秒级重建 |
| `corpus/` | 正传 283 话（229 万字）+ 外传特典 162 篇（90 万字） | 约 319 万字 |
| `scripts/` & `scripts/core/` | 薄 CLI 入口 + 20 个高内聚领域核心模块（零反向依赖） | 分层架构 |
| `saves/runs/<run_id>/` | 状态机 `state.json` + 账本 `episodes.jsonl` + 检定 `rolls.jsonl` + 增量 FTS5 `memory.db` | 按周目隔离 |
| `reader/index.html` | 零依赖本地轻小说阅读馆 v7.0（含世界线族谱树与差分徽章） | 双击即开 |

## 三、核心引擎 CLI 速查

```bash
# 1. 回合完整闭环（首选）
python scripts/turn_helper.py prepare [--budget compact|standard|full]  # 导演台本（上话收尾+未解伏笔+近期检定+信息差+12主角分流+世界时钟+双视角+反OOC）
python scripts/turn_helper.py prepare --free --chars "爱丽儿,卢克" --topic "阿斯拉"  # 自由/空白插曲备课
python scripts/turn_helper.py roll "雪地无咏唱乱魔" --dc 65 --style 乱魔术 --enemy-style 常规咏唱 [--advantage|--disadvantage] [--apply-mana]  # 对称生克四维检定
python scripts/turn_helper.py recall "巴鲁达 翠绿" [--from-turn 1 --to-turn 15] [--dialogue]  # 周目 FTS5 加速双轨回溯
python scripts/turn_helper.py lint <章节文件> --fix [--dry-run]    # 上下文体检 2.0（纪年倒退/主语归因/信息差双轨）
python scripts/turn_helper.py lint --all                           # 一键批量体检当前周目全部章节
python scripts/turn_helper.py commit chapters/sylphiette_canon/第020话_xxx.md --autofix --canon-id 102 --coverage done --thread-add "伏笔|424|爱丽儿" --summary "..."

# 2. 周目、预设开局、差分、统计、伏笔、分叉、悔棋、直改、导出与自愈诊断
python scripts/turn_helper.py status                               # 精准渲染动态状态锚点卡 2.0
python scripts/turn_helper.py runs                                 # 查看所有周目与快照槽位
python scripts/turn_helper.py start --preset 洛琪希 [--run-id ...]  # 13 位原著主角一键正史开局（--list-presets 看清单）
python scripts/turn_helper.py diff [-n 8]                          # 查看逐轮状态差分轨迹（纪年/地点/魔力/伤势/NPC）
python scripts/turn_helper.py stats                                # 查看体量密度、角色出场榜、检定胜率与伏笔统计
python scripts/turn_helper.py threads [list|add|resolve]           # 管理周目未解伏笔与待收承诺
python scripts/turn_helper.py start --run-id eris_417 --protagonist 艾莉丝 --birth-year 405 --year 417 --mode canon
python scripts/turn_helper.py save [名称]                          # 同步存档并打 JSON+MD 双快照
python scripts/turn_helper.py load <周目或快照名>                  # 自动备份旧档并无损切换
python scripts/turn_helper.py fork <新分支id> --mode free --butterfly "..."  # 克隆平行IF世界线（含 rolls，支持历史反推）
python scripts/turn_helper.py rollback [--to-turn N]               # 一键悔棋回滚（同步恢复 rolls 与 memory.db，撤回章移至 _reverted/）
python scripts/turn_helper.py set --mode free --output-mode file --goal-add "..." --thread-add "..." --npc-update "卢克:托付:战友:夏利亚"
python scripts/turn_helper.py timeskip --to-year 426 [--apply]     # 岁月流转结算、到期伏笔预警与世界大势汇总
python scripts/turn_helper.py export [--format md|txt]             # 一键导出整本离线电子书
python scripts/turn_helper.py doctor [--fix]                       # 运行态自检（Schema v2 / 译名 / 账本 / memory.db / FTS5 / 阅读馆）与修复

# 3. 设定、语料与索引维护
python scripts/turn_helper.py section 08 第四十九章                # 动态按标题切片（免查行号）
python scripts/query_lore.py -c 艾莉娜丽洁                         # 精准角色查询（零串名）
python scripts/query_lore.py -y 425 / -d 5 / -r 诺伦婚礼 / -q 诅咒
python scripts/query_novel.py "希露菲 乱魔"                        # FTS5 加速原文检索（--gaiden / --all / --dialogue）
python scripts/turn_helper.py build-db                             # 一键重建角色库/12主角时空表/双视角表/带指纹FTS5索引
python scripts/turn_helper.py build-reader                         # 刷新模块化离线阅读馆 v7.0 (reader/index.html)
python scripts/check_knowledge.py                                  # 11 维全工作区健康与分层架构边界体检
python -m unittest discover -s tests -v                            # 沙箱隔离全量单元测试
```

## 四、读取纪律
- `knowledge/01~08` 大文件切片每轮最多 2 段，禁止整本打开；优先用 `turn_helper.py section` 或 `query_lore.py`。
- 场景卡、CLI 工具、原著 `read_file` 与存档读写不计入切片预算。
