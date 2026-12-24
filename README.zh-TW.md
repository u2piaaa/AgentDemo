<div align="center">

<img src="frontend/public/mark.svg" width="84" height="84" alt="AgentDemo Logo" />

# AgentDemo

**本機優先的個人 AI 記憶工作區**

將資料、對話、長期記憶、正文知識圖譜與受控工具執行整合於同一處可追溯的工作區。<br />
無需模型金鑰即可匯入文字、依原文摘錄核對依據，並從圖譜一鍵回到最初的句子。

<p>
  <a href="README.md">简体中文</a> ·
  <a href="README.en.md">English</a> ·
  <strong>繁體中文</strong> ·
  <a href="README.ja.md">日本語</a>
</p>

<p>
  <a href="https://github.com/u2piaaa/AgentDemo/actions/workflows/quality.yml?query=branch%3Arun"><img src="https://github.com/u2piaaa/AgentDemo/actions/workflows/quality.yml/badge.svg?branch=run" alt="Quality" /></a>
  <img src="https://img.shields.io/badge/version-2.3.3-6855DE?style=flat-square" alt="Version 2.3.3" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-LangGraph-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI + LangGraph" />
  <img src="https://img.shields.io/badge/React-19%20%2B%20Vite-61DAFB?style=flat-square&logo=react&logoColor=1f2937" alt="React 19 + Vite" />
  <img src="https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 16 + pgvector" />
  <img src="https://img.shields.io/badge/Protocol-MCP-5340B9?style=flat-square" alt="MCP" />
</p>

<p>
  <a href="#核心特色">核心特色</a> ·
  <a href="#使用方式比較">使用方式</a> ·
  <a href="#系統架構">系統架構</a> ·
  <a href="#快速開始">快速開始</a> ·
  <a href="#五分鐘免金鑰體驗">免金鑰體驗</a> ·
  <a href="#專案目錄結構">目錄結構</a> ·
  <a href="docs/README.md">文件總覽</a> ·
  <a href="CHANGELOG.md">更新紀錄</a>
</p>

</div>

---

> [!TIP]
> **免金鑰立即體驗**：安裝或啟動後預設不啟用任何外部模型、聯網搜尋或遠端中繼。您可以直接匯入本機文字、使用「本地摘錄」定位原句、瀏覽正文詞雲與關係圖，有生成式回答需求時再依需接入自己的雲端或本機模型。
>
> *文件語言說明：進階使用指南多以簡體中文撰寫，開發環境建置與協定參考文件（如 [getting-started.md](docs/development/getting-started.md) 與 [components.md](docs/reference/components.md)）以英文為主。*

## 核心特色

| 能力面向 | 核心體驗 |
| --- | --- |
| **本機優先記憶工作區** | 匯入 TXT、Markdown 與可擷取文字的 PDF，依空間與來源標籤管理修訂版本；結合關鍵字、向量檢索與自動長期記憶摘要，每段回答與引文皆可隨時回溯原文。 |
| **正文知識圖譜與主題詞雲** | 從文章正文分批萃取實體詞雲與有向關係圖，清楚區分**明確表述（實線）**與**同段共現（虛線）**；支援家族線索、歷史任職篩選、單篇限定以及最多 8 份資料的跨搜尋對照閱讀。 |
| **跨文件關聯檢索（2.3.3）** | 提問時沿正文關係或 `[[資料名]]` / `《資料名》` 明確引用跨文件補查下一份原文，成組保留兩份可回讀依據；支援部分緊鄰追問，背景任務重試時自動複核資料位置與版本。 |
| **受控工具執行與 MCP 生態** | 以 LangGraph 編排對話與工具流程，所有本機外掛、聯網搜尋、Fetch MCP 與 GitHub MCP 皆經由 `ToolExecutor` 統一執行參數驗證、使用者審批、逾時控制、輸出上限與稽核寫入。 |
| **自備模型與彈性上下文上限** | 相容 Chat Completions、Responses、Messages 協定；支援主／副服務、純本機迴路模型、多模型對照，以及依對話服務單獨設定輸入上下文字元上限（`context_max_chars`）。 |
| **背景任務、排程與彈性分享** | 內建持久化背景任務、一次性／間隔／每日定時排程與租約恢復；Windows 版提供一鍵開啟的隔離訪客入口，亦可在 Linux 主機獨立部署多帳號伺服器。 |

## 使用方式比較

| 使用方式 | 適用情境 | 入口與部署 | 帳號與資料歸屬 | 需要外部金鑰？ |
| --- | --- | --- | --- | --- |
| **Windows 個人工作區** | 單機日常使用、桌面端與瀏覽器無縫切換 | 安裝已核驗的 `AgentDemo-Setup.exe`，雙擊 **AgentDemo** 或 **AgentDemo 網頁版** | 本機獨立工作區，免註冊自動綁定目前 Windows 使用者（可另設啟動密碼） | 否（選填） |
| **獨立帳號伺服器** | 多裝置長期登入、為受信任成員分別建帳 | Linux x86-64 + Docker Compose（[`deploy/server`](deploy/server/README.md)） | 伺服器獨立 PostgreSQL，管理員於主機 CLI 建帳，各帳號嚴格隔離 | 否（選填） |
| **臨時遠端訪客入口** | 短時間邀請跨網路訪客體驗文件檢索與圖譜 | Windows 用戶端「工作區設定 → 遠端存取」 | 每次配發一次性安全碼，訪客僅能使用各自的臨時空間，與個人資料完全隔離 | 否（選填） |
| **原始碼開發與客製** | 二次開發、撰寫外掛、串接自訂 MCP 或執行測試 | 原始碼檢出 + `Start-AgentDemo.ps1` 或熱重載開發模式 | 本機 PostgreSQL 16 + pgvector，採本機帳號密碼登入 | 否（選填） |

## 系統架構

AgentDemo 明確劃分三道邊界：**API 層負責存取權限檢查**、**LangGraph 執行期負責規劃與狀態流轉**、**`ToolExecutor` 負責工具安全審批與稽核紀錄**；前台串流對話與背景排程任務共用同一套執行期。

```mermaid
flowchart TB
    subgraph clients["使用入口"]
        win["Windows 用戶端 / 本機瀏覽器"]
        srv["獨立帳號伺服器網頁"]
        guest["獨立訪客頁 · 臨時隔離空間"]
    end

    subgraph api["介面與權限閘道 · FastAPI"]
        route["REST API 與 SSE 事件流 · 驗證與資源歸屬檢查"]
        vgate["專用訪客閘道 · 一次性安全碼"]
    end

    subgraph core["執行期編排"]
        rt["AgentRuntime · LangGraph 狀態圖"]
        sched["TaskScheduler · 背景佇列 / 租約 / 排程派發"]
    end

    subgraph cap["核心能力層"]
        rag["RAG · 記憶摘要 · 正文圖譜與關聯檢索"]
        gw["ModelGateway · 多協定模型路由"]
        exec["ToolExecutor · 驗證 / 審批 / 逾時 / 稽核"]
    end

    subgraph infra["儲存與選用擴充"]
        db[("PostgreSQL 16 + pgvector")]
        llm["外部 API 或本機迴路模型 · 選用"]
        tools["本機外掛 · 聯網搜尋 · Fetch / GitHub MCP · 選用"]
    end

    win --> route
    srv --> route
    guest --> vgate
    route --> rt
    sched --> rt
    vgate --> rag
    rt --> rag
    rt --> gw
    rt --> exec
    rag --> db
    exec -.->|"工具呼叫與審批稽核"| db
    gw --> llm
    exec --> tools
```

<details>
<summary>檢視核心串流端點與 SSE 事件契約</summary>

- 主對話串流：`POST /api/conversations/chat/stream`
- 確認工具後繼續執行：`POST /api/conversations/chat/confirm/stream`
- 公開 SSE 事件契約：`status`、`plan`、`tool_call`、`tool_result`、`token`、`done`、`error`
- 完整設計請參考 [模組與協定文件](docs/reference/components.md) 與離線版 [專案全解（HTML）](docs/AgentDemo-项目介绍.html)。

</details>

## 快速開始

### 1. Windows 本機使用

1. 使用本機已核驗的 `AgentDemo-Setup.exe` 安裝，或依 [Windows 建置說明](docs/desktop/architecture.md) 從原始碼產生安裝程式（儲存庫僅提供原始碼、範例與文件）。
2. 雙擊桌面上的 **AgentDemo** 或 **AgentDemo 网页版**。兩者共用同一個個人工作區，免註冊即可進入並可加設啟動密碼；關閉視窗後仍常駐系統匣，可隨時恢復或完整結束。
3. 試用內附的 [合成檢修日誌](examples/README.md)，或在「知識圖譜」點選「試畫圖譜」。需要生成式回答時，從輸入框旁的模型選單開啟 [模型設定](docs/desktop/model-services.md)。

> 詳細安裝與操作步驟請見 [Windows 使用指南](docs/desktop/guide.md)。

### 2. 部署獨立帳號伺服器（Linux + Docker Compose）

若希望在多台電腦長期登入同一個工作區，可於自管 Linux 主機部署獨立帳號伺服器（需 Docker Engine 28+、Compose 與 Python 3.11+）。在穩定分支檢出目錄執行：

```sh
cd deploy/server
python3 init.py
docker compose up --build --detach --wait
docker compose exec app python -m app.server create-user reader
```

完成後可於主機本機瀏覽 `http://127.0.0.1:8787/`，其他裝置則透過 [SSH 連接埠轉發或私網 HTTPS 反向代理](deploy/server/README.md#从另一台电脑打开) 連線。伺服器擁有獨立資料庫，**不會自動同步桌面端資料**。完整設定與備份還原演練請見 [伺服器部署指南](deploy/server/README.md) 與 [實施與驗收紀錄](docs/development/server-verification.md)。

### 3. 開啟臨時遠端訪客存取（Windows 桌面版）

個人工作區預設僅監聽本機迴路位址。欲邀請其他網路的訪客短期試用，請於桌面端開啟 **工作區設定 → 遠端存取**：

- 預設採用 **Cloudflare 臨時位址**，亦支援手動切換為 Windows 內建 OpenSSH 的 [tunnl.gg 或 localhost.run 備用線路](docs/desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址)，或對接自管 HTTPS 隧道。
- 開啟前確認時長、訪客模型與第三方資料流向，啟用後請**透過不同管道分開發送訪客網址與一次性安全碼**。
- 訪客僅能存取各自的臨時空間，無法觸及個人資料庫、帳號或本機工具。切勿將隧道指向 `5173`、`8000` 或資料庫連接埠。
- 詳見 [遠端存取與資料邊界](docs/desktop/remote-access.md)；原始碼使用者亦可參考 [單獨啟動訪客入口](docs/desktop/remote-access.md#从源码单独运行访客入口)。

### 4. 從原始碼建置與啟動

開發者請先依照 [首次安裝指南](docs/development/getting-started.md#first-installation) 備妥環境（PostgreSQL 16 + pgvector、專用資料庫帳號、私有 `backend/.env`、資料庫遷移、鎖定版 Python／Node 相依套件與前端正式建置）。**原始碼部署採帳號密碼登入**。

初始化完成後，於儲存庫根目錄執行檢查與啟動：

```powershell
.\Start-AgentDemo.ps1 -Check
.\Start-AgentDemo.ps1
```

接著在瀏覽器開啟 `http://127.0.0.1:5173/`。設定模型、向量化、重排、聯網搜尋或 MCP 請見 [模型設定指南](docs/development/getting-started.md#model-configuration)，啟用外部服務前請先閱讀 [第三方呼叫與資料流核查](docs/desktop/api-review.md)。

## 五分鐘免金鑰體驗

儲存庫內建合成範例文本，無需任何 LLM 金鑰即可立即體驗核心功能：

1. **跨文件關聯檢索**：於同一專案空間匯入 [`架构说明.txt`](examples/graph-context/架构说明.txt) 與 [`值班名册.txt`](examples/graph-context/值班名册.txt)，選擇「本地摘錄」，提問「**北岸服务所依赖的服务由谁负责？**」，即可展開兩份關聯依據並跳轉至高亮原句。詳見 [關聯檢索練習](docs/memory-workspace/graph-context.md) 與 [範例說明](examples/README.md#跨文档检索)。
2. **精確工單比對與試畫圖譜**：匯入 [兩份合成檢修日誌](examples/README.md#按工单查原文) 測試 `TK-7810`、`TK-78101` 與缺項 `TK-7819` 的區隔表現，或在「知識圖譜」點選「試畫圖譜」直接體驗關係萃取。

<details>
<summary>展開檢視全部「記憶工作區與正文圖譜」專題演練（10 篇指南與驗證紀錄）</summary>

| 情境主題 | 指南與練習 | 實作、實驗與驗證 |
| --- | --- | --- |
| 跨文件關聯檢索與任務續接 | [試問服務下游由誰負責](docs/memory-workspace/graph-context.md) | [對照實驗與限制](docs/memory-workspace/graph-context-verification.md) |
| 從人物追查家族、器物與地方史 | [練習《沿海紀事》](docs/memory-workspace/field-notes.md) | [驗收與回退](docs/memory-workspace/field-notes.md#验收记录) |
| 家族詞雲、家徽、族語與同名條目 | [試讀《潮汐手札》](docs/memory-workspace/house-clues.md) | [實作取捨與檢查](docs/memory-workspace/house-clues.md#实现与取舍) |
| 家族往來（聯姻／宣戰）與封地地點 | [跟著一封信試用](docs/memory-workspace/family-links.md) | [驗證紀錄](docs/memory-workspace/family-links.md#验证记录) |
| 區分時任、曾任與現任歷史職務 | [核對人物於特定時期的職務](docs/memory-workspace/tenure.md) | [驗證紀錄](docs/memory-workspace/tenure.md#验证记录) |
| 依單篇出處釐清同名人物 | [只看此文與版本核驗](docs/memory-workspace/single-source.md) | [測試與回退](docs/memory-workspace/single-source.md#验证记录) |
| 跨搜尋多文件對照閱讀（最多 8 份） | [跨搜尋對照多份資料](docs/memory-workspace/comparison.md) | [選段方式與驗證](docs/memory-workspace/comparison.md#验证记录) |
| 正文詞雲、關係圖與沿途依據 | [從正文查詢人物、家族與地點](docs/memory-workspace/body-atlas.md) | [正文圖譜實作與驗收紀錄](docs/memory-workspace/body-atlas-verification.md) |

</details>

## 安全與資料邊界

> [!IMPORTANT]
> **「本機優先」代表對話、文件、任務與工具稽核皆由您自己的實例與資料庫保管**；當您主動開啟外部對話模型、Embedding、重排、聯網搜尋、MCP 或遠端臨時中繼時，相關查詢或文本片段會傳送至所選服務提供方。

- **預設僅監聽本機**：個人 API、開發伺服器與資料庫連接埠均限制於本機迴路；訪客分享預設關閉，重開機後不自動恢復。
- **工具審批與稽核**：本機讀檔、網頁抓取與外部 MCP 工具均經由 `ToolExecutor` 執行格式檢核、人工確認與稽核寫入。
- **隱私與弱點通報**：啟用外部服務前請先確認 [第三方呼叫核查](docs/desktop/api-review.md)；若發現權限越界或憑證風險，請依 [安全通報說明](SECURITY.md) 私下回報，勿公開揭露。

## 專案目錄結構

| 目錄 | 職責說明 |
| --- | --- |
| [`backend/`](backend/) | FastAPI、LangGraph 執行期、RAG 檢索、正文圖譜、資料庫遷移與測試；[`app/remote/`](backend/app/remote/) 獨立封裝訪客閘道 |
| [`frontend/`](frontend/) | React 19 + TypeScript 工作區、[`src/guest/`](frontend/src/guest/) 獨立訪客頁與瀏覽器驗收腳本 |
| [`desktop/`](desktop/) | Windows WebView2 用戶端、安裝程式、封裝腳本與升級驗證 |
| [`plugins/`](plugins/) · [`mcp/`](mcp/) | 本機工具外掛與獨立的 Fetch MCP 執行環境 |
| [`config/`](config/) · [`examples/`](examples/) | 可複製設定範本、合成試用資料與 Caddy／Cloudflare 隧道範例 |
| [`deploy/server/`](deploy/server/) | 獨立帳號伺服器映像檔、Compose 編排、設定範本、反代範例與還原檢查 |
| [`scripts/`](scripts/) · [`.github/`](.github/) | 啟動指令、離線文件連結檢查腳本、貢獻範本與 GitHub Actions 工作流程 |
| [`docs/`](docs/README.md) | 使用指南、技術參考、驗收紀錄、專案全解 HTML 與 [歷史歸檔](docs/archive/README.md) |

## 文件索引與開發協作

| 分類 | 推薦入口 |
| --- | --- |
| **使用與部署** | [Windows 使用指南](docs/desktop/guide.md) · [模型與服務設定](docs/desktop/model-services.md) · [遠端存取](docs/desktop/remote-access.md) · [伺服器部署](deploy/server/README.md) · [驗證與限制](docs/desktop/verification.md) |
| **架構與擴充** | [原始碼熱重載開發](docs/development/getting-started.md#development) · [模組與介面](docs/reference/components.md) · [Agent、搜尋與審批](docs/agent/modernization.md) · [MCP 設定](docs/reference/components.md#mcp-connections) · [外掛開發](docs/development/plugin-authoring.md) |
| **記憶與研究** | [知識圖譜設計](docs/memory-workspace/knowledge-map.md) · [中文檢索評測](docs/memory-workspace/automatic-memory.md) · [參考產品研究](docs/memory-workspace/research.md) · [目錄調整與舊路徑](docs/development/repository-layout.md) |
| **測試與規範** | [測試策略](docs/development/testing-strategy.md) · [參與貢獻](CONTRIBUTING.md) · [專案協作規則](AGENTS.md) · [統一清理目錄](docs/desktop/cache.md) · [第三方元件聲明](desktop/NOTICE.md) |

> [!NOTE]
> **分支與發布原則**：開發分支為 `test`，穩定分支為 `run`。每次推送皆需確認該提交對應的 [Quality 工作流程](.github/workflows/quality.yml) 結果，通過後方可合併至 `run`。升級既有工作區前請先 [備份資料與設定](docs/desktop/architecture.md#验证与恢复)，切勿將個人設定、資料庫、模型權重、隧道憑證或建置產物納入 Git。

---

<div align="center">

[文件總覽](docs/README.md) · [專案全解（HTML）](docs/AgentDemo-项目介绍.html) · [更新紀錄](CHANGELOG.md) · [參與貢獻](CONTRIBUTING.md) · [安全回饋](SECURITY.md)

</div>
