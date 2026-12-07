"use strict";
/* 視覺小說工作台：單檔 vanilla JS，不需要建置。資料一律用 textContent 寫入（不拼 innerHTML）。 */

/* ---------------------------------------------------------------- 書架與匯入 */

FE.PAGES.home = async (ctx) => {
  ctx.crumbs([{ label: "書架" }]);
  const [state, data] = await Promise.all([
    FE.api("/api/state", { signal: ctx.signal }),
    FE.api("/api/books", { signal: ctx.signal }),
  ]);
  const srcHint = (ctx.query && ctx.query.source) ? String(ctx.query.source).trim() : "";
  if (srcHint) {
    const existing = (data.books || []).find((b) => b.source_dir === srcHint || b.book_id === srcHint);
    if (existing) {
      FE.go(`#/book/${encodeURIComponent(existing.book_id)}`);
      return;
    }
  }
  const shelf = h("div", { class: "shelf" }, data.books.map((b) => {
    const pct = b.chapters ? Math.round((100 * b.reviewed) / b.chapters) : 0;
    return h("a", { class: "card book", href: `#/book/${b.book_id}` },
      h("div", { class: "row" }, h("strong", { class: "grow" }, b.display_name), badge(b.source_kind === "library" ? "書庫" : "匯入", "info")),
      h("div", { class: "muted small" }, `${b.book_id} · ${b.chapters} 章 · 已標註 ${b.annotated} · 已校對 ${b.reviewed}`),
      h("div", { class: "bar" }, h("i", { style: `width:${pct}%` })));
  }));
  ctx.view(h("h1", {}, "書架"), data.books.length ? shelf : h("p", { class: "muted" }, "還沒有書。從下面匯入第一本。"),
    importPanel(data, state));
  if (srcHint) {
    const candidate = (data.library || []).find((entry) => entry.dir_name === srcHint);
    if (candidate) importLibrary(candidate);
  }
};

function importPanel(data, state) {
  const box = h("div", { class: "card" });
  const tabs = [["library", "從書庫（novel-studio）"], ["file", "TXT／EPUB／MD／DOCX"], ["paste", "貼上文字"]];
  let active = "library";
  const body = h("div", {});
  const tabBar = h("div", { class: "tabs" });
  function draw() {
    tabBar.replaceChildren(...tabs.map(([k, label]) => h("div", { class: tabClass(k === active), onclick: () => { active = k; draw(); } }, label)));
    body.replaceChildren(active === "library" ? libraryTab(data, state) : fileTab(active === "paste"));
  }
  box.append(h("h2", { style: "margin-top:0" }, "匯入新書"), tabBar, body);
  draw();
  return box;
}

function libraryTab(data, state) {
  if (!state.library_exists) return h("p", { class: "muted" }, `找不到書庫資料夾：${state.library}（請檢查 config.yaml 的 book_library.path）`);
  if (!data.library.length) return h("p", { class: "muted" }, `書庫 ${state.library} 裡沒有尚未匯入的書。書庫是唯讀的，只會讀取，不會修改。`);
  return h("table", {}, h("tbody", {}, data.library.map((entry) => h("tr", {},
    h("td", {},
      h("strong", {}, entry.title || entry.dir_name),
      entry.title && entry.title !== entry.dir_name ? h("span", { class: "muted small", style: "margin-left:6px" }, entry.dir_name) : "",
      entry.layout === "v3" ? h("span", { style: "margin-left:6px" }, badge("v3", "info")) : ""),
    h("td", { class: "muted small" },
      `${entry.chapters} 章` + (entry.visual_cards ? ` · 視覺卡 ${entry.visual_cards} 張` : "")),
    h("td", {}, h("button", { class: "primary sm", onclick: () => importLibrary(entry) }, "匯入…"))))));
}

function importLibrary(entry) {
  const nameInput = h("input", { value: entry.title || entry.dir_name, style: "width:100%", "data-autofocus": "" });
  const idInput = h("input", { value: entry.suggested_id || "", placeholder: "留空自動產生", style: "width:100%" });
  // 舊版漫畫（設定開了 features.legacy_comic 才出現）；平常漫畫在 Manga Studio
  const legacyComic = Boolean((window.T2VN_FEATURES || {}).legacy_comic);
  const initComicBox = h("input", { type: "checkbox", checked: FE.store.get("import_init_comic", false) });
  initComicBox.onchange = () => FE.store.set("import_init_comic", initComicBox.checked);
  const run = async (close, goComic) => {
    const id = idInput.value.trim();
    if (id && !/^[a-z][a-z0-9_]{1,30}$/.test(id)) {
      return toast("內部 ID 只能用小寫英文、數字、底線，並以英文字母開頭（2–31 字）；或直接留空自動產生", "bad");
    }
    close();
    try {
      const r = await FE.api("/api/import/library", {
        body: {
          dir_name: entry.dir_name,
          book_id: id,
          display_name: nameInput.value.trim() || entry.title || entry.dir_name,
          lang: entry.lang || "",
          init_comic: legacyComic && (goComic || initComicBox.checked),
        },
      });
      const vc = r.visual_cards && r.visual_cards.created ? r.visual_cards.created.length : 0;
      toast("匯入完成" + (vc ? `（已帶入 ${vc} 張視覺卡）` : "") + (r.comic_project ? "（已建立舊版漫畫專案）" : ""), "ok");
      FE.go(goComic && legacyComic ? `#/book/${encodeURIComponent(r.book_id)}/comic` : `#/book/${encodeURIComponent(r.book_id)}`);
    } catch (error) { fail(error); }
  };

  FE.modal({
    title: "匯入書庫書籍",
    body: h("div", { class: "stack" },
      h("div", {}, h("div", { class: "small muted" }, "顯示書名"), nameInput),
      legacyComic ? h("label", { class: "row small", style: "align-items:center;gap:6px" }, initComicBox, "同時建立舊版漫畫專案（建議改到 Manga Studio 做漫畫）") : "",
      h("details", {},
        h("summary", { class: "small muted", style: "cursor:pointer" }, `進階：自訂內部 ID（預設 ${entry.suggested_id || "自動產生"}）`),
        h("div", { style: "margin-top:6px" }, idInput, h("div", { class: "small muted" }, "一般不需要修改；留空會自動產生不重複的英文 ID。")))),
    foot: (close) => [
      h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
      legacyComic ? h("button", { class: "btn", type: "button", onclick: () => run(close, true) }, "匯入並前往舊版漫畫") : "",
      h("button", { class: "btn btn-primary", type: "button", onclick: () => run(close, false) }, "匯入"),
    ],
  });
}

function fileTab(pasteOnly) {
  const form = { files: [], paths: [], text: "", opts: { lang: "zh-TW", convert: false, mode: "auto", numbering: "auto" } };
  const result = h("div", {});
  const names = h("div", { class: "muted small" });
  const fileInput = h("input", { type: "file", multiple: true, accept: ".txt,.md,.markdown,.docx,.epub", onchange: async (e) => {
    form.files = [];
    for (const f of e.target.files) form.files.push({ name: f.name, data: await fileToBase64(f) });
    showNames();
  } });
  const pathInput = h("input", { placeholder: "本機檔案路徑，例如 C:\\Users\\me\\Documents\\book.epub", style: "width:min(520px,100%)" });
  const textInput = h("textarea", { rows: 8, placeholder: "把整本或幾章的文字貼在這裡（章節標題用「第一章」「第1章」「Chapter 1」等寫法會自動拆章）", oninput: (e) => { form.text = e.target.value; } });
  function showNames() { names.textContent = [...form.files.map((f) => f.name), ...form.paths].join("、"); }
  const source = pasteOnly ? [textInput] : [
    h("div", { class: "row" }, h("span", { class: "muted" }, "選擇檔案："), fileInput),
    h("div", { class: "row", style: "margin-top:6px" }, h("span", { class: "muted" }, "或本機路徑："), pathInput,
      h("button", { onclick: () => { if (pathInput.value.trim()) { form.paths.push(pathInput.value.trim()); pathInput.value = ""; showNames(); } } }, "加入"),
      h("button", { onclick: () => browseFiles((p) => { form.paths.push(p); showNames(); }) }, "瀏覽…")), names];
  const opts = h("div", { class: "row", style: "margin:10px 0" },
    h("label", {}, "語言 ", select([["zh-TW", "繁體中文"], ["en", "English"], ["ja", "日本語"]], "zh-TW", (v) => { form.opts.lang = v; })),
    h("label", {}, "拆章方式 ", select([["auto", "自動"], ["chapter", "只認「第X章」"], ["markdown", "只認 # 標題"], ["spine", "EPUB：每個檔一章"]], "auto", (v) => { form.opts.mode = v; })),
    h("label", {}, "編號 ", select([["auto", "沿用標題（不連續就重編）"], ["sequential", "依順序重編"]], "auto", (v) => { form.opts.numbering = v; })),
    h("label", {}, h("input", { type: "checkbox", onchange: (e) => { form.opts.convert = e.target.checked; } }), " 簡體轉台灣繁體"),
    h("label", {}, h("input", { type: "checkbox", onchange: (e) => { form.opts.preface_as_chapter = e.target.checked; } }), " 開頭的文字當一章"),
    h("button", { class: "primary", onclick: preview }, "預覽拆章"));
  async function preview() {
    try {
      const data = await api("/api/import/preview", { body: { files: form.files, paths: form.paths, text: form.text, opts: form.opts } });
      result.replaceChildren(previewTable(data, form));
    } catch (error) { fail(error); }
  }
  return h("div", {}, ...source, opts, result);
}

function previewTable(data, form) {
  const skip = new Set(), titles = {};
  const firstSrc = (data.sources && data.sources[0] && data.sources[0].name) ? data.sources[0].name.replace(/\.[^.]+$/, "") : "";
  const nameInput = h("input", { value: firstSrc, placeholder: "書名（可中文）", style: "width:200px" });
  const bookId = h("input", { placeholder: "內部 ID（留空自動產生）", pattern: "[a-z][a-z0-9_]{1,30}", style: "width:180px" });
  const legacyComic = Boolean((window.T2VN_FEATURES || {}).legacy_comic);
  const initComicBox = h("input", { type: "checkbox", checked: FE.store.get("import_init_comic", false) });
  initComicBox.onchange = () => FE.store.set("import_init_comic", initComicBox.checked);
  const rows = data.chapters.map((c) => h("tr", {},
    h("td", {}, h("input", { type: "checkbox", checked: true, onchange: (e) => { e.target.checked ? skip.delete(c.no) : skip.add(c.no); } })),
    h("td", {}, c.no),
    h("td", {}, h("input", { value: c.title, style: "width:200px", oninput: (e) => { titles[c.no] = e.target.value; } })),
    h("td", {}, c.chars),
    h("td", {}, c.flags.map((f) => badge(f, "warn"))),
    h("td", { class: "muted small" }, c.head)));
  const commit = async (goComic) => {
    const id = bookId.value.trim();
    if (id && !/^[a-z][a-z0-9_]{1,30}$/.test(id)) return toast("內部 ID 只能用小寫英文、數字、底線，並以英文字母開頭（2–31 字）；或留空自動產生", "bad");
    try {
      const r = await api("/api/import/commit", {
        body: {
          files: form.files, paths: form.paths, text: form.text,
          book_id: id, display_name: nameInput.value.trim() || id,
          init_comic: legacyComic && (goComic || initComicBox.checked),
          opts: { ...form.opts, skip: [...skip], titles },
        },
      });
      toast("匯入完成" + (r.comic_project ? "（已建立舊版漫畫專案）" : ""), "ok");
      FE.go(goComic && legacyComic ? `#/book/${r.book_id}/comic` : `#/book/${r.book_id}`);
    } catch (error) { fail(error); }
  };
  return h("div", {},
    data.warnings.map((w) => h("div", { class: chipClass("warn"), style: "display:block;margin:4px 0;white-space:normal" }, w)),
    h("div", { style: "max-height:300px;overflow:auto;margin:8px 0" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "匯入"), h("th", {}, "章號"), h("th", {}, "章名"), h("th", {}, "字數"), h("th", {}, "提醒"), h("th", {}, "開頭"))), h("tbody", {}, rows))),
    h("div", { class: "row" },
      nameInput,
      bookId,
      legacyComic ? h("label", { class: "row small", style: "align-items:center;gap:4px" }, initComicBox, "同時建立舊版漫畫專案") : "",
      h("button", { class: "primary", onclick: () => commit(false) }, `匯入 ${data.chapters.length} 章`),
      legacyComic ? h("button", { onclick: () => commit(true) }, "匯入並前往舊版漫畫") : ""));
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

/* ---------------------------------------------------------------- 書：章節、角色、任務 */

FE.PAGES["book/:id"] = async (ctx) => viewBook(ctx.params.id, "chapters", ctx);
FE.PAGES["book/:id/cast"] = async (ctx) => viewBook(ctx.params.id, "cast", ctx);

async function viewBook(bookId, tab, ctx) {
  const data = await FE.api(`/api/books/${bookId}/chapters`, { signal: ctx.signal });
  const lang = data.book.lang;
  const name = (data.book.display_name || {})[lang] || bookId;
  ctx.crumbs([{ label: "書架", href: "#/" }, { label: name }]);
  const selected = new Set();
  const force = h("input", { type: "checkbox" });

  const checks = [];
  const rows = data.chapters.map((c) => {
    const [stateLabel, stateKind] = STATE_LABEL[c.scenes_state];
    const [outlineLabel, outlineKind] = OUTLINE_LABEL[c.outline];
    const box = h("input", { type: "checkbox", onchange: (e) => { e.target.checked ? selected.add(c.chapter_no) : selected.delete(c.chapter_no); } });
    checks.push([c.chapter_no, box]);
    return h("tr", {}, h("td", {}, box), h("td", {}, c.chapter_no), h("td", {}, h("a", { href: `#/book/${bookId}/ch/${c.chapter_no}` }, c.title)),
      h("td", {}, c.char_count), h("td", {}, badge(outlineLabel, outlineKind)), h("td", {}, badge(stateLabel, stateKind)),
      h("td", {}, c.scene_count || ""), h("td", {}, h("a", { href: `#/book/${bookId}/ch/${c.chapter_no}` }, c.scenes_state === "none" ? "開啟" : "校對")));
  });
  const pickAll = h("input", { type: "checkbox", onchange: (e) => checks.forEach(([n, box]) => { box.checked = e.target.checked; e.target.checked ? selected.add(n) : selected.delete(n); }) });

  async function runJob(kind) {
    if (!selected.size) return toast("先勾選要處理的章節", "bad");
    try {
      const body = { kind, chapters: [...selected], force: force.checked };
      const executor = Executors.value();
      if (executor) body.executor = executor;
      const started = await FE.api(`/api/books/${bookId}/jobs`, { body });
      Panel.attach(started.id);
    } catch (error) { fail(error); }
  }
  async function buildProto() {
    try {
      const built = await api(`/api/books/${bookId}/prototype`, { body: { chapters: [...selected] } });
      toast(`原型已建好：${built.scenes} 場、${built.lines} 句` + (built.style_added.length ? `（新增 ${built.style_added.length} 個地點／時段到 style.json）` : ""));
      window.open(`/api/books/${bookId}/prototype/index.html`, "_blank");
    } catch (error) { fail(error); }
  }

  async function syncLibraryChapters() {
    try {
      const diff = await FE.api(`/api/books/${bookId}/chapters/sync-library`);
      if (!diff.has_library) return toast("這本書沒有對應的書庫資料夾", "bad");
      if (!diff.added.length && !diff.modified.length) {
        return toast(`書庫章節已是最新（共 ${diff.unchanged} 章）`, "ok");
      }
      const includeMod = h("input", { type: "checkbox", checked: false });
      const parts = [];
      if (diff.added.length) {
        const list = diff.added.map((c) => `第 ${c.chapter_no} 章 ${c.title}`).slice(0, 8).join("、")
          + (diff.added.length > 8 ? `…（共 ${diff.added.length} 章）` : "");
        parts.push(h("div", {}, h("strong", {}, `新增 ${diff.added.length} 章：`), list));
      }
      if (diff.modified.length) {
        const list = diff.modified.map((c) => `第 ${c.chapter_no} 章` + (c.has_scenes ? "（已有劇本）" : "")).slice(0, 8).join("、")
          + (diff.modified.length > 8 ? `…（共 ${diff.modified.length} 章）` : "");
        parts.push(
          h("div", {}, h("strong", {}, `原稿已修訂 ${diff.modified.length} 章：`), list),
          h("label", { class: "row small", style: "align-items:center;gap:6px" },
            includeMod, "一併更新原稿已修訂的舊章（僅更新正文段落，不動既有 VN 劇本）")
        );
      }
      FE.modal({
        title: "從 Novel Studio 書庫同步章節",
        body: h("div", { class: "stack" }, ...parts),
        foot: (close) => [
          h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
          h("button", {
            class: "btn btn-primary",
            type: "button",
            onclick: async () => {
              close();
              try {
                const r = await FE.api(`/api/books/${bookId}/chapters/sync-library`, {
                  method: "POST",
                  body: { include_modified: includeMod.checked },
                });
                const msg = `同步完成：新增 ${r.added.length} 章` + (r.updated.length ? `、更新 ${r.updated.length} 章` : "");
                toast(msg, "ok");
                if (r.added.length || r.updated.length) FE.route();
              } catch (err) { fail(err); }
            },
          }, "開始同步"),
        ],
      });
    } catch (error) { fail(error); }
  }
  const hasLibrary = data.book && data.book.source && data.book.source.kind === "library";

  const chapterPane = h("div", {},
    h("div", { class: "card" },
      h("div", { class: "row" },
        h("button", { title: "讀正文建立各章章綱與角色表", onclick: () => runJob("extract") }, "抽取章綱與角色"),
        h("button", { class: "primary", title: "把小說正文拆成視覺小說的場、旁白、台詞、說話者、表情、背景地點與 BGM（寫入 scenes/）", onclick: () => runJob("annotate") }, "AI 標註（轉 VN 劇本）"),
        h("label", { class: "small" }, force, " 覆蓋已有結果"),
        h("span", { class: "grow" }),
        hasLibrary ? h("button", { title: "唯讀檢查書庫是否有續寫的新章節，安全增量匯入（不動已校對劇本）", onclick: syncLibraryChapters }, "同步書庫新章") : "",
        h("button", { onclick: buildProto }, "建立可玩原型（勾選章；不勾＝全部）")),
      h("div", { class: "small muted", style: "margin-top:8px" },
        "流程：① 抽取章綱與角色（建立章綱與角色表）→ ② AI 標註（將正文拆成 VN 場景、說話者、表情、背景地點與 BGM）→ ③ 逐章校對 → ④ 建立原型或到「素材與畫風」生圖。")),
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, pickAll), h("th", {}, "章"), h("th", {}, "章名"), h("th", {}, "字數"), h("th", {}, "章綱"), h("th", {}, "標註"), h("th", {}, "場數"), h("th", {}))), h("tbody", {}, rows)));
  const tabs = h("div", { class: "tabs" },
    h("a", { class: tabClass(tab === "chapters"), href: `#/book/${bookId}` }, "章節"),
    h("a", { class: tabClass(tab === "cast"), href: `#/book/${bookId}/cast` }, "角色表"));
  ctx.view(h("h1", {}, name), tabs, tab === "cast" ? await castPane(bookId, lang, ctx) : chapterPane);
}

async function castPane(bookId, lang, ctx) {
  const doc = await FE.api(`/api/books/${bookId}/cast`, { signal: ctx.signal });
  const chars = doc.characters;
  const body = h("tbody", {});
  function draw() {
    body.replaceChildren(...Object.entries(chars).map(([id, c]) => {
      const isPlayer = c.role === "player";
      return h("tr", {},
        h("td", { class: "small" }, id),
        h("td", {}, h("input", { value: c.names[lang] || "", oninput: (e) => { c.names[lang] = e.target.value; } })),
        h("td", {}, h("input", { value: (c.aliases || []).join("、"), oninput: (e) => { c.aliases = e.target.value.split(/[、,，]/).map((s) => s.trim()).filter(Boolean); } })),
        h("td", {}, isPlayer ? "內心獨白" : select(ROLES, c.role, (v) => { c.role = v; })),
        h("td", {}, isPlayer ? "" : h("input", { type: "number", min: 0, max: 360, value: c.hue ?? 0, style: "width:64px", oninput: (e) => { c.hue = Number(e.target.value); } })),
        h("td", {}, isPlayer ? "" : select(SHAPES, c.shape || "small", (v) => { c.shape = v; })),
        h("td", {}, isPlayer ? "" : h("input", { value: (c.one_line || {})[lang] || "", oninput: (e) => { c.one_line = e.target.value ? { [lang]: e.target.value } : undefined; } })),
        h("td", { style: "white-space:nowrap" }, isPlayer ? "" : h("span", { class: "row", style: "gap:4px" },
          h("a", { class: "btn sm", href: `#/book/${encodeURIComponent(bookId)}/appearance?char=${encodeURIComponent(id)}` }, "外觀 →"),
          h("button", { class: "ghost sm", title: "刪除", onclick: () => { delete chars[id]; draw(); } }, "✕"))));
    }));
  }
  draw();
  const newId = h("input", { placeholder: "新角色 id（英文）", style: "width:150px" });
  const add = () => {
    const id = newId.value.trim();
    if (!/^[a-z][a-z0-9_]{1,62}$/.test(id) || chars[id]) return toast("id 只能用小寫英文、數字、底線，且不可重複", "bad");
    chars[id] = { names: { [lang]: id }, aliases: [], role: "minor", hue: 0, shape: "small" };
    newId.value = ""; draw();
  };
  const save = async () => {
    try {
      for (const c of Object.values(chars)) if (!c.one_line) delete c.one_line;
      await api(`/api/books/${bookId}/cast`, { method: "PUT", body: doc }); toast("角色表已存檔");
    } catch (error) { fail(error); }
  };
  return h("div", {}, h("p", { class: "muted small" }, "id 是程式用的英文代號（建立後不要改）；名稱、別名是顯示與判斷用的原文寫法。色相與體型用在剪影立繪。"),
    h("table", { class: "cast-table" }, h("thead", {}, h("tr", {}, ["id", "名稱", "別名（、分隔）", "定位", "色相", "體型", "一句話", ""].map((t) => h("th", {}, t)))), body),
    h("div", { class: "row", style: "margin-top:10px" }, newId, h("button", { onclick: add }, "新增角色"), h("button", { class: "primary", onclick: save }, "存檔")));
}

/* ---------------------------------------------------------------- 校對編輯器 */

FE.PAGES["book/:id/ch/:n"] = async (ctx) => viewEditor(ctx.params.id, Number(ctx.params.n), ctx);

async function viewEditor(bookId, number, ctx) {
  const [data, castDoc, book] = await Promise.all([
    FE.api(`/api/books/${bookId}/chapters/${number}`, { signal: ctx.signal }),
    FE.api(`/api/books/${bookId}/cast`, { signal: ctx.signal }),
    FE.api(`/api/books/${bookId}/chapters`, { signal: ctx.signal }),
  ]);
  const lang = book.book.lang;
  const bible = await FE.api(`/api/books/${bookId}/bible`, { signal: ctx.signal }).catch(() => ({ locations: [], bgm: [] }));
  // CG（docs/38 §5）：定義在素材頁「CG」分頁；這裡只讓行指向某張 CG。讀不到就當沒有定義（存檔不受影響）
  const cgInfo = await FE.api(`/api/books/${bookId}/art/cg`, { signal: ctx.signal }).catch(() => ({ cgs: [] }));
  const cgDefined = new Map(cgInfo.cgs.filter((c) => c.defined).map((c) => [c.cg_id, c.name]));
  const CG_ID = /^cg_[a-z0-9_]{1,59}$/;
  // CG 建議（docs/38 §6）：art/cg_suggestions/chNNN.json；讀不到就當沒有
  let cgSuggest = data.scenes ? ((await FE.api(`/api/books/${bookId}/chapters/${number}/cg-suggestions`, { signal: ctx.signal }).catch(() => ({ doc: null }))).doc) : null;
  let cgTracker = null;
  const labels = { locs: Object.fromEntries(bible.locations.map((e) => [e.id, e.label])), bgms: Object.fromEntries(bible.bgm.map((e) => [e.id, e.label])) };
  const bookName = (book.book.display_name || {})[lang] || bookId;
  const chapter = data.chapter;
  ctx.crumbs([{ label: "書架", href: "#/" }, { label: bookName, href: `#/book/${bookId}` }, { label: `第 ${number} 章 ${chapter.title}` }]);
  if (!data.scenes) {
    ctx.view(h("h1", {}, `第 ${number} 章 ${chapter.title}`), h("div", { class: "card" }, h("p", {}, "這一章還沒有標註。"),
      h("button", { class: "primary", onclick: async () => {
        try { const body = { kind: "annotate", chapters: [number] };
        const executor = Executors.value();
        if (executor) body.executor = executor;
        const job = await FE.api(`/api/books/${bookId}/jobs`, { body }); toast("已開始標註，完成後重新整理本頁；進度在章節頁看"); Panel.attach(job.id); FE.go(`#/book/${bookId}`); } catch (error) { fail(error); }
      } }, "用 AI 標註這一章")));
    return;
  }
  const doc = data.scenes;
  const paragraphs = chapter.paragraphs;
  const chars = castDoc.characters;
  const charPairs = Object.entries(chars).map(([id, c]) => [id, id === "player" ? "（主角內心）" : `${c.names[lang] || id}`]);
  let issues = data.issues || [];
  let status = data.status;
  let onlyFlagged = false;
  let hot = null;
  // 推斷說話者的標記跟著行物件走（_flag），不寫進檔案
  for (const [s, l] of data.flags || []) { const line = doc.scenes[s] && doc.scenes[s].lines[l]; if (line) line._flag = true; }

  const sourcePane = h("div", { class: "card source" });
  const scenesPane = h("div", {});
  const statusChip = h("span", {});
  const issueChip = h("span", {});
  const saveBtn = h("button", { class: "primary", onclick: () => save(null) }, "存檔 (Ctrl+S)");

  function touch() { FE.dirty.set(true); saveBtn.textContent = "存檔 (Ctrl+S) ●"; scheduleCheck(); }
  let checkTimer = null;
  function scheduleCheck() {
    clearTimeout(checkTimer);
    checkTimer = setTimeout(async () => {
      try { issues = (await api(`/api/books/${bookId}/chapters/${number}/check`, { body: { doc: strip(doc) } })).issues; drawIssues(); drawSource(); } catch (_) { /* 檢查失敗不打斷編輯 */ }
    }, 600);
  }
  const strip = (d) => JSON.parse(JSON.stringify(d, (k, v) => (k.startsWith("_") ? undefined : v)));

  async function save(newStatus) {
    try {
      const result = await api(`/api/books/${bookId}/chapters/${number}/scenes`, { method: "PUT", body: { doc: strip(doc), status: newStatus || (status === "none" ? "draft" : undefined) } });
      issues = result.issues;
      // 伺服器可能重編了 scene_id、補了出場名單：同步回來，保留 _flag
      result.doc.scenes.forEach((s, i) => { s.lines.forEach((line, j) => { const old = doc.scenes[i] && doc.scenes[i].lines[j]; if (old && old._flag) line._flag = true; }); });
      doc.scenes = result.doc.scenes;
      if (newStatus) status = newStatus;
      FE.dirty.set(false); saveBtn.textContent = "存檔 (Ctrl+S)";
      toast("已存檔"); drawAll();
    } catch (error) { fail(error); }
  }
  function onKey(e) { if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); save(null); } }
  document.addEventListener("keydown", onKey);
  ctx.signal.addEventListener("abort", () => {
    document.removeEventListener("keydown", onKey);
    clearTimeout(checkTimer);
    if (cgTracker) cgTracker.close();
  }, { once: true });

  function usedParas() {
    const map = new Map();
    doc.scenes.forEach((s, i) => s.lines.forEach((line) => { if (line.source_para != null && !map.has(line.source_para)) map.set(line.source_para, i); }));
    return map;
  }
  function drawSource() {
    const used = usedParas();
    sourcePane.replaceChildren(h("div", { class: "muted small", style: "margin-bottom:6px" }, `原文（${paragraphs.length} 段）。橘底＝還沒被任何一行用到。`),
      ...paragraphs.map((p) => h("div", { class: "para" + (used.has(p.para_no) ? "" : " unused") + (hot === p.para_no ? " hot" : ""), id: "para-" + p.para_no },
        h("span", { class: "no" }, p.para_no), h("span", {}, p.text))));
  }
  function focusPara(no) {
    hot = no; drawSource();
    const el = document.getElementById("para-" + no); if (el) el.scrollIntoView({ block: "center", behavior: "smooth" });
  }

  function drawIssues() {
    const errors = issues.filter((i) => i.level === "error").length, warns = issues.filter((i) => i.level === "warning").length;
    issueChip.className = chipClass(errors ? "bad" : warns ? "warn" : "ok");
    issueChip.textContent = errors ? `${errors} 個錯誤（不能存）` : warns ? `${warns} 個提醒` : "沒有問題";
    const [label, kind] = status === "none" ? ["未標註", ""] : STATE_LABEL[status];
    statusChip.className = chipClass(kind); statusChip.textContent = label;
    drawScenes();
  }

  function issuesFor(s, l) { return issues.filter((i) => i.scene === s && i.line === l); }

  function lineRow(scene, s, line, l) {
    const type = line.type;
    const mine = issuesFor(s, l);
    const sug = pendingAt(scene.scene_id, l + 1);
    const row = h("div", { class: `line type-${type}` + (line.cg ? " has-cg" : "") + (sug ? " cg-sug" : "") + (line._flag ? " flag" : "") + (mine.some((i) => i.level === "error") ? " has-error" : ""),
      id: `line-${s}-${l}`, title: sug ? `CG 建議 ${sug.suggestion_id}：${(sug.names || {})[lang] || sug.cg_id}` : undefined });
    const changed = () => { touch(); };
    const typeSel = select([["narration", "旁白"], ["dialogue", "台詞"], ["direction", "演出"]], type, (v) => { convertLine(scene, line, v); changed(); drawScenes(); }, "type");
    if (type === "choice") { row.append(h("div", { class: "idx" }, l + 1), h("div", {}, "選項"), h("div", { style: "grid-column:3/-1" }, "（互動選項請直接編輯檔案；編輯器暫不支援）")); return row; }
    const speaker = type === "dialogue" ? select(charPairs, line.speaker, (v) => { line.speaker = v; line._flag = false; changed(); drawScenes(); }) : h("span", {});
    const expr = type === "dialogue" && line.speaker !== "player" ? select(EXPRS, line.expr || "neutral", (v) => { line.expr = v; changed(); }) : h("span", {});
    if (type === "direction") {
      row.append(h("div", { class: "idx" }, l + 1), typeSel, select(EFFECTS, line.effect || "none", (v) => { line.effect = v; changed(); }), h("span", {}), h("span", {}), h("span", {}), acts());
    } else {
      const count = h("div", { class: "count" + ((line.text || "").length > 90 ? " over" : "") }, `${(line.text || "").length}/90`);
      const text = h("textarea", { rows: 1, oninput: (e) => { line.text = e.target.value; count.textContent = `${line.text.length}/90`; count.className = "count" + (line.text.length > 90 ? " over" : ""); autosize(e.target); changed(); } });
      text.value = line.text || ""; setTimeout(() => autosize(text), 0);
      const para = h("input", { type: "number", min: 1, max: paragraphs.length, value: line.source_para, style: "width:54px", title: "來源段落", oninput: (e) => { line.source_para = Number(e.target.value); changed(); }, onfocus: () => focusPara(line.source_para) });
      const cell = h("div", { class: "textcell" }, text, h("div", { class: "row", style: "gap:6px;align-items:center" }, count, cgSelect(line)));
      if (type === "narration") row.append(h("div", { class: "idx" }, l + 1), typeSel, cell, para, acts());
      else row.append(h("div", { class: "idx" }, (line._flag ? "?" : "") + (l + 1)), typeSel, speaker, expr, cell, para, acts());
    }
    function acts() {
      return h("div", { class: "acts" },
        h("button", { class: "ghost sm", title: "上移", disabled: l === 0, onclick: () => { move(scene.lines, l, -1); changed(); drawScenes(); } }, "↑"),
        h("button", { class: "ghost sm", title: "下移", disabled: l === scene.lines.length - 1, onclick: () => { move(scene.lines, l, 1); changed(); drawScenes(); } }, "↓"),
        h("button", { class: "ghost sm", title: "在下面新增一行旁白", onclick: () => { scene.lines.splice(l + 1, 0, { type: "narration", text: "", source_para: line.source_para || 1 }); changed(); drawScenes(); } }, "＋"),
        h("button", { class: "ghost sm", title: "從這一行開始另成一場", disabled: l === 0, onclick: () => splitScene(s, l) }, "✂"),
        h("button", { class: "ghost sm", title: "刪除這一行", onclick: () => { scene.lines.splice(l, 1); changed(); drawScenes(); } }, "✕"));
    }
    if (mine.length) row.append(h("div", { class: "notes" }, mine.map((i) => h("span", { class: "note " + i.level }, (i.level === "error" ? "✖ " : "⚠ ") + i.message))));
    return row;
  }

  /* 每行的 CG：已定義的 CG ＋（若有）目前指向、但還沒定義的 id（標紅） */
  function cgSelect(line) {
    const current = line.cg || "";
    const pairs = [["", "CG：無"], ...[...cgDefined].map(([id, name]) => [id, `CG：${name}`])];
    if (current && !cgDefined.has(current)) pairs.push([current, `CG：${current}（未定義）`]);
    const el = select(pairs, current, (v) => { v ? (line.cg = v) : delete line.cg; touch(); drawScenes(); }, "cg-pick");
    el.title = current && !cgDefined.has(current) ? "這張 CG 在素材頁還沒有定義，出圖會失敗" : "這一行顯示的 CG（連續同一張＝同一段 CG）";
    if (current) el.classList.add(cgDefined.has(current) ? "on" : "bad");
    return el;
  }

  /* ---- CG 建議（docs/38 §6）：AI 挑段落 → 逐條採用（寫場景 cg 與 cg.json）或略過 */
  const pending = () => ((cgSuggest && cgSuggest.suggestions) || []).filter((x) => x.status === "pending");
  function pendingAt(sceneId, n) { return pending().find((x) => x.scene_id === sceneId && n >= x.first_line && n <= x.last_line); }
  async function reloadSuggestions() {
    cgSuggest = (await api(`/api/books/${bookId}/chapters/${number}/cg-suggestions`)).doc;
    drawScenes();
  }
  async function startSuggest() {
    if (pending().length && !(await FE.confirm("重跑會換掉還沒處理的建議（已採用的保留）。繼續？", { ok: "重跑" }))) return;
    try {
      const body = { kind: "cg_suggest", chapters: [number] };
      const executor = Executors.value();
      if (executor) body.executor = executor;
      const job = await api(`/api/books/${bookId}/jobs`, { body });
      Panel.attach(job.id);
      toast("已開始 CG 建議；完成後會自動顯示在這裡");
      cgTracker = FE.jobs.watch(job.id, { base: "/api/fe-jobs", onend: (j) => {
        cgTracker = null;
        if (j.status === "done") reloadSuggestions().catch(fail); else { toast("CG 建議沒有完成，看右側面板的紀錄", "bad"); drawScenes(); }
      } });
      drawScenes();
    } catch (error) { fail(error); }
  }
  function jumpTo(x) {
    const s = doc.scenes.findIndex((sc) => sc.scene_id === x.scene_id);
    const el = document.getElementById(`line-${s}-${x.first_line - 1}`);
    if (el) el.scrollIntoView({ block: "center", behavior: "smooth" });
  }
  function suggestionCard(x) {
    const sceneNo = doc.scenes.findIndex((sc) => sc.scene_id === x.scene_id) + 1;
    const id = h("input", { value: x.cg_id, style: "width:240px", title: "CG id（可改；改成已定義的 id 就沿用那張的設定）" });
    const tags = h("input", { value: x.tags || "", style: "width:100%", placeholder: "tags（要有人數標籤）" });
    const desc = h("textarea", { rows: 2, style: "width:100%" }, x.desc_en);
    const prompt = h("div", { class: "small muted", style: "white-space:pre-wrap;margin-top:4px" });
    const preview = async () => {
      try {
        const entry = { name: (x.names || {})[lang] || x.cg_id, chars: x.chars, location_id: x.location_id, time_of_day: x.time_of_day, tags: tags.value, desc_en: desc.value };
        const r = await api(`/api/books/${bookId}/art/cg/preview`, { body: { cg_id: id.value.trim(), entry } });
        prompt.textContent = r.error ? "⚠ " + r.error : "提示詞：" + r.positive + ((r.warnings || []).length ? "\n⚠ " + r.warnings.join("\n⚠ ") : "");
      } catch (error) { prompt.textContent = "⚠ " + error.message; }
    };
    const accept = async () => {
      if (FE.dirty.is()) { toast("先存檔再採用（採用會直接改場景檔）", "bad"); return; }
      const cgId = id.value.trim();
      if (!CG_ID.test(cgId)) { toast("CG id 要 cg_ 開頭、只用小寫英數與底線", "bad"); return; }
      try {
        const r = await api(`/api/books/${bookId}/chapters/${number}/cg-suggestions/${x.suggestion_id}/accept`, { body: { cg_id: cgId, tags: tags.value, desc_en: desc.value } });
        doc.scenes = r.chapter.scenes.scenes; issues = r.chapter.issues;
        if (!cgDefined.has(r.suggestion.cg_id)) cgDefined.set(r.suggestion.cg_id, (x.names || {})[lang] || r.suggestion.cg_id);
        cgSuggest.suggestions = cgSuggest.suggestions.map((s) => (s.suggestion_id === x.suggestion_id ? r.suggestion : s));
        toast(`已採用：第 ${x.first_line}～${x.last_line} 行設為 ${r.suggestion.cg_id}；到素材頁出圖`);
        drawAll();
      } catch (error) { fail(error); }
    };
    const reject = async () => {
      try {
        const r = await api(`/api/books/${bookId}/chapters/${number}/cg-suggestions/${x.suggestion_id}/reject`, { body: {} });
        cgSuggest.suggestions = cgSuggest.suggestions.map((s) => (s.suggestion_id === x.suggestion_id ? r.suggestion : s));
        drawScenes();
      } catch (error) { fail(error); }
    };
    tags.addEventListener("change", preview); desc.addEventListener("change", preview); id.addEventListener("change", preview);
    preview();
    const who = (x.chars || []).map((c) => (chars[c] && chars[c].names[lang]) || c).join("、") || "（無人物）";
    return h("div", { class: "cg-sug-card" },
      h("div", { class: "row small", style: "gap:6px;align-items:center" },
        h("strong", {}, (x.names || {})[lang] || x.cg_id),
        h("a", { href: "javascript:void 0", onclick: () => jumpTo(x) }, `場 ${sceneNo} 第 ${x.first_line}～${x.last_line} 行`),
        h("span", { class: "muted" }, "· " + who),
        h("span", { class: "grow" }),
        h("button", { class: "sm primary", onclick: accept }, "採用"),
        h("button", { class: "sm ghost", onclick: reject }, "略過")),
      x.reason ? h("div", { class: "small" }, "理由：" + x.reason) : "",
      h("div", { class: "row small", style: "gap:6px;margin-top:4px" }, "id", id),
      tags, desc, prompt);
  }
  function suggestPanel() {
    const all = (cgSuggest && cgSuggest.suggestions) || [];
    const open = pending();
    const done = all.filter((x) => x.status === "accepted").length, skipped = all.filter((x) => x.status === "rejected").length;
    const summary = !cgSuggest ? "還沒跑過。AI 會挑出值得畫成整頁 CG 的段落（每章上限在素材頁「畫風」設定）。"
      : `${open.length} 條待處理` + (done ? `，已採用 ${done}` : "") + (skipped ? `，已略過 ${skipped}` : "") + (all.length ? "" : "（AI 認為本章沒有值得的畫面）");
    return h("details", { class: "card cg-suggest", open: open.length > 0 },
      h("summary", {}, h("strong", {}, "CG 建議"), h("span", { class: "muted small" }, "　" + summary)),
      h("div", { class: "row small", style: "gap:6px;margin:6px 0" },
        h("button", { class: "sm", disabled: !!cgTracker, onclick: startSuggest }, cgTracker ? "建議中…" : cgSuggest ? "重新建議" : "請 AI 建議 CG"),
        h("span", { class: "muted" }, "採用前可改 id、tags、英文描述；虛線框＝建議的範圍。")),
      ...open.map(suggestionCard));
  }

  /* 一場內把第 a～b 行（1 起算）設成同一張 CG，或清掉；只動旁白與台詞（演出行不帶 cg） */
  function cgRangeBar(scene) {
    const n = scene.lines.length;
    const id = h("input", { list: "cgs", placeholder: "cg_ch001_xxx", style: "width:200px", title: "CG id：可選已定義的，或輸入新的（之後到素材頁「CG」分頁補設定）" });
    const from = h("input", { type: "number", min: 1, max: n, value: 1, style: "width:54px" });
    const to = h("input", { type: "number", min: 1, max: n, value: Math.min(n, 3), style: "width:54px" });
    const apply = (value) => {
      const a = Number(from.value), b = Number(to.value);
      if (!(a >= 1 && b >= a && b <= n)) { toast(`行號範圍要在 1～${n}，且起點不大於終點`, "bad"); return; }
      if (value && !CG_ID.test(value)) { toast("CG id 要 cg_ 開頭、只用小寫英數與底線", "bad"); return; }
      let count = 0;
      for (const line of scene.lines.slice(a - 1, b)) {
        if (line.type !== "narration" && line.type !== "dialogue") continue;
        value ? (line.cg = value) : delete line.cg;
        count += 1;
      }
      touch(); drawScenes();
      toast(value ? `第 ${a}～${b} 行：${count} 行設為 ${value}${cgDefined.has(value) ? "" : "（還沒定義，記得到素材頁補）"}` : `第 ${a}～${b} 行：清掉 ${count} 行的 CG`);
    };
    return h("div", { class: "scene-cg row small", style: "gap:6px;padding:4px 10px;align-items:center" },
      h("span", { class: "muted" }, "CG："), id, "第", from, "～", to, "行",
      h("button", { class: "ghost sm", onclick: () => apply(id.value.trim()) }, "套用"),
      h("button", { class: "ghost sm", onclick: () => apply("") }, "清除"),
      h("a", { class: "small", href: `#/book/${bookId}/assets/cg`, style: "margin-left:auto" }, "到素材頁設定 CG"));
  }

  function convertLine(scene, line, type) {
    const base = { source_para: line.source_para || 1 };
    if (line.cg && type !== "direction") base.cg = line.cg;   // 旁白⇄台詞保留 CG；演出行不帶 cg
    for (const k of Object.keys(line)) delete line[k];
    Object.assign(line, base);
    line.type = type;
    if (type === "narration") line.text = "";
    if (type === "dialogue") { line.speaker = charPairs.find(([id]) => id !== "player")?.[0] || "player"; line.expr = "neutral"; line.text = ""; }
    if (type === "direction") { line.effect = "shake"; delete line.source_para; }
  }
  const move = (arr, i, d) => { const [item] = arr.splice(i, 1); arr.splice(i + d, 0, item); };
  const autosize = (el) => { el.style.height = "auto"; el.style.height = el.scrollHeight + 2 + "px"; };

  function splitScene(s, l) {
    const scene = doc.scenes[s];
    const copy = JSON.parse(JSON.stringify(scene));
    copy.title = undefined; delete copy.title;
    copy.lines = scene.lines.splice(l);
    copy.cast = JSON.parse(JSON.stringify(scene.cast || []));
    doc.scenes.splice(s + 1, 0, copy);
    touch(); drawScenes();
  }
  function mergeNext(s) {
    const a = doc.scenes[s], b = doc.scenes[s + 1];
    a.lines.push(...b.lines);
    for (const m of b.cast || []) if (!(a.cast || []).some((x) => x.char_id === m.char_id)) a.cast.push(m);
    doc.scenes.splice(s + 1, 1);
    touch(); drawScenes();
  }

  function sceneCard(scene, s) {
    const title = (scene.title && scene.title[lang]) || "";
    const head = h("div", { class: "scene-head" },
      h("strong", {}, `場 ${s + 1}`),
      h("input", { class: "title", value: title, placeholder: "場名", oninput: (e) => { scene.title = e.target.value ? { [lang]: e.target.value } : undefined; if (!scene.title) delete scene.title; touch(); } }),
      h("input", { value: scene.location_id, list: "locs", title: "地點 id（英文）", oninput: (e) => { scene.location_id = e.target.value.trim(); touch(); } }),
      select(TIMES, scene.time_of_day, (v) => { scene.time_of_day = v; touch(); }),
      select(WEATHER, scene.weather || "", (v) => { v ? (scene.weather = v) : delete scene.weather; touch(); }),
      h("input", { value: scene.bgm || "", list: "bgms", placeholder: "bgm id", title: "背景音樂 id（英文）", oninput: (e) => { e.target.value.trim() ? (scene.bgm = e.target.value.trim()) : delete scene.bgm; touch(); } }),
      h("span", { class: "grow" }),
      h("button", { class: "ghost sm", disabled: s === 0, onclick: () => { move(doc.scenes, s, -1); touch(); drawScenes(); } }, "↑場"),
      h("button", { class: "ghost sm", disabled: s === doc.scenes.length - 1, onclick: () => { move(doc.scenes, s, 1); touch(); drawScenes(); } }, "↓場"),
      h("button", { class: "ghost sm", disabled: s === doc.scenes.length - 1, onclick: () => mergeNext(s) }, "與下一場合併"),
      h("button", { class: "ghost sm", disabled: doc.scenes.length === 1, onclick: async () => { if (await FE.confirm("刪除整場？", { danger: true, ok: "刪除" })) { doc.scenes.splice(s, 1); touch(); drawScenes(); } } }, "刪除場"));
    const present = new Set((scene.cast || []).map((m) => m.char_id));
    const cast = h("div", { class: "scene-cast" }, h("span", { class: "muted" }, "出場："),
      ...(scene.cast || []).map((m, i) => h("span", { class: "member" }, (chars[m.char_id]?.names[lang]) || m.char_id,
        select(EXPRS, m.expr || "neutral", (v) => { m.expr = v; touch(); }), select(POS, m.pos || "center", (v) => { m.pos = v; touch(); }),
        h("button", { class: "ghost sm", onclick: () => { scene.cast.splice(i, 1); touch(); drawScenes(); } }, "✕"))),
      select([["", "＋加入角色"], ...charPairs.filter(([id]) => id !== "player" && !present.has(id))], "", (v) => { if (v) { scene.cast.push({ char_id: v, expr: "neutral", pos: "center" }); touch(); drawScenes(); } }));
    const lines = scene.lines.map((line, l) => ({ line, l })).filter(({ line, l }) => !onlyFlagged || line._flag || issuesFor(s, l).length)
      .map(({ line, l }) => lineRow(scene, s, line, l));
    return h("div", { class: "scene" }, head, cast, cgRangeBar(scene), ...(lines.length ? lines : [h("div", { class: "muted small", style: "padding:10px" }, "（沒有符合的行）")]));
  }
  function drawScenes() {
    const generic = issues.filter((i) => i.scene == null);
    scenesPane.replaceChildren(
      ...(generic.length ? [h("div", { class: "card" }, generic.map((i) => h("div", { class: "note " + i.level }, (i.level === "error" ? "✖ " : "⚠ ") + i.message)))] : []),
      suggestPanel(),
      h("datalist", { id: "locs" }, [...new Set([...data.known_locations, ...bible.locations.map((e) => e.id)])].map((v) => h("option", { value: v }, labels.locs[v] || ""))),
      h("datalist", { id: "bgms" }, [...new Set([...data.known_bgm, ...bible.bgm.map((e) => e.id)])].map((v) => h("option", { value: v }, labels.bgms[v] || ""))),
      h("datalist", { id: "cgs" }, [...cgDefined].map(([v, name]) => h("option", { value: v }, name))),
      ...doc.scenes.map(sceneCard));
  }
  function drawAll() { drawIssues(); drawSource(); }

  const prev = number > 1 ? h("a", { href: `#/book/${bookId}/ch/${number - 1}` }, "← 上一章") : "";
  const next = book.chapters.some((c) => c.chapter_no === number + 1) ? h("a", { href: `#/book/${bookId}/ch/${number + 1}` }, "下一章 →") : "";
  const bar = h("div", { class: "editor-bar" }, h("strong", {}, `第 ${number} 章　${chapter.title}`), statusChip, issueChip, h("span", { class: "grow" }),
    h("label", { class: "small" }, h("input", { type: "checkbox", onchange: (e) => { onlyFlagged = e.target.checked; drawScenes(); } }), " 只看 ? 與有提醒的行"),
    prev, next, saveBtn, h("button", { onclick: () => save("reviewed") }, "存檔並標為已校對"));
  ctx.view(bar, h("div", { class: "editor" }, sourcePane, scenesPane));
  drawAll();
}

/* ---------------------------------------------------------------- 設定 */
