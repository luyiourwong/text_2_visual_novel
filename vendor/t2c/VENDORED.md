# vendor/t2c

從 [text2comics](https://github.com/yamasoo/text2comics)（MIT）複製的 `t2c` 套件。**不要直接修改這裡的檔案**；要改就回 text2comics 改、提交、再跑 `python tools/sync_t2c.py`。

## 來源

- 本機來源：`E:\text2comics`
- commit：`bca9405eb9e13cc5da9b2456ba7467da4b34a199`
- commit 日期：2026-12-02
- 套件版本：`1.22.0`
- 同步時工作區：無
- 目錄 digest：`33f13533c015067b012affbeac930958ea1077558a564e030daa76f9c4574364`
- 授權：MIT，`LICENSE` 一併保留。
- 這份檔案由 `tools/sync_t2c.py` 產生，不要手改。

## 檔案

內容取自 commit，所以換行是 LF；說明欄是模組 docstring 的第一行（自動抓，不手寫）。

| 檔案 | 原路徑 | SHA-256 | 說明 | 修改 |
|---|---|---|---|---|
| `LICENSE` | `LICENSE` | `23fabeb72b973a0d12a1bd5993fb9a369a6875d27c2edc3590d7a76ee31369c4` | 授權全文 | 無 |
| `__init__.py` | `t2c/__init__.py` | `b0235403e0e366066bfd3dde604e23b33752898e8a7b1a9181d9e8f5f1850903` | text2comics 核心：不依賴網頁框架（只用標準函式庫、PyYAML、Pillow），之後可以整包放進 Novel Studio 或其他專案 | 無 |
| `adapt.py` | `t2c/adapt.py` | `9bb73694f1677c32ad648636094b1fbdfd27726c57334c23719befe6937a7732` | 文字端流程（S5）：小說一章 → 改編規劃 → 漫畫劇本 → 分鏡 JSON | 無 |
| `annotate.py` | `t2c/annotate.py` | `17d55a58609751eae75f5c6ecca2f5ba9903300d774f161a256f43cbefa41b73` | 切對話（N3）：小說一章 → 場 → 旁白／對話／演出，每一句都回指原著的段落（source_para） | 無 |
| `bible.py` | `t2c/bible.py` | `0a53ea9a7cc70b07803d88dd78b88ec7b99fb911925e885e7b0178d86ac707a9` | 視覺聖經（S6）：從小說抽角色與地點 → look_en 草稿 → 人工確認 → 定裝圖 → 服裝矩陣 | 無 |
| `bible_check.py` | `t2c/bible_check.py` | `12613a532c4cbbedb016e2cf4540457e8adbcc1951b016f93ad7d9a91ee44528` | 視覺聖經的規則檢查（S6）：角色卡、地點卡、掃描結果 | 無 |
| `bible_prompts.py` | `t2c/bible_prompts.py` | `b759b408d3c75f7c25574fa633a5e5eb60874832a9048cb031428e68fdd74f13` | 視覺聖經抽取的提示詞（S6）：原著 → ① 掃描（每章一次）→ ② 成卡（每個角色、地點一次） | 無 |
| `cast.py` | `t2c/cast.py` | `ddb8f2b7b87a3a4ae0d486bda65a071f9906af38e0f4265d4e70c6caadb4aebf` | 角色解析（微5／docs/06 決策 D9–D12）：名字、別名或 id → 角色 id，全專案只有這一份 | 無 |
| `check.py` | `t2c/check.py` | `c88942a1b53d1b364e2a1d94fd95ef801f6ef6e69d47154b4c9b2605d6a0d1af` | LLM 輸出的驗證（S5）：改編規劃、分鏡頁 | 無 |
| `comfy.py` | `t2c/comfy.py` | `10ce8eed1c9cf57987922f24b93fbe07e1a4b6cb600ef2f81e289e378f0a21dc` | 最小的 ComfyUI API 客戶端（只用標準函式庫） | 無 |
| `compile.py` | `t2c/compile.py` | `4010e430a62c925d302a0c318b205c3607b60abf1f8a95fbd2e8102ec7fa3027` | 分鏡 JSON → 每一格的 MOSS-Image layout prompt | 無 |
| `compose.py` | `t2c/compose.py` | `ffcfe45d617393149642c0f875dcbed6a4300159615a7678752e47aed3063ad8` | 組版：把每格選好的圖裁進格子、畫框、排成一整頁 PNG | 無 |
| `default_config.json` | `config.example.json` | `1f8dbcd36d300e614cdbca0e24abafb5221dda469b91cec4a331d18cb3e0644c` | 授權全文 | 無 |
| `effects.py` | `t2c/effects.py` | `f380cb1ce84de09c893a943213f6723e0afc366490b173e17c8580d5d8088d40` | 程序化漫畫效果線（集中線 Focus Lines ＋ 速度線 Speedlines） | 無 |
| `export.py` | `t2c/export.py` | `503ca8c7de9e914edf679105162bdf9c744dc239161ef903c8fe040b07a4fb9c` | 輸出：把 pages/chNNN/pNNN.png 打包成 PDF 或 CBZ（日式右翻） | 無 |
| `finish.py` | `t2c/finish.py` | `455124a1d75835696cc4afa9c4988e7bc0eeabbdb2a06bf525d3bba027ca7ecc` | 漫畫組版後處理：限定色碼表（Palette）與程序化漫畫網點（Screentone） | 無 |
| `gpu.py` | `t2c/gpu.py` | `6324a72149f1c2dce516eaebd97f2e304105dc4379128414714f6bd25019e1b7` | VRAM 排程（S7）：本機 llama.cpp 與 ComfyUI 不要同時佔 GPU | 無 |
| `importer.py` | `t2c/importer.py` | `14ca53734722828fc349b9d4229f54d32f014a0a34056fb824561a83dbbe9ae8` | 整本小說匯入 → 自動切章，寫成專案的 `source/chNNN.txt`（N2） | 無 |
| `layout.py` | `t2c/layout.py` | `6ab5d49d5a99e3bc6e47ede6bff7899a5de023a8032a0fc9a37b47e945955542` | 頁面模板、格子尺寸、MOSS-Image 的 bbox 換算 | 無 |
| `letter.py` | `t2c/letter.py` | `7f21f9d9aa46065996352f04b7ea434cc62f353f156fca3e889ec9072ebdf2f3` | 嵌字：對話框、尾巴、直排繁中、避開臉部、狀聲詞 | 無 |
| `llm.py` | `t2c/llm.py` | `a14fafe0f1778a4fce1029dd2b65d117496ed13e6aaa265dec4f1930afaa4f49` | LLM 連線（S4）：OpenAI 相容的 Chat Completions，DeepSeek、llama.cpp（llama-server）都適用 | 無 |
| `look.py` | `t2c/look.py` | `8b7dbe946a81c36ec48f46f8a9c5f0f9289300769a27c76c2e5652b6c9aba1ee` | 角色外觀的分段（docs/06 決策記錄 D4、docs/07 微調簡報步驟 2、docs/reports/01 的「卡片要分八段」） | 無 |
| `modelhub.py` | `t2c/modelhub.py` | `b66ea38c53030788dd9984a8131dc257ceeacc6659dee6ca216812d53719201f` | 模型中心（F7）：推薦模型清單、斷點續傳下載、刪除、掃描自訂模型 | 無 |
| `project.py` | `t2c/project.py` | `f8526c95ce8c7e84ea86c00d9383579b1cb057e22a8c593cba95b52f7c76754d` | 漫畫專案資料夾的讀取：project.yaml、視覺聖經（角色、地點）、分鏡 JSON | 無 |
| `prompts.py` | `t2c/prompts.py` | `230b88cbb72a2b9843f03ecdc4390d7acbc0bdbda0823ae2e53115b289445e0d` | 文字端三階段的提示詞（S5）：改編規劃 → 漫畫劇本 → 分鏡 JSON | 無 |
| `qa.py` | `t2c/qa.py` | `dfa136a16c5ea1c162de577a9c336c7afa358345045e6695c4ad257ef2d7a5e4` | 自動校對的結果檔（V6）：build/qa/chNNN.json | 無 |
| `render.py` | `t2c/render.py` | `72901cb6744bdbc958e55d0c7bc88c3d3f996931d39ec20d9e8f90166c8c9203` | 逐格出圖（S7）：compile_chapter 的工作 → ComfyUI → renders/chNNN/<格 id>_s<seed>[_<預設>][__<profile>].png | 無 |
| `reverse.py` | `t2c/reverse.py` | `4da1c1422b0c31585156c5b85571e57f962bec3995cfe4349152b64747753869` | N5 反推（排程層）：完成的稿子 → 逐章抽取 → 本機累積 → 視覺聖經草稿 | 無 |
| `script.py` | `t2c/script.py` | `00ad9dc3102d5319b8c55f8487fd00a1162e91bd451e526fe8c324938f71a471` | 漫畫劇本 `script/chNNN.md` 的解析與檢查（S5） | 無 |
| `settings.py` | `t2c/settings.py` | `3d5d850a82bc9f3e327988d5439191f02b31aff9852a6a346c25548c054d6f54` | 工具本身的設定：config.json（不進版控）；沒有就用 config.example.json | 無 |
| `stale.py` | `t2c/stale.py` | `b6fc2d20f198133a2816dbc11b462ca783228797aafcc18e05ca89fb102ac700` | 帳單軌（docs/reports/01_build_book_flow.md、docs/06 D1）：哪幾格因為卡片或畫風改了而過期 | 無 |
| `styles.py` | `t2c/styles.py` | `c4191d4c0270830acb12cc03320e3db37882481a10471c4847aa8f796a6209ce` | 畫風預設集（N5）：黑白／彩色／美式三組，style、meta 與文字端的畫風描述（look）只有這一份來源 | 無 |
| `tagcomplete.py` | `t2c/tagcomplete.py` | `67f911d553bb0f51b159dbf57a3e831e19c8e8a82dba8fdf64425a58bc661a0f` | 繪圖 Prompt 即時標籤補全（類 sd-webui-tagcomplete-neo） | 無 |
| `vision.py` | `t2c/vision.py` | `6b8bf0cd11792d12b9f3f664ddf14580dcbbf78ec86f0ad19f4412f5e2ded630` | 看圖校對（V6b）：用看得懂圖的模型（llama.cpp 跑 Qwen3-VL、Gemini…）檢查每張候選圖，再算分數排序 | 無 |
| `workspace.py` | `t2c/workspace.py` | `0851fe00e8b5515d696f0201c371bc208ab4374c4d2c2ea1fe64ee25be6db780` | 介面與命令列共用的專案操作（S7）：總覽、新建專案、讀寫原著／規劃／劇本／分鏡、每格的出圖狀態、加畫用的新 seed | 無 |

## 資料檔

套件自帶的出圖資料，`t2c/data/` 原樣搬過來。`layout.load_pages()` 與 `comfy.load_workflow()` 讀的就是這裡；檔案不在就整條出圖線停擺。

| 檔案 | 原路徑 | SHA-256 |
|---|---|---|
| `data/anima.api.json` | `t2c/data/anima.api.json` | `4f42a2ed180e6b9a6933a5b92d0b44d997d42bade38e89650a01dcd7831e4ad5` |
| `data/anima.ui.json` | `t2c/data/anima.ui.json` | `3c63c92d7c20eb7c6d49996dea84ee02d9f6cd957b7b9a7c0ebc43a5580e5df7` |
| `data/comic_palettes.json` | `t2c/data/comic_palettes.json` | `97bb3083eff6b86bebe92a177cc5993042cf419b53c0ccfbd1700f01515fbafb` |
| `data/moss_layout.api.json` | `t2c/data/moss_layout.api.json` | `58404479602a3693b942dd73c4537ab40a2044664e9d46ba9f34ffdde58b786a` |
| `data/moss_layout.ui.json` | `t2c/data/moss_layout.ui.json` | `2042f91f00ff140500a20cc109c249d56b926e67d9530b47b1480912a48324ed` |
| `data/pages.json` | `t2c/data/pages.json` | `bd32b245727e968ddd97c8428dfe5705af73b5ca7b32e0d6d18eff822634af7c` |
| `data/styles.json` | `t2c/data/styles.json` | `34146fad41614dbca67e90fa4a17ed895ca21c234dde02545e6927abb4d8e543` |
| `extra/__init__.py` | `t2c/extra/__init__.py` | `e4c8720c97ed12d10d011496126e553b306ad72c61442f95764cbbbeadbe3e18` |
| `extra/face_detect.py` | `t2c/extra/face_detect.py` | `5093be8dc37693d8acaf7e54d6a3f6dce58aad3cac1c442e217e5aac9662b6aa` |

## 沒有搬過來的東西

- `t2c/vendor/`：不搬第二份 fekit（整合計畫的風險 R5）。

## 更新流程

1. 在 text2comics 改 `t2c/`，跑它的測試，提交。
2. 在這裡跑 `python tools/sync_t2c.py`。
3. 它會重寫這份檔案，然後自動跑 `tools/comic_check.py`；綠燈才提交。

同步讀的是 commit，不是工作區。text2comics 有未提交的修改時，這裡搬的仍是最後一次提交；
上面「同步時工作區」那一行會寫出來。
