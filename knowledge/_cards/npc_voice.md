# 场景卡 · npc_voice（NPC 开口时）

> 触发：任何有原著 NPC 说话的场景。

## 流程
1. 若本轮已跑过 `turn_helper.py prepare`，直接对齐备课包里自动拉出的本话出场人物口癖即可；若临时有新 NPC 进场开口，补跑 `python scripts/query_lore.py -c <角色名或别名>`（支持 64 位角色与常用别名）。
2. 对齐输出里的**口癖、语速、心理防御机制、反 OOC 禁令**再写台词。
3. 需要核对更长的文学引擎示范时，用 `python scripts/turn_helper.py section 07 <标题词>`，**不整本读 07**。

## 自检（写完前默念）
- 台词是否像这个人，而不是通用模板腔？
- NPC 是否在无理由谄媚、轻易倒戈或突然话多？
- 需要还原原著原话时，用 `python scripts/query_novel.py --dialogue "<关键词>"` 查原文。
