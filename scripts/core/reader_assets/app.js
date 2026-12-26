const state = {
  runId: localStorage.getItem("mt_last_run") || APP_DATA.active_run_id || (APP_DATA.runs[0] && APP_DATA.runs[0].run_id) || "",
  chapterIdx: 0,
  searchQuery: "",
  showSpoilers: false,
  fontSize: Number(localStorage.getItem("mt_font_size") || 18),
  theme: localStorage.getItem("mt_theme") || "parchment",
  readerWidth: localStorage.getItem("mt_reader_width") || "780px",
  bookmarks: JSON.parse(localStorage.getItem("mt_bookmarks_v5") || "[]"),
};

function esc(s) {
  return String(s ?? "").replace(/[&<>"]/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[m]));
}

function escJs(s) {
  return esc(String(s ?? "").replace(/\\/g, "\\\\").replace(/'/g, "\\'"));
}

function debounce(fn, waitMs) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), waitMs);
  };
}

function showToast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => t.classList.remove("show"), 1900);
}

function copyCmd(cmd) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(cmd).then(() => showToast("已复制指令：" + cmd));
  } else {
    showToast("指令：" + cmd);
  }
}

function getRun() {
  return APP_DATA.runs.find(r => r.run_id === state.runId) || APP_DATA.runs[0];
}

function applyPrefs() {
  document.documentElement.setAttribute("data-theme", state.theme);
  document.documentElement.style.setProperty("--reader-size", state.fontSize + "px");
  document.documentElement.style.setProperty("--reader-width", state.readerWidth);
  document.getElementById("themeSelect").value = state.theme;
  document.getElementById("widthSelect").value = state.readerWidth;
  localStorage.setItem("mt_theme", state.theme);
  localStorage.setItem("mt_font_size", String(state.fontSize));
  localStorage.setItem("mt_reader_width", state.readerWidth);
}

function isBookmarked(runId, turn, pIdx) {
  return state.bookmarks.some(b => b.runId === runId && b.turn === turn && b.pIdx === pIdx);
}

function persistBookmarks() {
  localStorage.setItem("mt_bookmarks_v5", JSON.stringify(state.bookmarks));
}

function toggleBookmark(pIdx) {
  const run = getRun();
  if (!run) return;
  const ch = run.chapters[state.chapterIdx];
  if (!ch) return;
  const paras = ch.body.split(/\n+/).map(x => x.trim()).filter(Boolean);
  const text = paras[pIdx] || "";
  const existIdx = state.bookmarks.findIndex(b => b.runId === run.run_id && b.turn === ch.turn && b.pIdx === pIdx);
  if (existIdx >= 0) {
    state.bookmarks.splice(existIdx, 1);
    showToast("已取消收藏");
  } else {
    state.bookmarks.unshift({
      runId: run.run_id,
      turn: ch.turn,
      chIdx: state.chapterIdx,
      title: ch.title,
      pIdx,
      excerpt: text.slice(0, 140),
    });
    showToast("已收藏这段名场面 ⭐");
  }
  persistBookmarks();
  renderChapterBody({ preserveScroll: true });
  renderStats();
}

function exportBookmarksJson() {
  const blob = new Blob([JSON.stringify(state.bookmarks, null, 2)], { type: "application/json;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "mushoku_bookmarks.json";
  a.click();
  URL.revokeObjectURL(a.href);
  showToast(`已导出 ${state.bookmarks.length} 条名场面收藏`);
}

function triggerImportBookmarks() {
  const inp = document.getElementById("bmImportFile");
  if (inp) inp.click();
}

function scrollToParagraph(pIdx) {
  setTimeout(() => {
    const el = document.getElementById("para-" + pIdx);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1400);
  }, 50);
}

function jumpToBookmark(runId, chIdx, pIdx) {
  if (state.runId !== runId) switchRun(runId);
  switchTab("reader");
  selectChapter(chIdx, { skipScrollRestore: true });
  scrollToParagraph(pIdx);
}

function jumpToSearchHit(chIdx, pIdx) {
  switchTab("reader");
  selectChapter(chIdx, { skipScrollRestore: true });
  if (pIdx >= 0) scrollToParagraph(pIdx);
}

/* IME 安全的角色声纹百科浏览器：搜索框与结果列表 DOM 彻底隔离，绝不打断中文拼音输入 */
function renderGlossaryList(filterTerm = "") {
  const listEl = document.getElementById("glossaryList");
  if (!listEl) return;
  const list = Object.values(APP_DATA.glossary || {}).sort((a, b) => a.id - b.id);
  const q = filterTerm.trim().toLowerCase();
  const filtered = q
    ? list.filter(g => (g.name + " " + g.title + " " + g.identity + " " + g.catchphrases).toLowerCase().includes(q))
    : list;
  document.getElementById("drawerTitle").textContent = `全员声音指纹百科 (${filtered.length}/${list.length})`;
  listEl.innerHTML = filtered.map(g => `
    <div class="gloss-item" onclick="openCharDrawer('${escJs(g.name)}')">
      <div style="font-weight:700;font-size:13.5px;color:var(--accent)">[${String(g.id).padStart(2, "0")}] ${esc(g.title)}</div>
      <div style="font-size:12px;color:var(--text-muted);margin-top:3px">${esc((g.identity || "").slice(0, 75))}</div>
    </div>
  `).join("") || "<p style='color:var(--text-muted)'>未匹配到角色词条。</p>";
}

function openGlossaryBrowser(initialTerm = "") {
  const body = document.getElementById("drawerBody");
  body.innerHTML = `
    <div class="glossary-shell">
      <input type="search" id="glossarySearch" value="${esc(initialTerm)}" placeholder="搜角色名、称号、口癖（支持中文输入法）..." style="width:100%;margin-bottom:12px" />
      <div id="glossaryList"></div>
    </div>
  `;
  renderGlossaryList(initialTerm);
  document.getElementById("drawerMask").classList.add("open");
  document.getElementById("charDrawer").classList.add("open");

  const inp = document.getElementById("glossarySearch");
  if (inp) {
    let composing = false;
    inp.addEventListener("compositionstart", () => { composing = true; });
    inp.addEventListener("compositionend", e => { composing = false; renderGlossaryList(e.target.value); });
    inp.addEventListener("input", e => { if (!composing) renderGlossaryList(e.target.value); });
    inp.focus();
  }
}

function openCharDrawer(name) {
  const run = getRun();
  const g = APP_DATA.glossary[name];
  const npc = run && (run.state.npcs || []).find(n => n.name === name);
  document.getElementById("drawerTitle").textContent = (g && g.title) || name;
  let html = "";
  if (npc) {
    html += `<div class="card" style="padding:14px;margin-bottom:14px">
      <div style="font-weight:700;margin-bottom:6px">🔗 当前周目羁绊：${esc(npc.stage || "同行")} · ${esc(npc.relation || "")}</div>
      ${npc.location ? `<div style="font-size:12.5px;color:var(--text-muted)">📍 ${esc(npc.location)}</div>` : ""}
      ${(npc.knows && npc.knows.length) ? `<div class="info-box info-know"><strong>✓ TA 已知：</strong><br/>${npc.knows.map(k => "• " + esc(k)).join("<br/>")}</div>` : ""}
      ${(npc.unaware_of && npc.unaware_of.length) ? `<div class="info-box info-blind"><strong>🔒 信息差（未知）：</strong><br/>${npc.unaware_of.map(u => "• " + esc(u)).join("<br/>")}</div>` : ""}
    </div>`;
  }
  if (g) {
    html += `
      <div style="margin-bottom:12px"><strong>🎭 身份底色</strong><div style="color:var(--text-muted)">${esc(g.identity)}</div></div>
      <div style="margin-bottom:12px"><strong>🗣️ 口癖特征</strong><div style="color:var(--text-muted)">${esc(g.catchphrases)}</div></div>
      <div style="margin-bottom:12px"><strong>🎙️ 语速声调</strong><div style="color:var(--text-muted)">${esc(g.tone)}</div></div>
      ${g.high_freq ? `<div style="margin-bottom:12px"><strong>💬 标志性高频词句</strong><div style="color:var(--accent)">${esc(g.high_freq)}</div></div>` : ""}
    `;
  } else if (!npc) {
    html += `<p style="color:var(--text-muted)">暂无该角色的详细词条记录。</p>`;
  }
  document.getElementById("drawerBody").innerHTML = html;
  document.getElementById("drawerMask").classList.add("open");
  document.getElementById("charDrawer").classList.add("open");
}

function closeDrawer() {
  document.getElementById("drawerMask").classList.remove("open");
  document.getElementById("charDrawer").classList.remove("open");
}

function openHelp() { document.getElementById("helpMask").classList.add("open"); }
function closeHelp() { document.getElementById("helpMask").classList.remove("open"); }
function toggleHelp() { document.getElementById("helpMask").classList.toggle("open"); }
function toggleZen() { document.body.classList.toggle("zen"); }

function exportBook(fmt) {
  const run = getRun();
  if (!run || !run.chapters.length) { showToast("该周目暂无可导出的章节"); return; }
  const p = run.state.protagonist;
  const parts = [];
  if (fmt === "md") {
    parts.push(`# 《无职转生：人生模拟器 · ${p.name}线（${run.run_id}）》\n`);
    parts.push(`> 共 ${run.chapters.length} 话 · 累计 ${run.total_words.toLocaleString()} 汉字\n\n---\n`);
    run.chapters.forEach(c => {
      parts.push(`\n## 第${String(c.turn).padStart(3, "0")}话 · ${c.title}\n\n${c.body}\n\n---\n`);
    });
  } else {
    parts.push(`《无职转生：人生模拟器 · ${p.name}线（${run.run_id}）》\n共 ${run.chapters.length} 话 · 累计 ${run.total_words.toLocaleString()} 汉字\n` + "=".repeat(40) + "\n\n");
    run.chapters.forEach(c => {
      parts.push(`第${String(c.turn).padStart(3, "0")}话  ${c.title}\n` + "-".repeat(32) + "\n\n" + c.body + "\n\n\n");
    });
  }
  const blob = new Blob([parts.join("")], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `无职转生_${p.name}_${run.run_id}.${fmt}`;
  a.click();
  URL.revokeObjectURL(a.href);
  showToast(`已导出整本 ${fmt.toUpperCase()} 电子书`);
}

function formatDeltaPills(delta) {
  if (!delta || !Object.keys(delta).length) return "";
  const pills = [];
  if (delta.year) pills.push(`纪年 ${delta.year[0]}→${delta.year[1]}`);
  if (delta.location) pills.push(`📍 ${delta.location[1]}`);
  if (delta.mana_pct) pills.push(`💧 魔力 ${delta.mana_pct[0]}%→${delta.mana_pct[1]}%`);
  if (delta.injuries_added && delta.injuries_added.length) pills.push(`🩸 +伤:${delta.injuries_added.join("、")}`);
  if (delta.injuries_healed && delta.injuries_healed.length) pills.push(`💚 愈:${delta.injuries_healed.join("、")}`);
  if (delta.items_added && delta.items_added.length) pills.push(`🎒 +${delta.items_added.slice(0, 2).join("、")}`);
  if (delta.threads_added && delta.threads_added.length) pills.push(`🧷 +${delta.threads_added.length} 伏笔`);
  if (delta.threads_resolved && delta.threads_resolved.length) pills.push(`✓ 回收 ${delta.threads_resolved.length} 伏笔`);
  if (delta.butterflies_added && delta.butterflies_added.length) pills.push(`🦋 蝴蝶效应`);
  if (delta.npc_changes && delta.npc_changes.length) pills.push(`🕸️ ${delta.npc_changes.slice(0, 2).join(" · ")}`);
  if (!pills.length) return "";
  return `<div class="delta-strip"><span style="color:var(--text-muted);font-weight:700">本话状态变动 Δ</span>${pills.map(p => `<span class="delta-pill">${esc(p)}</span>`).join("")}</div>`;
}

function formatBodyHtml(runId, turn, body, highlightTerm) {
  const paras = body.split(/\n+/).map(x => x.trim()).filter(Boolean);
  const qRe = highlightTerm ? new RegExp("(" + highlightTerm.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi") : null;
  return paras.map((p, idx) => {
    let cls = "";
    if (p.startsWith("「") && p.endsWith("」")) cls = "p-dialogue";
    else if (p.startsWith("『") && p.endsWith("』")) cls = "p-monologue";
    let h = esc(p);
    if (qRe) h = h.replace(qRe, "<mark>$1</mark>");
    h = h.replace(/(『[^』]+』)/g, '<span class="hl-mono">$1</span>');
    const starred = isBookmarked(runId, turn, idx);
    return `<div class="para-row" id="para-${idx}">
      <button class="star-btn ${starred ? "starred" : ""}" onclick="toggleBookmark(${idx})" title="收藏此段">${starred ? "★" : "☆"}</button>
      <p class="${cls}">${h}</p>
    </div>`;
  }).join("\n");
}

function renderRunSelector() {
  const sel = document.getElementById("runSelect");
  sel.innerHTML = APP_DATA.runs.map(r => {
    const label = `${r.active ? "★ " : ""}${r.state.protagonist.name} · ${r.run_id} (${r.chapters.length}话)`;
    return `<option value="${esc(r.run_id)}" ${r.run_id === state.runId ? "selected" : ""}>${esc(label)}</option>`;
  }).join("");
}

function renderChapterList() {
  const run = getRun();
  const listEl = document.getElementById("chapterList");
  if (!run) { listEl.innerHTML = "<p style='padding:12px'>暂无周目</p>"; return; }
  document.getElementById("sideCount").textContent = `${run.chapters.length} 话`;
  document.getElementById("sideWords").textContent = `${run.total_words.toLocaleString()} 汉字`;

  const q = state.searchQuery.trim();
  if (q) {
    const qLow = q.toLowerCase();
    const hits = [];
    run.chapters.forEach((ch, idx) => {
      const paras = ch.body.split(/\n+/).map(x => x.trim()).filter(Boolean);
      const paraMatches = [];
      paras.forEach((pText, pIdx) => {
        const pos = pText.toLowerCase().indexOf(qLow);
        if (pos !== -1) {
          paraMatches.push({
            pIdx,
            snip: pText.slice(Math.max(0, pos - 20), pos + 64),
          });
        }
      });
      if (paraMatches.length) {
        paraMatches.slice(0, 4).forEach((m, mi) => {
          hits.push({
            idx,
            pIdx: m.pIdx,
            ch,
            snip: m.snip,
            badge: mi === 0 && paraMatches.length > 1 ? `共 ${paraMatches.length} 处` : `第 ${m.pIdx + 1} 段`,
          });
        });
      } else if (ch.title.toLowerCase().includes(qLow)) {
        hits.push({ idx, pIdx: -1, ch, snip: ch.title, badge: "标题命中" });
      }
    });
    if (!hits.length) {
      listEl.innerHTML = `<div style="padding:14px;color:var(--text-muted);font-size:13px">未找到包含「${esc(q)}」的段落</div>`;
      return;
    }
    listEl.innerHTML = hits.map(h => `
      <div class="search-hit" onclick="jumpToSearchHit(${h.idx}, ${h.pIdx})">
        <div class="ch-item-title" style="display:flex;justify-content:space-between;gap:6px">
          <span>第${String(h.ch.turn).padStart(3, "0")}话 · ${esc(h.ch.title)}</span>
          <span class="badge accent" style="flex-shrink:0">${esc(h.badge)}</span>
        </div>
        <div style="font-size:12px;color:var(--text-muted);line-height:1.5">…${esc(h.snip)}…</div>
      </div>
    `).join("");
    return;
  }

  listEl.innerHTML = run.chapters.map((ch, idx) => `
    <div class="ch-item ${idx === state.chapterIdx ? "active" : ""}" onclick="selectChapter(${idx})">
      <div class="ch-item-title">第${String(ch.turn).padStart(3, "0")}话 · ${esc(ch.title)}</div>
      <div class="ch-item-meta">
        <span>${ch.year ? `甲龙历${ch.year}年` : ""} · ${ch.word_count.toLocaleString()}字</span>
        <span>约${Math.max(1, Math.round(ch.word_count / 500))}分</span>
      </div>
      ${ch.cast && ch.cast.length ? `<div class="ch-item-cast">出场：${esc(ch.cast.join("、"))}</div>` : ""}
    </div>
  `).join("");
}

function renderChapterBody(opts = {}) {
  const run = getRun();
  const paper = document.getElementById("readerPaper");
  const scroller = document.getElementById("readerScroll");
  if (!run || !run.chapters.length) {
    paper.innerHTML = `<h2>该周目暂无已落盘章节</h2><p style="color:var(--text-muted)">推进剧情后运行 <code>turn_helper.py commit</code> 即可自动收录到阅读馆。</p>`;
    return;
  }
  if (state.chapterIdx >= run.chapters.length) state.chapterIdx = run.chapters.length - 1;
  const ch = run.chapters[state.chapterIdx];
  const prevDis = state.chapterIdx <= 0 ? "disabled" : "";
  const nextDis = state.chapterIdx >= run.chapters.length - 1 ? "disabled" : "";
  const mins = Math.max(1, Math.round(ch.word_count / 500));
  const turnRolls = (run.rolls || []).filter(r => Number(r.turn) === Number(ch.turn));
  const prevScroll = scroller.scrollTop;

  paper.innerHTML = `
    <div class="chapter-kicker">
      <span>${esc(run.state.protagonist.name)}线 · 第 ${String(ch.turn).padStart(3, "0")} 话 ${ch.year ? `· 甲龙历 ${ch.year} 年` : ""} ${ch.location ? `· ${esc(ch.location)}` : ""}</span>
      <span style="font-weight:400;color:var(--text-muted)">约 ${mins} 分钟读完</span>
    </div>
    <h1 class="chapter-h1">${esc(ch.title)}</h1>
    <div class="chapter-badges">
      <span class="badge accent">${ch.word_count.toLocaleString()} 汉字</span>
      ${ch.dialogues ? `<span class="badge">对白 ${ch.dialogues} 句</span>` : ""}
      ${ch.monologues ? `<span class="badge">心声 ${ch.monologues} 处</span>` : ""}
      ${turnRolls.length ? `<span class="badge warn clickable" onclick="switchTab('stats')" title="查看本话四维公开检定记录">🎲 本话 ${turnRolls.length} 次检定 ↗</span>` : ""}
      ${(ch.cast || []).map(c => `<span class="badge clickable" onclick="openCharDrawer('${escJs(c)}')" title="点击查看角色百科">${esc(c)} ↗</span>`).join("")}
    </div>
    ${formatDeltaPills(ch.delta)}
    <div class="chapter-body">${formatBodyHtml(run.run_id, ch.turn, ch.body, state.searchQuery.trim())}</div>
    <div class="chapter-nav">
      <button class="nav-btn" ${prevDis} onclick="selectChapter(${state.chapterIdx - 1})">← 上一话</button>
      <button class="nav-btn" ${nextDis} onclick="selectChapter(${state.chapterIdx + 1})">下一话 →</button>
    </div>
  `;
  localStorage.setItem("mt_ch_" + run.run_id, String(state.chapterIdx));
  if (opts.preserveScroll) {
    scroller.scrollTop = prevScroll;
  } else if (!opts.skipScrollRestore) {
    const savedScroll = Number(localStorage.getItem(`mt_scroll_${run.run_id}_${ch.turn}`) || 0);
    scroller.scrollTop = Number.isFinite(savedScroll) && savedScroll > 0 ? savedScroll : 0;
  } else {
    scroller.scrollTop = 0;
  }
  updateProgress();
}

function renderStatus() {
  const run = getRun();
  const el = document.getElementById("statusContainer");
  if (!run) return;
  const s = run.state;
  const p = s.protagonist, tl = s.time_location, st = s.status, cb = s.combat, cn = s.canon;
  const manaPct = Number(st.mana_pct ?? 100);
  const divPct = Number(cn.divergence_pct ?? 100);
  const threads = s.threads || [];
  const openThreads = threads.filter(t => t.status === "open");

  el.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <h2><span>🧙 角色档案</span><span class="badge accent">${esc(s.meta.game_mode.toUpperCase())} · 第 ${s.meta.turn} 轮</span></h2>
        <div class="kv"><div class="kv-k">主控角色</div><div><strong>${esc(p.name)}</strong>（${p.age} 岁 · 甲龙历 ${p.birth_year} 年生）</div></div>
        <div class="kv"><div class="kv-k">种族出身</div><div>${esc(p.race_origin || "—")}</div></div>
        <div class="kv"><div class="kv-k">身份阶层</div><div>${esc(p.identity || "—")}</div></div>
        <div class="kv"><div class="kv-k">缺陷特质</div><div style="color:var(--warn)">${esc(p.flaw || "无")}</div></div>
      </div>
      <div class="card">
        <h2><span>🧭 时空与身心</span><span class="badge">${esc(tl.danger_level)}</span></h2>
        <div class="kv"><div class="kv-k">甲龙历</div><div>甲龙历 <strong>${tl.year}</strong> 年${tl.month ? ` ${tl.month} 月` : ""}（${esc(tl.season || "")}）</div></div>
        <div class="kv"><div class="kv-k">当前坐标</div><div>${esc(tl.region)} ＞ ${esc(tl.location)}</div></div>
        <div class="kv"><div class="kv-k">健康与心智</div><div>${esc(st.health)} ｜ ${esc(st.mental)}</div></div>
        ${(st.injuries && st.injuries.length) ? `<div class="kv"><div class="kv-k">当前伤势</div><div style="color:var(--danger)">${st.injuries.map(esc).join("、")}</div></div>` : ""}
        <div class="kv"><div class="kv-k">魔力存量</div><div style="flex:1">${manaPct}%（${esc(st.mana_tier)}）<div class="bar-track"><div class="bar-fill" style="width:${manaPct}%"></div></div></div></div>
      </div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h2>⚔️ 战力位阶</h2>
        <div class="kv"><div class="kv-k">剑术流派</div><div>${esc(cb.sword_styles)}</div></div>
        <div class="kv"><div class="kv-k">斗气缠绕</div><div>${esc(cb.touki)}</div></div>
        <div class="kv"><div class="kv-k">魔术造诣</div><div>${esc(cb.magic_tiers)}</div></div>
        <div class="kv"><div class="kv-k">特殊魔眼</div><div>${esc(cb.special_eyes)}</div></div>
      </div>
      <div class="card">
        <h2><span>🌌 世界线与目标</span><span class="badge accent">正史同调 ${divPct.toFixed(1)}%</span></h2>
        <div class="kv"><div class="kv-k">当前节点</div><div>${esc(cn.node_desc)}</div></div>
        <div class="kv"><div class="kv-k">当前目标</div><div>${(s.goals || []).map(g => `• ${esc(g)}`).join("<br/>") || "无"}</div></div>
        <div class="kv"><div class="kv-k">蝴蝶效应</div><div>${(cn.butterflies && cn.butterflies.length) ? cn.butterflies.map(b => `• ${esc(b)}`).join("<br/>") : "尚未产生正史偏离"}</div></div>
      </div>
    </div>
    <div class="card">
      <h2>
        <span>🧷 伏笔与待解承诺（未解 ${openThreads.length} / 总计 ${threads.length}）</span>
        <button class="ctrl-btn" onclick="copyCmd('python scripts/turn_helper.py threads add &quot;伏笔标题&quot; --due-year ${tl.year + 1}')">📋 复制登记命令</button>
      </h2>
      ${threads.length ? threads.map(th => `
        <div class="thread-row ${esc(th.status)}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <strong>[${esc(th.id)}] ${esc(th.title)}</strong>
            <span class="badge ${th.status === "resolved" ? "ok" : "warn"}">${th.status === "resolved" ? `已回收(第${th.resolved_turn ?? "?"}轮)` : (th.due_year ? `待收束 · 约${th.due_year}年` : "待收束")}</span>
          </div>
          <div style="font-size:12px;color:var(--text-muted)">
            埋设于第 ${th.planted_turn ?? 0} 轮${(th.related_npcs && th.related_npcs.length) ? ` · 关联角色：${th.related_npcs.map(esc).join("、")}` : ""}${th.note ? ` · ${esc(th.note)}` : ""}
          </div>
        </div>
      `).join("") : "<p style='color:var(--text-muted);font-size:13px;margin:0'>尚未登记结构化伏笔。使用 <code>turn_helper.py threads add</code> 或提交时附 <code>--thread-add</code> 即可持续追踪。</p>"}
    </div>
    <div class="card">
      <h2><span>🎒 重要随身物</span>${s.currency ? `<span class="badge accent">资金：${esc(s.currency)}</span>` : ""}</h2>
      <div class="tag-wall">${(s.inventory || []).map(it => `<span class="tag">${esc(it)}</span>`).join("") || "<span style='color:var(--text-muted)'>空</span>"}</div>
    </div>
    <div class="card">
      <h2>📝 近期剧情摘要</h2>
      <p style="margin:0;line-height:1.8;font-size:14px">${esc(s.recent_summary)}</p>
    </div>
  `;
}

function renderNpcs() {
  const run = getRun();
  const el = document.getElementById("npcsContainer");
  if (!run) return;
  const npcs = run.state.npcs || [];
  if (!npcs.length) {
    el.innerHTML = `<div class="card"><p>当前周目尚未登记核心 NPC 羁绊。</p></div>`;
    return;
  }
  el.innerHTML = `
    <div class="card" style="padding:13px 18px;margin-bottom:18px;font-size:13px;color:var(--text-muted);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
      <span>🔒 <strong>信息差护栏 & 角色百科</strong>：点击任意卡片查看完整声纹。绿色为已知事实，红色为当前尚未得知的秘密。</span>
      <button class="ctrl-btn" onclick="openGlossaryBrowser()">🎭 浏览全 64 位角色百科</button>
    </div>
    <div class="grid-2">
      ${npcs.map(n => `
        <div class="card npc-card" onclick="openCharDrawer('${escJs(n.name)}')">
          <div class="npc-head">
            <div class="npc-name">${esc(n.name)} <small style="font-weight:400;color:var(--text-muted)">${esc(n.age || "")}</small></div>
            <span class="npc-stage">${esc(n.stage || "同行")} · ${esc(n.relation || "")}</span>
          </div>
          ${n.location ? `<div style="font-size:12.5px;color:var(--text-muted);margin-bottom:6px">📍 ${esc(n.location)}</div>` : ""}
          ${(n.knows && n.knows.length) ? `<div class="info-box info-know"><strong>✓ 已知事实：</strong><br/>${n.knows.map(k => `• ${esc(k)}`).join("<br/>")}</div>` : ""}
          ${(n.unaware_of && n.unaware_of.length) ? `<div class="info-box info-blind"><strong>🔒 信息差（未知）：</strong><br/>${n.unaware_of.map(u => `• ${esc(u)}`).join("<br/>")}</div>` : ""}
        </div>
      `).join("")}
    </div>
  `;
}

function renderStats() {
  const run = getRun();
  const el = document.getElementById("statsContainer");
  if (!run) return;
  const chs = run.chapters || [];
  const totalW = run.total_words || 0;
  const avgW = chs.length ? Math.round(totalW / chs.length) : 0;
  const totalHours = (totalW / 30000).toFixed(1);
  const maxW = Math.max(1, ...chs.map(c => c.word_count));

  const castCounts = {};
  chs.forEach(c => (c.cast || []).forEach(n => { castCounts[n] = (castCounts[n] || 0) + 1; }));
  const castRank = Object.entries(castCounts).sort((a, b) => b[1] - a[1]).slice(0, 10);
  const maxCast = Math.max(1, ...(castRank.map(x => x[1])));

  const runBms = state.bookmarks.filter(b => b.runId === run.run_id);
  const rolls = run.rolls || [];

  el.innerHTML = `
    <div class="grid-4">
      <div class="stat-tile"><div class="stat-num">${totalW.toLocaleString()}</div><div class="stat-lbl">累计创作汉字</div></div>
      <div class="stat-tile"><div class="stat-num">${chs.length} 话</div><div class="stat-lbl">均话 ${avgW.toLocaleString()} 字</div></div>
      <div class="stat-tile"><div class="stat-num">${totalHours} 小时</div><div class="stat-lbl">沉浸阅读体量（按500字/分）</div></div>
      <div class="stat-tile"><div class="stat-num">${runBms.length} 条</div><div class="stat-lbl">星标收藏名场面</div></div>
    </div>

    <div class="card">
      <h2><span>📈 每话字数走势（点击柱子直跳该话）</span><span style="font-size:12px;color:var(--text-muted)">标准推荐：8,500 ~ 10,000 字</span></h2>
      <div class="chart-bars">
        ${chs.map((c, idx) => {
          const pct = Math.max(6, Math.round((c.word_count / maxW) * 100));
          return `<div class="chart-col" onclick="switchTab('reader');selectChapter(${idx})" title="第${c.turn}话《${esc(c.title)}》：${c.word_count.toLocaleString()} 字">
            <div class="chart-bar" style="height:${pct}%"></div>
            <div class="chart-lbl">${c.turn}</div>
          </div>`;
        }).join("") || "<p style='color:var(--text-muted)'>暂无章节统计</p>"}
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h2>🎭 本周目角色出场排行榜（点击看声纹）</h2>
        ${castRank.map(([name, cnt]) => `
          <div class="cast-bar-row" onclick="openCharDrawer('${escJs(name)}')">
            <div class="cast-bar-name">${esc(name)}</div>
            <div class="cast-bar-track"><div class="cast-bar-fill" style="width:${Math.round(cnt / maxCast * 100)}%"></div></div>
            <div class="cast-bar-cnt">${cnt} 话</div>
          </div>
        `).join("") || "<p style='color:var(--text-muted)'>暂无出场记录</p>"}
      </div>

      <div class="card">
        <h2>
          <span>⭐ 本周目名场面收藏夹 (${runBms.length})</span>
          <div style="display:flex;gap:6px">
            <button class="ctrl-btn" onclick="exportBookmarksJson()">导出 JSON</button>
            <button class="ctrl-btn" onclick="triggerImportBookmarks()">导入 JSON</button>
          </div>
        </h2>
        ${runBms.map(b => `
          <div class="bm-item" onclick="jumpToBookmark('${escJs(b.runId)}', ${b.chIdx}, ${b.pIdx})">
            <div style="font-size:12px;color:var(--accent);font-weight:700;margin-bottom:4px">第${String(b.turn).padStart(3, "0")}话 · ${esc(b.title)}</div>
            <div style="font-size:13px;line-height:1.55">${esc(b.excerpt)}</div>
          </div>
        `).join("") || "<p style='color:var(--text-muted);font-size:13px'>在「连载阅读」中悬停任意段落，点击左侧 ☆ 即可收藏喜欢的台词或瞬间。</p>"}
      </div>
    </div>

    <div class="card">
      <h2>🎲 历次公开四维检定战绩墙 (${rolls.length})</h2>
      ${rolls.length ? rolls.slice().reverse().map(r => `
        <div class="kv" style="border-bottom:1px dashed var(--border);padding-bottom:6px">
          <div class="kv-k" style="color:${r.success ? "var(--ok)" : "var(--danger)"}">${esc(r.tier)} (${r.margin >= 0 ? "+" : ""}${r.margin})</div>
          <div>
            ${r.turn ? `<span class="badge" style="margin-right:6px">第${r.turn}话</span>` : ""}
            <strong>${esc(r.action)}</strong> — 原骰 ${r.raw_d100}${r.advantage && r.advantage !== "normal" ? `[${r.advantage === "advantage" ? "优势" : "劣势"}]` : ""} (${r.net_mod >= 0 ? "+" : ""}${r.net_mod}) = <strong>${r.total}</strong> vs DC ${r.dc}
            <small style="color:var(--text-muted)">· ${esc(r.timestamp)}</small>
          </div>
        </div>
      `).join("") : "<p style='color:var(--text-muted);font-size:13px'>本周目尚未进行公开 /roll 检定。触发战斗或危局时运行 <code>turn_helper.py roll</code> 后会自动记录于此。</p>"}
    </div>
  `;
}

function renderTimeline() {
  const run = getRun();
  const el = document.getElementById("timelineContainer");
  if (!run) return;
  const curY = Number(run.state.time_location.year || 407);
  const evs = APP_DATA.world_events.filter(e => e.year >= 400);
  const shown = state.showSpoilers ? evs : evs.filter(e => e.year <= curY);
  const hiddenCount = evs.length - shown.length;

  el.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <h2>📜 本周目关键事件日志</h2>
        ${(run.state.event_log || []).map(ev => `
          <div class="tl-item past">
            <div class="tl-dot"></div>
            <div class="tl-year">${esc(ev.when)}</div>
            <div class="tl-desc" style="color:var(--text)">${esc(ev.event)}</div>
          </div>
        `).join("") || "<p>暂无日志</p>"}
      </div>
      <div class="card">
        <h2>
          <span>⏳ 六面世界时钟（当前：甲龙历 ${curY} 年）</span>
          <button class="ctrl-btn" onclick="toggleSpoilers()">${state.showSpoilers ? "🙈 隐藏未来剧透" : `👁️ 解锁未来 ${hiddenCount} 项正史`}</button>
        </h2>
        ${shown.map(e => {
          const cls = e.year < curY ? "past" : (e.year === curY ? "now" : "future");
          return `
            <div class="tl-item ${cls}">
              <div class="tl-dot"></div>
              <div class="tl-year">甲龙历 ${e.year} 年 · ${esc(e.region)} ${e.hitogami_related ? "· ⚠️人神暗线" : ""}</div>
              <div class="tl-title">${esc(e.title)}</div>
              <div class="tl-desc">${esc(e.impact)}</div>
            </div>
          `;
        }).join("")}
      </div>
    </div>
  `;
}

function renderWorldlineTree(runs) {
  const byId = new Map(runs.map(r => [r.run_id, r]));
  const childrenMap = new Map();
  const roots = [];
  runs.forEach(r => {
    const pid = r.state.meta.parent_run_id;
    if (pid && byId.has(pid)) {
      if (!childrenMap.has(pid)) childrenMap.set(pid, []);
      childrenMap.get(pid).push(r);
    } else {
      roots.push(r);
    }
  });

  function renderNode(r, depth = 0) {
    const kids = childrenMap.get(r.run_id) || [];
    const forkNote = r.state.meta.parent_run_id
      ? `<span class="badge warn">↳ 第 ${r.state.meta.forked_from_turn ?? "?"} 轮分叉</span>`
      : `<span class="badge ok">主世界线</span>`;
    return `
      <div>
        <div class="tree-node ${r.run_id === state.runId ? "active" : ""}">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <strong>${r.active ? "★ " : ""}${esc(r.state.protagonist.name)} · ${esc(r.run_id)}</strong>
            ${forkNote}
            <span class="badge accent">${esc(r.state.meta.game_mode)}</span>
            <span style="font-size:12px;color:var(--text-muted)">甲龙历 ${r.state.time_location.year} 年 · ${r.chapters.length} 话 / ${r.total_words.toLocaleString()} 字</span>
          </div>
          <div style="display:flex;gap:6px">
            <button class="ctrl-btn" onclick="switchRun('${escJs(r.run_id)}');switchTab('reader')">📖 阅读</button>
            <button class="ctrl-btn" onclick="copyCmd('/load ${escJs(r.run_id)}')">📋 读档</button>
          </div>
        </div>
        ${kids.length ? `<div class="tree-branch">${kids.map(k => renderNode(k, depth + 1)).join("")}</div>` : ""}
      </div>
    `;
  }

  return `<div class="worldline-tree">${roots.map(r => renderNode(r, 0)).join("")}</div>`;
}

function renderRuns() {
  const el = document.getElementById("runsContainer");
  const quickCmds = [
    "/canon", "/status", "/runs", "/save", "/roll", "/recall ",
    "python scripts/turn_helper.py start --list-presets",
    "python scripts/turn_helper.py stats",
    "python scripts/turn_helper.py diff",
    "python scripts/turn_helper.py lint --all",
    "python scripts/turn_helper.py threads",
    "python scripts/turn_helper.py doctor --fix",
    "python scripts/turn_helper.py export --format md",
    "python scripts/turn_helper.py fork my_if_branch --mode free",
  ];
  el.innerHTML = `
    <div class="card">
      <h2><span>🌳 平行世界线族谱树（共 ${APP_DATA.runs.length} 条世界线）</span><span style="font-size:12px;color:var(--text-muted)">清晰展示主线与 IF 分叉血缘</span></h2>
      ${renderWorldlineTree(APP_DATA.runs)}
    </div>
    <div class="card">
      <h2><span>📥 电子书导出 & 快捷指令面板</span><span style="font-size:12px;color:var(--text-muted)">点击指令一键复制，粘贴回聊天框或终端即可执行</span></h2>
      <div class="tag-wall" style="margin-bottom:12px">
        <button class="ctrl-btn" onclick="exportBook('txt')">📥 导出当前周目整本 TXT</button>
        <button class="ctrl-btn" onclick="exportBook('md')">📥 导出当前周目整本 Markdown</button>
      </div>
      <div class="tag-wall">
        ${quickCmds.map(c => `<button class="ctrl-btn" onclick="copyCmd('${escJs(c)}')">📋 ${esc(c)}</button>`).join("")}
      </div>
    </div>
    <div class="grid-2">
      ${APP_DATA.runs.map(r => `
        <div class="card" style="${r.run_id === state.runId ? "border-color:var(--accent)" : ""}">
          <h2>
            <span>${r.active ? "★ " : ""}${esc(r.state.protagonist.name)} · ${esc(r.run_id)}</span>
            <span class="badge accent">${esc(r.state.meta.game_mode)}</span>
          </h2>
          ${r.state.meta.parent_run_id ? `<div class="kv"><div class="kv-k">分支来源</div><div>自 <code>${esc(r.state.meta.parent_run_id)}</code> 第 ${r.state.meta.forked_from_turn} 轮分叉</div></div>` : ""}
          <div class="kv"><div class="kv-k">当前纪年</div><div>甲龙历 ${r.state.time_location.year} 年（${r.state.protagonist.age} 岁）</div></div>
          <div class="kv"><div class="kv-k">连载规模</div><div>${r.chapters.length} 话 · 累计 <strong>${r.total_words.toLocaleString()}</strong> 汉字</div></div>
          <div class="kv"><div class="kv-k">世界线</div><div>${esc(r.state.canon.node_desc)}</div></div>
          <div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap">
            <button class="ctrl-btn" onclick="switchRun('${escJs(r.run_id)}');switchTab('reader')">📖 切换阅读</button>
            <button class="ctrl-btn" onclick="copyCmd('/load ${escJs(r.run_id)}')">📋 复制读档指令</button>
          </div>
        </div>
      `).join("")}
    </div>
  `;
}

function switchTab(tab) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + tab));
}

function selectChapter(idx, opts = {}) {
  const run = getRun();
  if (!run || !run.chapters.length) return;
  state.chapterIdx = Math.max(0, Math.min(run.chapters.length - 1, idx));
  renderChapterList();
  renderChapterBody(opts);
}

function switchRun(rid) {
  state.runId = rid;
  localStorage.setItem("mt_last_run", rid);
  const savedIdx = Number(localStorage.getItem("mt_ch_" + rid));
  const run = getRun();
  state.chapterIdx = Number.isFinite(savedIdx) && savedIdx >= 0 && run && savedIdx < run.chapters.length
    ? savedIdx
    : Math.max(0, (run ? run.chapters.length - 1 : 0));
  renderAll();
}

function toggleSpoilers() {
  state.showSpoilers = !state.showSpoilers;
  renderTimeline();
}

function updateProgress() {
  const sc = document.getElementById("readerScroll");
  const max = sc.scrollHeight - sc.clientHeight;
  const pct = max > 0 ? Math.min(100, (sc.scrollTop / max) * 100) : 100;
  document.getElementById("progressFill").style.width = pct + "%";
  const run = getRun();
  const ch = run && run.chapters[state.chapterIdx];
  if (run && ch) {
    localStorage.setItem(`mt_scroll_${run.run_id}_${ch.turn}`, String(Math.round(sc.scrollTop)));
  }
}

function renderAll() {
  const run = getRun();
  if (run) {
    document.getElementById("subtitle").textContent =
      `${run.state.protagonist.name}线 · 甲龙历 ${run.state.time_location.year} 年 · ${run.chapters.length} 话 / ${run.total_words.toLocaleString()} 字`;
  }
  renderRunSelector();
  renderChapterList();
  renderChapterBody();
  renderStatus();
  renderNpcs();
  renderStats();
  renderTimeline();
  renderRuns();
}

document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.getElementById("runSelect").addEventListener("change", e => switchRun(e.target.value));
document.getElementById("glossaryBtn").addEventListener("click", () => openGlossaryBrowser());
document.getElementById("helpBtn").addEventListener("click", toggleHelp);
document.getElementById("themeSelect").addEventListener("change", e => { state.theme = e.target.value; applyPrefs(); });
document.getElementById("widthSelect").addEventListener("change", e => { state.readerWidth = e.target.value; applyPrefs(); });
document.getElementById("fontMinus").addEventListener("click", () => { state.fontSize = Math.max(14, state.fontSize - 1); applyPrefs(); });
document.getElementById("fontPlus").addEventListener("click", () => { state.fontSize = Math.min(24, state.fontSize + 1); applyPrefs(); });
document.getElementById("toggleSideBtn").addEventListener("click", () => document.getElementById("sidebar").classList.toggle("collapsed"));
document.getElementById("zenBtn").addEventListener("click", toggleZen);

const onSearchDebounced = debounce(val => {
  state.searchQuery = val;
  renderChapterList();
  renderChapterBody({ preserveScroll: true });
}, 160);
document.getElementById("searchInput").addEventListener("input", e => onSearchDebounced(e.target.value));
document.getElementById("readerScroll").addEventListener("scroll", updateProgress);

document.getElementById("bmImportFile").addEventListener("change", e => {
  const file = e.target.files && e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      const imported = JSON.parse(String(reader.result || "[]"));
      if (!Array.isArray(imported)) throw new Error("格式须为数组");
      const seen = new Set(state.bookmarks.map(b => `${b.runId}:${b.turn}:${b.pIdx}`));
      let added = 0;
      imported.forEach(item => {
        if (!item || !item.runId || item.pIdx === undefined) return;
        const k = `${item.runId}:${item.turn}:${item.pIdx}`;
        if (!seen.has(k)) {
          seen.add(k);
          state.bookmarks.push(item);
          added += 1;
        }
      });
      persistBookmarks();
      renderChapterBody({ preserveScroll: true });
      renderStats();
      showToast(`成功合并导入 ${added} 条收藏`);
    } catch (err) {
      showToast("导入失败：JSON 格式无效");
    }
    e.target.value = "";
  };
  reader.readAsText(file, "utf-8");
});

document.addEventListener("keydown", e => {
  if (document.activeElement && (document.activeElement.tagName === "INPUT" || document.activeElement.tagName === "SELECT")) {
    if (e.key === "Escape") document.activeElement.blur();
    return;
  }
  if (e.key === "?") { e.preventDefault(); toggleHelp(); return; }
  if (e.key === "/") {
    e.preventDefault();
    switchTab("reader");
    document.getElementById("sidebar").classList.remove("collapsed");
    document.getElementById("searchInput").focus();
    return;
  }
  if (e.key === "Escape") { closeHelp(); closeDrawer(); if (document.body.classList.contains("zen")) toggleZen(); return; }
  if (e.key === "f" || e.key === "F") { toggleZen(); return; }
  if (!document.getElementById("view-reader").classList.contains("active")) return;
  const run = getRun();
  if (!run) return;
  if (e.key === "ArrowLeft" && state.chapterIdx > 0) selectChapter(state.chapterIdx - 1);
  if (e.key === "ArrowRight" && state.chapterIdx < run.chapters.length - 1) selectChapter(state.chapterIdx + 1);
});

applyPrefs();
switchRun(state.runId);
