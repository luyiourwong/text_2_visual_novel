/* 素材頁：圖片素材清單與出圖、外觀（AI 草擬後由你確認）、畫風設定。#/book/<id>/assets */
"use strict";

// 進行中的任務追蹤器：換分頁或離開這一頁時一起收掉，遲到的回呼才不會改到已卸下的節點。
const assetTrackers = new Set();

function closeAssetTrackers() {
  for (const item of assetTrackers) item.close();
  assetTrackers.clear();
}

FE.PAGES["book/:id/assets"] = async (ctx) => {
  const bookId = ctx.params.id;
  const rest = ctx.args;
  closeAssetTrackers();
  ctx.signal.addEventListener("abort", closeAssetTrackers, { once: true });
  ctx.crumbs([{ label: "書架", href: "#/" }, { label: bookId, href: `#/book/${bookId}` }, { label: "素材" }]);
  const TAB_KEY = "assets_tab";
  let tab = (rest && rest[0]) || FE.store.get(TAB_KEY, "look") || "look";
  if (!["list", "look", "cg", "style"].includes(tab)) tab = "look";
  const base = `/api/books/${bookId}/art`;
  const STATUS = { planned: ["待出圖", ""], generated: ["已出圖，待挑選", "info"], selected: ["已挑選", "info"], processed: ["已處理", "ok"], final: ["定稿", "ok"] };
  const KIND = { bg: "背景", sprite: "立繪", headshot: "頭像", cg: "CG" };
  const FLAT = (kind) => kind === "bg" || kind === "cg";   // 16:9 全畫面圖（背景、CG）
  const body = h("div");
  const tabs = h("div", { class: "tabs" });

  function drawTabs() {
    tabs.replaceChildren(...[["look", "外觀"], ["list", "素材清單"], ["cg", "CG"], ["style", "畫風（這本書）"]].map(([k, label]) =>
      h("div", { class: tabClass(k === tab), onclick: () => { tab = k; FE.store.set(TAB_KEY, k); drawTabs(); show(); } }, label)));
  }
  async function show() {
    closeAssetTrackers();
    body.replaceChildren(h("div", { class: "muted" }, "載入中…"));
    try {
      body.replaceChildren(await (tab === "list" ? listPane() : tab === "look" ? lookPane() : tab === "cg" ? cgPane() : stylePane()));
    } catch (error) { body.replaceChildren(h("div", { class: "card bad" }, error.message)); }
  }
  const imgUrl = (path) => `${base}/file?path=${encodeURIComponent(path)}`;

  /* ---------------------------------------------------------------- 素材清單 */
  async function listPane() {
    const data = await api(`${base}/assets`, { signal: ctx.signal });
    const style = await api(`${base}/style`, { signal: ctx.signal });
    const wrap = h("div");
    const progress = h("div", { class: "card", hidden: true });
    let kindFilter = "", statusFilter = "";

    async function startJob(payload) {
      try {
        const job = await api(`${base}/generate`, { body: payload });
        Panel.attach(job.id);
        watch(job.id);
      } catch (error) { fail(error); }
    }
    function watch(jobId) {
      progress.hidden = false;
      let tracker = null;
      const paint = (job) => {
        const running = !job.gone && (job.status === "running" || job.status === "queued");
        const done = job.progress ? job.progress.done : 0;
        const total = job.progress ? job.progress.total : 0;
        const percent = total ? Math.round((100 * done) / total) : (running ? 0 : 100);
        progress.replaceChildren(
          h("div", { class: "row" }, h("strong", {}, running ? "出圖中" : { done: "出圖完成", stopped: "已停止", error: "結束（有錯誤）" }[job.status] || "結束（有錯誤）"), h("span", { class: "grow" }),
            running ? h("button", { class: "sm", onclick: () => { if (tracker) tracker.stop().catch(fail); } }, "■ 停止") : ""),
          h("div", { class: "bar" }, h("i", { style: `width:${percent}%` })),
          h("div", { class: "small" }, running ? job.note || "準備中…" : ""),
          !running && job.result ? h("div", { class: "small" }, `新出圖 ${(job.result.generated || []).length} 項，沒變動 ${(job.result.skipped || []).length} 項` + (Object.keys(job.result.failed || {}).length ? `，失敗 ${Object.keys(job.result.failed).length} 項（看右側面板的紀錄）` : "")) : "");
      };
      closeAssetTrackers();
      tracker = FE.jobs.watch(jobId, { base: "/api/fe-jobs", onupdate: paint, onend: (job) => {
        assetTrackers.delete(tracker);
        paint(job);
        show();
      } });
      assetTrackers.add(tracker);
    }
    async function pick(asset, name) {
      try { await api(`${base}/select`, { body: { asset_id: asset.asset_id, name } }); toast(`${asset.asset_id} 已挑選並處理`); show(); } catch (error) { fail(error); }
    }
    async function setStatus(asset, status) {
      let license = asset.license || "";
      if (status === "final") {
        license = await ask("定稿前請填授權／來源說明（例如：AI 生成，自用）", license || "AI 生成（Anima），自用");
        if (!license) return;
      }
      try { await api(`${base}/status`, { body: { asset_id: asset.asset_id, status, license } }); show(); } catch (error) { fail(error); }
    }

    async function bulkStatus(ids, status, license) {
      let failed = 0;
      for (const id of ids) {
        try { await api(`${base}/status`, { body: { asset_id: id, status, license } }); } catch (error) { failed += 1; }
      }
      toast(failed ? `完成，但有 ${failed} 項失敗` : `已更新 ${ids.length} 項`);
      show();
    }
    async function bulkFinalize() {
      const ids = data.assets.filter((a) => a.status === "processed").map((a) => a.asset_id);
      if (!ids.length) return;
      const license = await ask(`一次定稿 ${ids.length} 項已挑選好的素材。請填授權／來源說明`, "AI 生成（Anima），自用");
      if (license) bulkStatus(ids, "final", license);
    }
    async function bulkUnfinalize() {
      const ids = data.assets.filter((a) => a.status === "final").map((a) => a.asset_id);
      if (ids.length && (await FE.confirm(`把 ${ids.length} 項已定稿的素材全部退回「已處理」？`, { danger: true, ok: "退回" }))) bulkStatus(ids, "processed", undefined);
    }
    async function removeSelected(asset, picked) {
      const names = Array.from(picked);
      if (!names.length) return;
      if (!(await FE.confirm(`確定刪除 ${names.length} 張候選圖？不能復原。`, { danger: true, ok: "刪除" }))) return;
      try {
        const r = await api(`${base}/candidates/delete`, { body: { asset_id: asset.asset_id, names } });
        const deleted = (r.deleted || []).length;
        let message = `已刪除 ${deleted} 張`;
        if ((r.protected || []).length) message += "（已選中的不能刪，請先改選別張）";
        toast(message);
        show();
      } catch (error) { fail(error); }
    }

    function card(asset) {
      const [label, kind] = STATUS[asset.status] || [asset.status, ""];
      const done = ["processed", "final"].includes(asset.status) && asset.file;
      const picked = new Set();
      const entries = [];
      const deleteButton = h("button", { class: "sm", disabled: true, onclick: () => removeSelected(asset, picked) }, "刪除所選（0）");
      const refreshDelete = () => {
        deleteButton.textContent = `刪除所選（${picked.size}）`;
        deleteButton.disabled = picked.size === 0;
      };
      const cands = asset.candidates.map((c) => {
        const box = h("input", { type: "checkbox", disabled: !!c.selected });
        entries.push({ name: c.name, box, locked: !!c.selected });
        box.addEventListener("change", () => {
          if (box.checked) picked.add(c.name);
          else picked.delete(c.name);
          refreshDelete();
        });
        return h("div", { class: "cand" },
          h("img", { src: imgUrl(c.file), loading: "lazy", title: `種子 ${c.seed ?? ""}`, onclick: () => window.open(imgUrl(c.file), "_blank"), style: "width:100%;display:block;border-radius:6px;cursor:zoom-in" }),
          h("div", { class: "row", style: "margin-top:4px;align-items:center" },
            box,
            c.selected ? badge("已選", "ok") : "",
            h("span", { class: "grow" }),
            h("button", { class: "sm", onclick: () => pick(asset, c.name) }, "選這張")));
      });
      function selectAll() {
        for (const entry of entries) {
          if (entry.locked) continue;
          entry.box.checked = true;
          picked.add(entry.name);
        }
        refreshDelete();
      }
      function selectNone() {
        for (const entry of entries) {
          entry.box.checked = false;
          picked.delete(entry.name);
        }
        refreshDelete();
      }
      const toolbar = cands.length ? h("div", { class: "row", style: "margin-top:8px" },
        h("button", { class: "ghost sm", onclick: selectAll }, "全選"),
        h("button", { class: "ghost sm", onclick: selectNone }, "全不選"),
        deleteButton) : "";
      return h("div", { class: "card" },
        h("div", { class: "row" }, h("strong", {}, Object.values(asset.names || {})[0] || asset.asset_id), h("code", { class: "small" }, asset.asset_id), badge(KIND[asset.kind] || asset.kind), badge(label, kind),
          h("span", { class: "muted small" }, !FLAT(asset.kind) && !(asset.used_in || []).length ? "角色固定項目" : `${(asset.used_in || []).length} 個場景用到`), h("span", { class: "grow" }),
          h("button", { class: "sm", onclick: () => startJob({ only: [asset.asset_id], regenerate: asset.candidates.length > 0 }) }, asset.candidates.length ? "再出一批" : "出圖"),
          asset.status === "processed" ? h("button", { class: "ghost sm", onclick: () => setStatus(asset, "final") }, "標為定稿") : "",
          asset.status === "final" ? h("button", { class: "ghost sm", onclick: () => setStatus(asset, "processed") }, "取消定稿") : ""),
        done ? h("div", { style: "margin:8px 0;max-width:" + (FLAT(asset.kind) ? "480px" : "200px") }, h("img", { src: imgUrl(asset.file) + `&t=${Date.now()}`, style: "width:100%;border-radius:6px;background:repeating-conic-gradient(#ccc 0 25%,#eee 0 50%) 50%/16px 16px" })) : "",
        asset.prompt_en ? h("details", { class: "small" }, h("summary", { class: "muted" }, "提示詞"), h("pre", { class: "log" }, asset.prompt_en + (asset.negative_prompt ? "\n\n負面：" + asset.negative_prompt : ""))) : "",
        toolbar,
        cands.length ? h("div", { style: "display:grid;grid-template-columns:repeat(auto-fill,minmax(" + (FLAT(asset.kind) ? "220px" : "130px") + ",1fr));gap:10px;margin-top:8px" }, cands) : "");
    }
    const SEL_KEY = `assets_sel_${bookId}`;
    let selectedId = FE.store.get(SEL_KEY, "") || "";
    const leftList = h("div", { class: "md-list" });
    const rightDetail = h("div", { class: "md-detail" });
    const list = h("div", { class: "master-detail" }, leftList, rightDetail);

    function draw() {
      const shown = data.assets.filter((a) => (!kindFilter || a.kind === kindFilter) && (!statusFilter || a.status === statusFilter));
      if (!shown.length) {
        leftList.replaceChildren(h("div", { class: "small muted", style: "padding:10px" }, "沒有符合的素材。"));
        rightDetail.replaceChildren(h("div", { class: "card muted" }, "沒有符合篩選條件的素材。"));
        return;
      }
      if (!shown.some((a) => a.asset_id === selectedId)) {
        selectedId = shown[0].asset_id;
      }
      const items = [];
      let currentGroup = null;
      for (const asset of shown) {
        const groupName = asset.kind === "bg" ? "背景" : asset.char_id ? `角色：${asset.char_id}` : (KIND[asset.kind] || asset.kind);
        if (groupName !== currentGroup) {
          items.push(h("div", { class: "small muted", style: "padding:6px 8px 2px;font-weight:600;border-top:1px solid var(--line);margin-top:4px" }, groupName));
          currentGroup = groupName;
        }
        const [sLabel, sKind] = STATUS[asset.status] || [asset.status, ""];
        const active = asset.asset_id === selectedId;
        items.push(h("div", {
          class: "md-item" + (active ? " active" : ""),
          onclick: () => { selectedId = asset.asset_id; FE.store.set(SEL_KEY, selectedId); draw(); },
        },
          h("div", { class: "row", style: "gap:4px;justify-content:space-between" },
            h("strong", { class: "small" }, Object.values(asset.names || {})[0] || asset.asset_id),
            badge(sLabel, sKind)),
          h("div", { class: "small muted" }, `${asset.asset_id}${(asset.candidates || []).length ? ` · ${asset.candidates.length} 張` : ""}`)));
      }
      leftList.replaceChildren(...items);

      const idx = shown.findIndex((a) => a.asset_id === selectedId);
      const chosen = shown[idx >= 0 ? idx : 0];
      const goIdx = (next) => {
        if (next < 0 || next >= shown.length) return;
        selectedId = shown[next].asset_id;
        FE.store.set(SEL_KEY, selectedId);
        draw();
      };
      const nextNeedPick = () => {
        for (let step = 1; step <= shown.length; step++) {
          const cand = shown[(idx + step) % shown.length];
          if (cand.status === "generated" || (cand.status === "planned" && (cand.candidates || []).length > 0)) {
            selectedId = cand.asset_id;
            FE.store.set(SEL_KEY, selectedId);
            draw();
            return;
          }
        }
        toast("目前篩選裡沒有「待挑圖」的項目", "ok");
      };
      const navBar = h("div", { class: "card row", style: "padding:8px 12px;margin-bottom:10px;align-items:center" },
        h("button", { class: "sm", disabled: idx <= 0, onclick: () => goIdx(idx - 1) }, "← 上一項"),
        h("button", { class: "sm", disabled: idx >= shown.length - 1, onclick: () => goIdx(idx + 1) }, "下一項 →"),
        h("button", { class: "sm primary", onclick: nextNeedPick }, "下一個待挑 →"),
        h("span", { class: "grow" }),
        h("span", { class: "small muted" }, `第 ${idx + 1} / ${shown.length} 項`));
      rightDetail.replaceChildren(navBar, card(chosen));
    }
    if (!data.ready) {
      wrap.append(h("div", { class: "card" }, h("p", {}, "還沒有素材清單。先標註好章節，再按下面的按鈕，系統會掃描場景列出需要的背景與立繪。"),
        h("button", { onclick: async () => { try { await api(`${base}/refresh`, { method: "POST", body: {} }); show(); } catch (e) { fail(e); } } }, "掃描場景建立清單")));
      return wrap;
    }
    const plannedIds = data.assets.filter((a) => a.status === "planned").map((a) => a.asset_id);
    const processedCount = data.assets.filter((a) => a.status === "processed").length;
    const finalCount = data.assets.filter((a) => a.status === "final").length;
    const counts = Object.entries(data.counts).map(([k, v]) => badge(`${(STATUS[k] || [k])[0]} ${v}`, (STATUS[k] || [])[1]));
    const onlyCover = data.assets.length > 0 && data.assets.every((a) => a.kind === "cover");
    const noScenesHint = onlyCover
      ? h("div", { class: "card small", style: "border-left:3px solid var(--warn)" },
          "目前素材清單只有封面（尚無背景或立繪），因為這本書還沒執行視覺小說（VN）的「AI 標註」。請先到 ",
          h("a", { href: `#/book/${encodeURIComponent(bookId)}` }, "視覺小說 → 章節與校對"),
          " 執行 AI 標註，再回來按「重新掃描場景」。")
      : "";
    wrap.append(
      noScenesHint,
      h("div", { class: "card" },
        h("div", { class: "row" }, h("strong", {}, `圖片素材 ${data.assets.length} 項`), ...counts, h("span", { class: "grow" }),
          h("button", { class: "ghost sm", onclick: async () => { try { await api(`${base}/refresh`, { method: "POST", body: {} }); toast("已重新掃描"); show(); } catch (e) { fail(e); } } }, "重新掃描場景"),
          h("button", { onclick: () => startJob({}) }, `把待出圖的全部出圖（每項 ${style.candidates} 張）`)),
        h("div", { class: "row", style: "margin-top:8px" },
          h("button", { class: "sm", disabled: !plannedIds.length, title: "只處理還沒出過圖的項目，每項只出 1 張", onclick: () => startJob({ only: plannedIds, candidates: 1 }) }, `未出圖的全部各出 1 張（${plannedIds.length}）`),
          h("button", { class: "sm", disabled: !processedCount, title: "把所有「已處理」的素材一次標為定稿", onclick: bulkFinalize }, `一括定稿（${processedCount}）`),
          h("button", { class: "ghost sm", disabled: !finalCount, title: "把所有「已定稿」的素材退回「已處理」", onclick: bulkUnfinalize }, `全部退回定稿前（${finalCount}）`)),
        h("div", { class: "small muted", style: "margin-top:6px" }, "出圖前建議先到「外觀」分頁確認地點與角色的描述，否則圖會很泛。出圖可隨時按停止，下次會接著做。需要先開著 ComfyUI。"),
        h("div", { class: "row", style: "margin-top:8px" }, "篩選：", select([["", "全部種類"], ["bg", "背景"], ["sprite", "立繪"], ["headshot", "頭像"], ["cg", "CG"]], "", (v) => { kindFilter = v; draw(); }),
          select([["", "全部狀態"], ...Object.entries(STATUS).map(([k, v]) => [k, v[0]])], "", (v) => { statusFilter = v; draw(); }))),
      progress, list);
    draw();
    const active = (await api(`/api/books/${bookId}/jobs/active`, { signal: ctx.signal })).job;
    if (active && active.kind === "art" && active.status === "running") watch(active.id);
    return wrap;
  }

  /* ---------------------------------------------------------------- 外觀 */
  async function lookPane() {
    const data = await api(`${base}/appearance`, { signal: ctx.signal });
    const wrap = h("div");
    wrap.append(h("div", { class: "card small muted" }, "每個地點和角色要有「外觀」才畫得準：先按「AI 草擬」（會參考設定卡的「外在」和小說裡的描寫段落），你改到滿意再按「確認」。標籤用英文 Danbooru 標籤，描述用英文短句。沒有依據的地方 AI 會在備註提醒，請自己補。"));

    /* 地點出圖：先把目前的標籤與描述存成已確認，再替這個地點的背景（每個時段一項）出候選圖。 */
    function locationGen(item, getFields, showState) {
      const ids = (item.assets || []).map((a) => a.asset_id);
      const count = h("input", { type: "number", min: 1, max: 8, value: 2, style: "width:56px" });
      const line = h("div", { class: "small muted", style: "margin-top:6px" });
      const button = h("button", { class: "sm" }, "出圖");
      const status = (item.assets || []).map((a) => `${a.time ? a.time + "：" : ""}${a.in_manifest ? `${(STATUS[a.status] || [a.status])[0]}${a.candidates ? `，${a.candidates} 張候選` : ""}` : "尚未加入素材清單"}`).join("；");
      line.textContent = ids.length ? `背景素材：${status}` : "這個地點還沒有背景素材（先按「掃描場景建立清單」）";
      const watch = (jobId) => {
        const paint = (job) => {
          if (job.gone) { button.disabled = false; line.textContent = "出圖結束（找不到任務）"; return; }
          if (job.status === "running" || job.status === "queued") {
            line.textContent = job.note ? `出圖中：${job.note}` : "出圖準備中…";
            return;
          }
          button.disabled = false;
          const failed = Object.keys((job.result && job.result.failed) || {}).length;
          line.textContent = job.status === "done" ? `出圖完成${failed ? `，但有 ${failed} 項失敗（看右側面板）` : ""}，到「素材清單」挑選候選圖` : `出圖結束（${job.status}）`;
        };
        closeAssetTrackers();
        const tracker = FE.jobs.watch(jobId, { base: "/api/fe-jobs", onupdate: paint, onend: (job) => {
          assetTrackers.delete(tracker);
          paint(job);
          if (job.status === "done") toast(`${item.label} 出圖完成，到「素材清單」挑選`);
        } });
        assetTrackers.add(tracker);
      };
      button.addEventListener("click", async () => {
        if (!ids.length) return toast("還沒有背景素材，先到「素材清單」按「掃描場景建立清單」");
        button.disabled = true;
        try {
          const fields = getFields();
          await api(`${base}/appearance/location/${item.id}`, { method: "PUT", body: { ...fields, confirmed: !!(fields.tags || fields.description) } });
          showState(!!(fields.tags || fields.description));
          await api(`${base}/refresh`, { method: "POST", body: {} });
          const job = await api(`${base}/generate`, { body: { only: ids, candidates: Math.max(1, Math.min(8, Number(count.value) || 1)), regenerate: true } });
          Panel.attach(job.id);
          line.textContent = "出圖準備中…";
          watch(job.id);
        } catch (error) { button.disabled = false; fail(error); }
      });
      return h("div", {}, h("div", { class: "row", style: "margin-top:8px;align-items:center;gap:8px" }, h("strong", { class: "small" }, "出圖"), h("span", { class: "small muted" }, "每項張數"), count, button), line);
    }

    function row(kind, item) {
      const art = item.art || {};
      const tags = h("input", { value: art.tags || "", placeholder: "英文標籤，逗號分隔，例如 1girl, short brown hair, apron", style: "width:100%" });
      const desc = h("textarea", { rows: 2, placeholder: "英文描述 2–3 句" }, art.description || "");
      const notes = h("div", { class: "small muted" }, art.notes || "");
      const evidence = h("details", { class: "small", hidden: true });
      const state = h("span", {});
      const showState = (confirmed) => state.replaceChildren(badge(confirmed ? "已確認" : "未確認", confirmed ? "ok" : "warn"));
      showState(!!art.confirmed);
      const save = async (confirmed) => {
        try { await api(`${base}/appearance/${kind}/${item.id}`, { method: "PUT", body: { tags: tags.value, description: desc.value, notes: notes.textContent, confirmed } }); showState(confirmed); toast(confirmed ? `已確認 ${item.label}` : `已存草稿 ${item.label}`); } catch (error) { fail(error); }
      };
      const draft = h("button", { class: "sm", onclick: async (e) => {
        const btn = e.target; btn.disabled = true; btn.textContent = "AI 草擬中…";
        try {
          const body = {}; const ex = Executors.value(); if (ex) body.executor = ex;
          const r = await api(`${base}/appearance/${kind}/${item.id}/draft`, { body });
          tags.value = r.tags; desc.value = r.description; notes.textContent = r.notes || "";
          showState(false);
          if (r.evidence && r.evidence.length) { evidence.hidden = false; evidence.replaceChildren(h("summary", { class: "muted" }, `AI 參考的小說段落（${r.evidence.length}）`), ...r.evidence.map((x) => h("div", {}, `[${x.chapter_id} ¶${x.para_no}] ${x.text}`))); }
          toast("草稿好了，請檢查後按「確認」");
        } catch (error) { fail(error); } finally { btn.disabled = false; btn.textContent = "AI 草擬"; }
      } }, "AI 草擬");
      return h("div", { class: "card" },
        h("div", { class: "row" }, h("strong", {}, item.label), h("code", { class: "small" }, item.id), state, h("span", { class: "muted small" }, kind === "location" ? `${item.scenes} 個場景` : ""), h("span", { class: "grow" }), draft,
          h("button", { class: "ghost sm", onclick: () => save(false) }, "存草稿"), h("button", { class: "sm", onclick: () => save(true) }, "確認")),
        item.card_text ? h("details", { class: "small" }, h("summary", { class: "muted" }, "設定卡「外在」"), h("div", {}, item.card_text)) : "",
        h("div", { style: "margin-top:6px" }, tags), h("div", { style: "margin-top:6px" }, desc), notes, evidence,
        kind === "location" ? locationGen(item, () => ({ tags: tags.value, description: desc.value, notes: notes.textContent }), showState) : "");
    }
    // 角色改用外型卡流程（頭像／立繪、wildcard、畫風庫，見 page_appearance.js）；地點維持原本的標籤＋描述
    wrap.textContent = "";
    wrap.append(h("div", { class: "card small muted" }, "角色：用外型卡（頭像＋立繪）出圖。地點：先「AI 草擬」，改到滿意再按「確認」。標籤用英文 Danbooru 標籤，描述用英文短句。"));
    wrap.append(await AppearanceCards.render(bookId));
    wrap.append(h("h2", {}, `地點（${data.locations.length}）`), ...data.locations.map((x) => row("location", x)));
    if (!data.locations.length && !data.characters.length) wrap.append(h("div", { class: "card muted" }, "還沒有標註好的場景或角色。"));
    return wrap;
  }

  /* ---------------------------------------------------------------- 畫風（這本書） */
  async function stylePane() {
    const s = await api(`${base}/style`, { signal: ctx.signal });
    // 出圖 profile 的正本在「設定 → ComfyUI（出圖）」；這一頁只挑「這本書用哪一組」＋畫風。
    const settings = await FE.api("/api/settings", { signal: ctx.signal }).catch(() => ({}));
    const profiles = Object.keys(((settings.comfyui || {}).profiles) || {});
    const field = (key, label, hint, big, tcOpts) => {
      const el = big ? h("textarea", { rows: 2 }, s[key] || "") : h("input", { value: s[key] ?? "", style: "width:100%" });
      if (tcOpts && window.attachTagComplete) window.attachTagComplete(el, tcOpts === true ? {} : tcOpts);
      return { key, el, row: h("div", { style: "margin-bottom:10px" }, h("div", {}, h("strong", {}, label), h("span", { class: "muted small" }, "　" + hint)), el) };
    };
    const profMap = ((settings.comfyui || {}).profiles) || {};
    const profileSelect = h("select", { id: "art_comfy_profile", style: "width:100%" },
      [["", "（不指定：跟隨設定頁的預設 profile）"]].concat(profiles.map((name) => {
        const k = ((profMap[name] || {}).kind || "anima").toLowerCase();
        return [name, `${name}（${k === "moss" ? "MOSS-Image" : "Anima"}）`];
      }))
        .map(([value, label]) => h("option", { value, selected: String(s.profile || "") === value }, label)));
    // 「目前實際生效」：後端用同一支 describe_profile() 算，畫面上看得出選了有沒有作用。
    const info = s.resolved || null;
    const nowLine = !info ? "" : h("div", { class: "small", style: "margin-top:4px" },
      info.source === "missing"
        ? h("span", { style: "color:var(--bad)" }, "✖ 設定頁沒有 profile「" + info.profile + "」：出圖會失敗，請到設定頁新增或改選。")
        : h("span", { class: "muted" },
          "目前實際生效：" + (info.source === "profile"
            ? "profile「" + info.profile + "」" + (info.inherited ? "（跟隨設定頁的預設）" : "（這本書指定）")
            : "相容路徑（沒有 profile）")
          + "　模型 " + (info.kind === "moss" ? "MOSS-Image" : "Anima")
          + "　unet " + (info.models.unet || "（自動挑）")
          + "　clip " + (info.models.clip || "（自動挑）")
          + "　vae " + (info.models.vae || "（自動挑）")
          + "　preset " + (info.preset ? info.preset + " " + (info.preset_steps || "?") + " 步" : "（workflow 內建）")
          + (info.message ? "　⚠ " + info.message : "")));
    // 設定頁「依素材類型」另外指定的組（蓋過上面這本書的選擇）
    const KIND_NAMES = { bg: "背景", headshot: "頭像", sprite: "立繪", cg: "CG" };
    const byKind = s.resolved_by_kind || {};
    const kindLines = Object.keys(byKind).map((k) => {
      const r = byKind[k] || {};
      return h("div", { class: "small", style: "margin-top:2px" },
        r.source === "missing"
          ? h("span", { style: "color:var(--bad)" }, "✖ " + (KIND_NAMES[k] || k) + "：設定頁沒有 profile「" + r.profile + "」")
          : h("span", { class: "muted" }, (KIND_NAMES[k] || k) + "：改用 profile「" + r.profile + "」（設定頁依素材類型指定）"
            + "　unet " + ((r.models || {}).unet || "（自動挑）")
            + "　preset " + (r.preset ? r.preset + " " + (r.preset_steps || "?") + " 步" : "（workflow 內建）")
            + (r.transparent ? "　輸出透明背景" : "")
            + (r.message ? "　⚠ " + r.message : "")));
    });
    const profileRow = h("div", { style: "margin-bottom:10px" },
      h("div", {}, h("strong", {}, "出圖 profile"), h("span", { class: "muted small" }, "　這本書用哪一組模型；模型檔與 ComfyUI 位址在「設定 → ComfyUI（出圖）」")),
      profileSelect,
      nowLine,
      ...kindLines,
      profiles.length ? "" : h("div", { class: "muted small", style: "margin-top:4px" },
        "設定頁還沒有任何 profile：先到「設定 → ComfyUI（出圖）」新增（或沿用內建預設）。"));
    const fields = [
      field("quality", "品質標籤", "預設 masterpiece, best quality, score_7", false, true),
      field("artist", "畫師／畫風標籤", "留空＝所選 profile 的預設風格；輸入英文或中文畫師名會自動補 @", false, { mode: "artist" }),
      field("extra", "全部圖共用的標籤", "例如 watercolor, soft colors", false, true),
      field("negative", "負面提示詞", "預設已含 worst quality, watermark 等", false, true),
      field("candidates", "每項出幾張候選圖", "1–16，預設 4"),
      field("cg_extra", "CG 共用的標籤", "只加在 CG 上，例如 cinematic lighting", false, true),
      field("cg_max_per_chapter", "CG 建議每章最多幾張", "0–10，預設 2；0＝AI 不建議"),
    ];
    return h("div", { class: "card" },
      h("p", { class: "small muted" }, "這一頁只有「這本書」的畫風；模型、profile 與 ComfyUI 位址是全域設定（漫畫與 VN 共用）。已經出過的圖不受影響，重新出圖才會套用。"),
      profileRow,
      ...fields.map((f) => f.row),
      h("button", { onclick: async () => {
        const payload = {}; for (const f of fields) payload[f.key] = f.el.value;
        payload.profile = profileSelect.value;
        try { await api(`${base}/style`, { method: "PUT", body: payload }); toast("已儲存"); } catch (error) { fail(error); }
      } }, "儲存"));
  }

  /* ---------------------------------------------------------------- CG 設定（docs/38 §5） */
  async function cgPane() {
    const data = await api(`${base}/cg`, { signal: ctx.signal });
    const wrap = h("div");
    const TIME_NAMES = { dawn: "清晨", morning: "上午", day: "白天", dusk: "黃昏", night: "夜晚" };
    const CG_ID = /^cg_[a-z0-9_]{1,59}$/;
    const reload = async () => { body.replaceChildren(await cgPane()); };

    function cgCard(row, isNew) {
      const e = row.entry || {};
      let cgId = row.cg_id;
      const idInput = h("input", { value: cgId, style: "width:260px", placeholder: "cg_ch001_xxx", title: "英文 id；改名只限還沒被劇本引用的 CG" });
      const name = h("input", { value: row.defined && e.names ? row.name : "", placeholder: "顯示名稱（例：浪打上甲板）", style: "width:100%" });
      // 差分（docs/38 §10）：只能掛在沒有 variant_of 的其他 CG 下面；選了之後沒填的欄位沿用本體
      const bases = data.cgs.filter((r) => r.defined && !r.variant_of && r.cg_id !== row.cg_id);
      const baseRow = (id) => data.cgs.find((r) => r.cg_id === id);
      const variant = select([["", "不是差分（獨立的一張）"], ...bases.map((r) => [r.cg_id, `${r.name}（${r.cg_id}）`])],
        row.variant_of || "", () => { hints(); later(); });
      const inheritNote = h("div", { class: "small muted", style: "margin-top:4px" });
      const chosen = new Set(e.chars || []);
      const chars = h("div", { class: "row", style: "gap:10px;flex-wrap:wrap" }, data.characters.length
        ? data.characters.map((c) => h("label", { class: "small" }, h("input", { type: "checkbox", checked: chosen.has(c.id),
            onchange: (ev) => { ev.target.checked ? chosen.add(c.id) : chosen.delete(c.id); later(); } }), " " + c.name))
        : h("span", { class: "muted small" }, "（cast.json 沒有角色）"));
      const loc = h("input", { value: e.location_id || "", list: "cg_locs", placeholder: "地點 id（選填）", style: "width:220px" });
      const time = select([["", "時段：不指定"], ...data.times.map((t) => [t, TIME_NAMES[t] || t])], e.time_of_day || "", () => later());
      const tags = h("textarea", { rows: 2, placeholder: "1girl, 1boy, hug, from side（多人一定要寫人數標籤）" }, e.tags || "");
      if (window.attachTagComplete) window.attachTagComplete(tags, {});
      const desc = h("textarea", { rows: 2, placeholder: "英文畫面描述：動作、構圖、情緒（外觀交給角色標籤）" }, e.desc_en || "");
      const notes = h("input", { value: e.notes || "", placeholder: "備註（給自己看）", style: "width:100%" });
      const PLACEHOLDERS = { name: name.placeholder, tags: tags.placeholder, desc: desc.placeholder, loc: loc.placeholder };
      function hints() {
        const b = variant.value ? baseRow(variant.value) : null;
        const r = b ? (b.resolved || b.entry || {}) : null;
        const cut = (t) => (t && t.length > 60 ? t.slice(0, 60) + "…" : t || "（空）");
        name.placeholder = r ? `留空＝${b.name}（差分）` : PLACEHOLDERS.name;
        tags.placeholder = r ? `留空＝沿用本體：${cut(r.tags)}` : PLACEHOLDERS.tags;
        desc.placeholder = r ? `留空＝沿用本體：${cut(r.desc_en)}` : PLACEHOLDERS.desc;
        loc.placeholder = r ? `留空＝沿用本體：${r.location_id || "（無）"}` : PLACEHOLDERS.loc;
        const who = r ? (r.chars || []).map((c) => (data.characters.find((x) => x.id === c) || { name: c }).name).join("、") || "（無人物）" : "";
        inheritNote.textContent = r ? `差分：沒勾角色＝沿用本體（${who}）；時段不指定＝沿用本體（${r.time_of_day ? TIME_NAMES[r.time_of_day] || r.time_of_day : "無"}）` : "";
      }
      hints();
      const preview = h("div", { class: "small", style: "white-space:pre-wrap;font-family:var(--mono);margin-top:6px" });
      const values = () => ({ name: name.value, chars: [...chosen], location_id: loc.value.trim(), time_of_day: time.value,
                              tags: tags.value, desc_en: desc.value, notes: notes.value, variant_of: variant.value });
      let timer = null;
      function later() { clearTimeout(timer); timer = setTimeout(paint, 400); }
      async function paint() {
        try {
          const p = await api(`${base}/cg/preview`, { body: { cg_id: idInput.value.trim(), entry: values() } });
          preview.replaceChildren(p.error ? h("span", { style: "color:var(--bad)" }, "✖ " + p.error)
            : h("div", {}, h("div", {}, h("strong", {}, "正向："), p.positive), h("div", { class: "muted" }, h("strong", {}, "負向："), p.negative),
              ...(p.warnings || []).map((w) => h("div", { style: "color:var(--warn)" }, "⚠ " + w))));
        } catch (_) { /* 預覽失敗不打斷編輯 */ }
      }
      for (const el of [name, loc, tags, desc]) el.addEventListener("input", later);
      async function save() {
        const newId = idInput.value.trim();
        if (!CG_ID.test(newId)) { toast("CG id 要 cg_ 開頭、只用小寫英數與底線", "bad"); return; }
        const payload = values();
        if (!isNew && row.defined && newId !== cgId) payload.rename_from = cgId;
        try {
          await api(`${base}/cg/${encodeURIComponent(newId)}`, { method: "PUT", body: payload });
          toast("已存檔"); reload();
        } catch (error) { fail(error); }
      }
      async function remove() {
        const where = row.used_in.length ? `\n仍被這些場引用：${row.used_in.join("、")}（劇本不會被改，那些行會變成「未定義」）` : "";
        if (!(await FE.confirm(`刪除 CG 設定「${row.name}」？${where}`, { danger: true, ok: "刪除" }))) return;
        try { await api(`${base}/cg/${encodeURIComponent(cgId)}`, { method: "DELETE" }); toast("已刪除"); reload(); } catch (error) { fail(error); }
      }
      const status = row.asset ? badge((STATUS[row.asset.status] || [row.asset.status])[0], (STATUS[row.asset.status] || [])[1])
        : badge(row.used_in.length ? "還沒掃進素材清單" : "沒有被引用", "warn");
      const head = h("div", { class: "row" },
        isNew ? h("strong", {}, "新增 CG") : h("strong", {}, row.defined ? row.name : row.cg_id),
        row.variant_of ? badge(`差分 · ${(baseRow(row.variant_of) || { name: row.variant_of }).name}`, "") : "",
        !isNew && !row.defined ? badge("劇本有用到，但還沒定義", "bad") : "", isNew ? "" : status,
        h("span", { class: "muted small" }, row.used_in.length ? `用在：${row.used_in.join("、")}` : ""), h("span", { class: "grow" }),
        row.asset && row.asset.status === "processed" ? h("img", { src: imgUrl(row.asset.file) + `&t=${Date.now()}`, style: "height:54px;border-radius:4px" }) : "");
      const grid = (label, el) => h("div", { style: "margin-bottom:8px" }, h("div", { class: "small" }, h("strong", {}, label)), el);
      const card = h("div", { class: "card", style: row.variant_of ? "margin-left:28px;border-left:3px solid var(--accent, #c80)" : "" }, head,
        h("div", { style: "display:grid;grid-template-columns:1fr 1fr;gap:0 16px;margin-top:8px" },
          grid("id", idInput), grid("顯示名稱", name),
          h("div", { style: "grid-column:1/-1" }, grid("差分本體（畫廊裡和本體放同一格）", variant)),
          h("div", { style: "grid-column:1/-1" }, grid("畫面上的角色", h("div", {}, chars, inheritNote))),
          grid("地點", loc), grid("時段", time),
          h("div", { style: "grid-column:1/-1" }, grid("標籤（tags）", tags)),
          h("div", { style: "grid-column:1/-1" }, grid("畫面描述（desc_en）", desc)),
          h("div", { style: "grid-column:1/-1" }, grid("備註", notes))),
        h("details", {}, h("summary", { class: "small" }, "提示詞預覽"), preview),
        h("div", { class: "row", style: "margin-top:8px" },
          h("button", { class: "primary sm", onclick: save }, isNew ? "新增" : "存檔"),
          !isNew && row.defined ? h("button", { class: "ghost sm", onclick: remove }, "刪除") : "",
          !isNew && row.defined ? h("a", { class: "small", href: `#/book/${bookId}/assets/list` }, "到素材清單出圖") : ""));
      paint();
      return card;
    }

    const defined = data.cgs.filter((r) => r.defined), missing = data.cgs.filter((r) => !r.defined);
    wrap.append(
      h("div", { class: "card small muted" }, "CG 是蓋住背景與立繪的整頁事件圖。這裡設定每張 CG 畫什麼；哪幾行顯示它，在「章節校對」每一行的 CG 下拉或每場的「CG：第 a～b 行」設定。",
        "存檔後到「素材清單」按「重新掃描場景」，CG 才會出現在出圖清單。"),
      h("datalist", { id: "cg_locs" }, data.locations.map((v) => h("option", { value: v }))),
      ...missing.map((r) => cgCard(r, false)),
      ...defined.map((r) => cgCard(r, false)),
      cgCard({ cg_id: "", defined: false, entry: null, name: "", used_in: [], asset: null, variant_of: null }, true));
    return wrap;
  }

  ctx.view(h("h1", {}, "素材"), tabs, body);
  drawTabs();
  await show();
};
