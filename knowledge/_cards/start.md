# 场景卡 · start（`/start` 建卡与新周目降生）

> **注意**：`/start` 代表**开启全新周目**（不会当作继续旧档）。若 `saves/current.md` 已有进行中的旧周目，降生落盘前必须先将旧档备份到 `saves/slots/<旧run_id>.md`，防止覆盖丢档。

## A. 未指定角色：建卡向导（不输出状态卡、不覆盖旧存档）
1. 动态读取十二时代与 25 大出身（禁止硬编码行号）：
   ```bash
   python scripts/turn_helper.py section 08 第四十九章
   python scripts/turn_helper.py section 04 第七章
   ```
2. 引导玩家选定：**时代 → 出身 → 一项不可逆缺陷特质（Flaw）**（可提供示例供选或自定义：`无斗气绝缘体（拉普拉斯因子）`、`魔力回路迟滞`、`斯佩路德绿发恶名`、`先天念话缺失`、`旧伤残疾`、`极端恐血症` 等）。

## B. 指定角色或完成建卡：引擎初始化新周目
1. 核查降生年份大势：`python scripts/query_lore.py -y <年份>`；按需调取开场 NPC 声音指纹：`python scripts/query_lore.py -c <角色>`。
2. 确定唯一 `run_id`（如 `rudeus_canon`、`eris_417`、`oc_fittoa_407`），**直接用引擎初始化新周目**（自动归档旧活跃周目、建立 `chapters/<run_id>/` 与 `saves/runs/<run_id>/state.json`、`saves/current.md`）：
   ```bash
   python scripts/turn_helper.py start --run-id <run_id> --protagonist "<主角名>" --birth-year <出生年> --year <开局年> --region "<大区>" --location "<起点>" --race "<种族出身>" --flaw "<缺陷特质>" --mode <canon|free> --canon-chapter-id <ID>
   ```
3. 按 [output_format.md](output_format.md) 规范写作第 001 话降生正文，写入 `chapters/<run_id>/第001话_[章节标题].md` 后运行 `turn_helper.py commit` 体检落盘并自动刷新阅读馆；聊天框仅输出回显 + 引擎渲染的首张状态卡 + 行动选项。

## 核心纪年速查锚点

| 事件 | 甲龙历 | 鲁迪/希露菲年龄 | 两妹年龄 |
|---|---|---|---|
| 鲁迪/希露菲出生 | 407 | 0 | — |
| 洛琪希家教期 | 410~412 | 3~5 | — |
| 爱夏/诺伦出生 | 412 年初 | 5 | 0 |
| 鲁迪去罗亚町 | 414 | 7 | 2.5 |
| 菲托亚大转移 | 417 | 10 | 5 |
| 西隆篇 | 420 | 13 | 8 |
| 魔法大学入学/成婚 | 422~423 | 15~16 | 10~11 |
| 迷宫/保罗牺牲/毒鼠 | 425 | 18 | 13 |
| 毕弗隆斯决战 | 429 | 22 | 17 |
| 鲁迪安息 | 481 | 74 | — |
