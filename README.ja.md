<div align="center">

<img src="frontend/public/mark.svg" width="84" height="84" alt="AgentDemo Logo" />

# AgentDemo

**ローカルファーストな個人向け AI メモリワークスペース**

ドキュメント・会話・長期記憶・根拠付き本文ナレッジマップ・承認制ツール実行をひとつの追跡可能なワークスペースに統合。<br />
**API キーなし**でもテキストの取り込み、原文引用による回答検証、知識グラフから元文への逆引きが可能です。

<p>
  <a href="README.md">简体中文</a> ·
  <a href="README.en.md">English</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <strong>日本語</strong>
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
  <a href="#主な特徴">主な特徴</a> ·
  <a href="#利用形態の比較">利用形態</a> ·
  <a href="#システムアーキテクチャ">アーキテクチャ</a> ·
  <a href="#クイックスタート">クイックスタート</a> ·
  <a href="#api-キー不要の-5-分間体験">5 分間体験</a> ·
  <a href="#リポジトリ構成">構成</a> ·
  <a href="docs/README.md">ドキュメント</a> ·
  <a href="CHANGELOG.md">変更履歴</a>
</p>

</div>

---

> [!TIP]
> **API キー不要ですぐに開始**：初期状態では外部 LLM・Web 検索・リモート中継はいずれも無効です。テキスト取り込み、原文ハイライト付きのローカル抜粋 Q&A、本文ワードクラウド・関係グラフをそのまま利用でき、生成回答が必要なときだけ自分のクラウドまたはローカルモデルを接続できます。
>
> *ドキュメント言語について：開発者向けセットアップやプロトコル仕様（[getting-started.md](docs/development/getting-started.md)、[components.md](docs/reference/components.md) 等）は英語、デスクトップ・サーバー・ワークスペースの詳細ガイドは主に簡体字中国語で提供されています。*

## 主な特徴

| 機能領域 | 主な内容 |
| --- | --- |
| **ローカルファーストな記憶ワークスペース** | TXT・Markdown・テキスト抽出可能な PDF を取り込み、スペースと出典タグで版管理。キーワード検索、任意構成の pgvector ベクトル検索、自動長期記憶要約を組み合わせ、すべての回答から原文を確認できます。 |
| **根拠付き本文アトラス・ワードクラウド** | 本文からエンティティのワードクラウドと有向関係グラフをバッチ抽出し、**明示的な記述（実線）**と**同一段落の共起（破線）**を明確に分離。家系の手がかり、在任期間フィルター、単一出典モード、最大 8 文書の横断比較ビューを備えています。 |
| **文書横断リンク検索（2.3.3）** | 本文の明示関係や `[[文書名]]` / `《文書名》` の参照をたどり、次の文書から根拠となる原文をペアで取得してモデルへ渡します。直近の文脈を引き継ぐ追質問や、バックグラウンドタスク再試行時の版・位置再検証にも対応。 |
| **承認・監査付きツール実行と MCP 連携** | LangGraph で実行フローを統制しつつ、ローカルプラグイン・Web 検索・Fetch MCP・GitHub MCP のすべてを `ToolExecutor` 経由に統一。スキーマ検証、承認カード、タイムアウト、出力上限、監査ログ記録を徹底しています。 |
| **柔軟なモデル接続とコンテキスト上限管理** | Chat Completions / Responses / Messages 各プロトコルに対応。複数サービス比較、キー不要のローカルループバック LLM、サービスごとの入力文字数上限（`context_max_chars`）を設定可能です。 |
| **バックグラウンド実行・定期スケジュール・共有** | リース管理とハートビートを備えた永続バックグラウンドタスクおよび単発／間隔／日次スケジュールを搭載。Windows 版の一時ゲスト共有や、Linux ホスト向け独立マルチアカウントサーバーにも対応しています。 |

## 利用形態の比較

| 利用形態 | おすすめの用途 | 起動・導入方法 | アカウントとデータ範囲 | 外部 API キー |
| --- | --- | --- | --- | --- |
| **Windows 個人ワークスペース** | 1 台の PC での日常利用・デスクトップとブラウザの併用 | 検証済み `AgentDemo-Setup.exe` を導入し、**AgentDemo** または **AgentDemo 网页版** を起動 | 現在の Windows ユーザーに自動紐付け（登録不要・起動パスワード設定可） | 不要（任意） |
| **独立アカウントサーバー** | 複数端末からの継続利用・信頼できるメンバー別のアカウント運用 | Linux x86-64 + Docker Compose（[`deploy/server`](deploy/server/README.md)） | 独立した PostgreSQL を使用し、管理者が CLI でアカウント作成（完全分離） | 不要（任意） |
| **一時リモートゲスト共有** | 別ネットワークのゲストに資料検索やグラフを短時間試してもらう | Windows 版「ワークスペース設定 → リモートアクセス」 | 1 回限りのセキュリティコードを発行。ゲストは独立した一時領域のみ利用 | 不要（任意） |
| **ソースコードからの開発** | 機能開発、プラグイン作成、MCP カスタマイズ、テスト実行 | ソースチェックアウト + `Start-AgentDemo.ps1` またはホットリロード開発 | ローカル PostgreSQL 16 + pgvector、ローカルアカウントでサインイン | 不要（任意） |

## システムアーキテクチャ

AgentDemo は**認可チェック（API 層）**、**状態遷移と計画（LangGraph ランタイム層）**、**安全確認と監査（`ToolExecutor` 層）**の 3 つの境界を厳密に分離し、対話ストリーミングとバックグラウンドタスクで共通ランタイムを利用します。

```mermaid
flowchart TB
    subgraph clients["クライアント入口"]
        win["Windows デスクトップ / ローカルブラウザ"]
        srv["独立アカウントサーバー Web"]
        guest["独立ゲストページ · 一時分離領域"]
    end

    subgraph api["API・アクセス制御 · FastAPI"]
        route["REST API・SSE ストリーム · 認証と所有権チェック"]
        vgate["専用ゲストゲートウェイ · ワンタイムコード"]
    end

    subgraph core["ランタイム統制"]
        rt["AgentRuntime · LangGraph 状態グラフ"]
        sched["TaskScheduler · キュー / リース / 定期実行"]
    end

    subgraph cap["コア機能層"]
        rag["RAG · 記憶要約 · 本文アトラス・リンク検索"]
        gw["ModelGateway · マルチプロトコル接続"]
        exec["ToolExecutor · 検証 / 承認 / タイムアウト / 監査"]
    end

    subgraph infra["ストレージ・拡張機能"]
        db[("PostgreSQL 16 + pgvector")]
        llm["外部 API またはローカルループバック LLM · 任意"]
        tools["ローカルプラグイン · Web 検索 · Fetch / GitHub MCP · 任意"]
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
    exec -.->|"ツール実行・承認監査ログ"| db
    gw --> llm
    exec --> tools
```

<details>
<summary>主要なストリーミング API と SSE イベント仕様</summary>

- メインチャットストリーム：`POST /api/conversations/chat/stream`
- ツール承認後の継続実行：`POST /api/conversations/chat/confirm/stream`
- 公開 SSE イベント：`status` / `plan` / `tool_call` / `tool_result` / `token` / `done` / `error`
- 詳細は [コンポーネントとプロトコル仕様（英語）](docs/reference/components.md) およびオフライン [プロジェクト解説 HTML（簡体字中国語）](docs/AgentDemo-项目介绍.html) を参照してください。

</details>

## クイックスタート

### 1. Windows デスクトップ（ローカル個人ワークスペース）

1. ローカルで検証済みの `AgentDemo-Setup.exe` からインストールするか、[Windows ビルド・構成ガイド](docs/desktop/architecture.md) を参考にソースからインストーラーを作成します（本リポジトリにはソースコード・サンプル・ドキュメントのみ収録しています）。
2. デスクトップの **AgentDemo** または **AgentDemo 网页版** をダブルクリックして起動します。両者は同じワークスペースを共有し、アカウント登録なしで利用できます（起動パスワード設定可）。ウィンドウを閉じてもシステムトレイから復帰・終了できます。
3. 同梱の [サンプル点検ログ](examples/README.md) を試すか、ナレッジマップの試作グラフ機能を開きます。生成回答を使う場合は、入力欄横のモデルメニューから [モデル設定](docs/desktop/model-services.md) を開いてください。

> 詳しい操作手順は [Windows 利用ガイド](docs/desktop/guide.md) を参照してください。

### 2. 独立アカウントサーバーの構築（Linux + Docker Compose）

複数デバイスから同一ワークスペースへ長期ログインしたい場合は、自前の Linux x86-64 ホストに独立サーバーを構築できます（Docker Engine 28+、Compose、Python 3.11+ が必要）。安定版 `run` ブランチのチェックアウト先で次を実行します：

```sh
cd deploy/server
python3 init.py
docker compose up --build --detach --wait
docker compose exec app python -m app.server create-user reader
```

サーバー上で `http://127.0.0.1:8787/` を開くか、他端末からは [SSH ポートフォワーディングまたはプライベート HTTPS リバースプロキシ](deploy/server/README.md#从另一台电脑打开) 経由で接続します。サーバーは独自のデータベースを持ち、**デスクトップ版のデータとは自動同期されません**。詳細は [サーバー運用ガイド](deploy/server/README.md) および [検証記録](docs/development/server-verification.md) をご覧ください。

### 3. 一時リモートゲスト共有（Windows デスクトップ版）

個人ワークスペースは既定でローカルループバックのみ待ち受けます。別ネットワークのゲストを短時間招待する場合は、Windows 版の **ワークスペース設定 → リモートアクセス** から有効化します：

- 既定は **Cloudflare Quick Tunnel**。必要に応じて Windows 標準 OpenSSH を使う [tunnl.gg または localhost.run](docs/desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址) や、自前の HTTPS トンネルへ切り替えられます。
- 有効化前に公開時間・ゲスト用モデル・外部送信先を確認し、**ゲスト URL とワンタイムコードは別々の経路で共有**してください。
- ゲストは自分専用の一時スペースのみ利用でき、個人の知識ベースやローカルツールにはアクセスできません。ポート `5173`、`8000`、およびデータベースポートをトンネル先へ指定しないでください。
- 詳細は [リモートアクセスとデータ境界](docs/desktop/remote-access.md) および [ソースからのゲスト単独起動](docs/desktop/remote-access.md#从源码单独运行访客入口) を参照してください。

### 4. ソースコードからの起動（開発者向け）

初回は [初回セットアップガイド（英語）](docs/development/getting-started.md#first-installation) に従い、PostgreSQL 16 + pgvector、専用 DB ロール、非公開の `backend/.env`、マイグレーション、ロック済み Python / Node 依存パッケージ、フロントエンド本番ビルドを準備してください。**ソース実行ではアカウントログインを使用します。**

準備完了後、リポジトリルートから事前チェックと起動を行います：

```powershell
.\Start-AgentDemo.ps1 -Check
.\Start-AgentDemo.ps1
```

ブラウザで `http://127.0.0.1:5173/` を開きます。モデルや MCP の接続は [モデル設定](docs/development/getting-started.md#model-configuration) を参照し、外部サービス有効化前に [外部送信先とデータフロー確認](docs/desktop/api-review.md) を行ってください。

## API キー不要の 5 分間体験

リポジトリ内の合成サンプル（`examples/`）を使い、API キーを設定せずに主要機能を試せます：

1. **文書横断リンク検索**：同一スペースに [`架构说明.txt`](examples/graph-context/架构说明.txt) と [`值班名册.txt`](examples/graph-context/值班名册.txt) を取り込み、「ローカル抜粋」モードで「北岸サービスが依存するサービスの担当者は誰か（`北岸服务所依赖的服务由谁负责？`）」と質問すると、2 文書の連動根拠を確認して原文ハイライトへ移動できます。詳細は [リンク検索ガイド](docs/memory-workspace/graph-context.md) および [サンプル一覧](examples/README.md#跨文档检索)。
2. **厳密なチケット番号照合と試作グラフ**：[2 つの合成点検ログ](examples/README.md#按工单查原文) で `TK-7810` と `TK-78101` の厳密な識別や存在しない `TK-7819` の欠落表示を確認できるほか、ナレッジマップの試作機能で即座に関係図を試せます。

<details>
<summary>記憶ワークスペース・本文アトラスの個別ガイド一覧を展開（全 10 ガイド・検証記録、簡体字中国語）</summary>

| シナリオ | ガイド・ハンズオン | 設計・実験・検証記録 |
| --- | --- | --- |
| 文書横断リンク検索とバックグラウンド再開 | [依存先担当者の横断検索](docs/memory-workspace/graph-context.md) | [比較実験と制限事項](docs/memory-workspace/graph-context-verification.md) |
| 人物から家系・器物・地方史をたどる | [《沿海紀事》演習](docs/memory-workspace/field-notes.md) | [検証とロールバック](docs/memory-workspace/field-notes.md#验收记录) |
| 紋章・家訓・同名項目の出典確認 | [《潮汐手札》演習](docs/memory-workspace/house-clues.md) | [実装方針とチェック結果](docs/memory-workspace/house-clues.md#实现与取舍) |
| 家系間の関係（同盟・宣戦）と領地 | [書簡サンプル演習](docs/memory-workspace/family-links.md) | [検証記録](docs/memory-workspace/family-links.md#验证记录) |
| 時代別の役職・在任履歴の確認 | [特定時期の役職照合](docs/memory-workspace/tenure.md) | [検証記録](docs/memory-workspace/tenure.md#验证记录) |
| 単一出典による同名人物の切り分け | [単一文書限定と版確認](docs/memory-workspace/single-source.md) | [テストとロールバック](docs/memory-workspace/single-source.md#验证记录) |
| 検索をまたいだ文書比較（最大 8 件） | [複数資料の並列比較](docs/memory-workspace/comparison.md) | [抜粋手法と検証](docs/memory-workspace/comparison.md#验证记录) |
| 本文ワードクラウド・関係図・経路根拠 | [本文からの人物・家系・地名探索](docs/memory-workspace/body-atlas.md) | [実装・性能検証記録](docs/memory-workspace/body-atlas-verification.md) |

</details>

## セキュリティとデータ境界

> [!IMPORTANT]
> **「ローカルファースト」は、会話・資料・タスク・ツール監査ログを自身のアプリとデータベースで保持することを意味します。**外部チャットモデル、Embedding、リランカー、Web 検索、MCP、またはリモート中継を明示的に有効化した場合は、該当リクエストが選択した提供元へ送信されます。

- **既定ループバック待受**：個人用 API・開発サーバー・PostgreSQL はループバックのみ公開し、ゲスト共有は起動時オフで再起動後も自動再開しません。
- **承認ゲートと監査ログ**：ローカルファイル読取・Web 取得・外部 MCP ツールはすべて `ToolExecutor` を通過し、検証・承認確認・監査保存が行われます。
- **脆弱性報告**：外部サービス有効化前に [サードパーティ通信確認](docs/desktop/api-review.md) を参照してください。セキュリティ上の問題は公開 Issue にせず、[SECURITY.md](SECURITY.md) に従い非公開で報告してください。

## リポジトリ構成

| ディレクトリ | 役割 |
| --- | --- |
| [`backend/`](backend/) | FastAPI、LangGraph ランタイム、RAG、本文アトラス、DB マイグレーション、テスト。[`app/remote/`](backend/app/remote/) にゲストゲートウェイを分離 |
| [`frontend/`](frontend/) | React 19 + TypeScript ワークスペース、[`src/guest/`](frontend/src/guest/) 独立ゲスト画面、ブラウザ QA スクリプト |
| [`desktop/`](desktop/) | Windows WebView2 クライアント、インストーラー、パッケージ化とアップグレード検証 |
| [`plugins/`](plugins/) · [`mcp/`](mcp/) | ローカルツールプラグインおよび独立 Fetch MCP 実行環境 |
| [`config/`](config/) · [`examples/`](examples/) | 設定テンプレート、合成サンプル資料、Caddy / Cloudflare トンネル設定例 |
| [`deploy/server/`](deploy/server/) | 独立アカウントサーバーの Dockerfile、Compose 構成、テンプレート、リバースプロキシ例、復旧検証 |
| [`scripts/`](scripts/) · [`.github/`](.github/) | 起動スクリプト、オフラインリンク検証スクリプト、コントリビューションテンプレート、GitHub Actions CI |
| [`docs/`](docs/README.md) | 利用ガイド、技術リファレンス、検証記録、プロジェクト解説 HTML、[アーカイブ](docs/archive/README.md) |

## ドキュメントと開発ガイド

| カテゴリ | 主なリンク |
| --- | --- |
| **導入・運用** | [Windows ガイド](docs/desktop/guide.md) · [モデル設定](docs/desktop/model-services.md) · [リモートアクセス](docs/desktop/remote-access.md) · [サーバー構築](deploy/server/README.md) · [検証と制限](docs/desktop/verification.md) |
| **設計・拡張** | [ホットリロード開発](docs/development/getting-started.md#development) · [コンポーネント仕様](docs/reference/components.md) · [Agent・検索・承認設計](docs/agent/modernization.md) · [MCP 設定](docs/reference/components.md#mcp-connections) · [プラグイン作成](docs/development/plugin-authoring.md) |
| **記憶・検索研究** | [ナレッジマップ設計](docs/memory-workspace/knowledge-map.md) · [中国語検索評価](docs/memory-workspace/automatic-memory.md) · [参考製品調査](docs/memory-workspace/research.md) · [構成変更と旧パス](docs/development/repository-layout.md) |
| **テスト・運用ルール** | [テスト戦略](docs/development/testing-strategy.md) · [コントリビューション](CONTRIBUTING.md) · [協業ルール](AGENTS.md) · [キャッシュ管理](docs/desktop/cache.md) · [サードパーティ表記](desktop/NOTICE.md) |

> [!NOTE]
> **ブランチ運用とリリース方針**：開発ブランチは `test`、安定ブランチは `run` です。すべてのプッシュは対象コミット SHA の [Quality ワークフロー](.github/workflows/quality.yml) を通過してから `run` へ統合します。既存環境を更新する前に必ず [データと設定をバックアップ](docs/desktop/architecture.md#验证与恢复) し、個人設定・データベース・モデル重み・トンネル認証情報・ビルド成果物を Git に含めないでください。

---

<div align="center">

[ドキュメント一覧](docs/README.md) · [プロジェクト解説（HTML）](docs/AgentDemo-项目介绍.html) · [変更履歴](CHANGELOG.md) · [貢献ガイド](CONTRIBUTING.md) · [セキュリティ](SECURITY.md)

</div>
