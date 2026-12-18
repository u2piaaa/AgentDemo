# 开发缓存清理与验证

## 日常清理

**只清空主工作树下 `.local/cleanup/` 里面的内容。请保留上一级 `.local`。** 电脑上只有安装版时，无需为此创建文件夹。

1. 等本机打包、浏览器验收、安装测试和其他开发检查结束。多个工作树共用这个清理入口。
2. 在工作树根目录运行 `python -B desktop/cache_paths.py --summary`，核对第一行指向主工作树的 `.local\cleanup`。命令报错、目录不符，或 `links`、`skipped` 不是零时，先停下并核对原因。盘点不会判断文件是否在用。
3. 在资源管理器打开已核对的路径，仅删除其中不再需要的文件或文件夹。遇到正在占用的文件，跳过它，等相关任务结束再处理。无需改系统权限。
4. 下次打包或验收会创建所需目录。清空构建缓存后，打包机需要重新下载和校验依赖，已安装的客户端与网页仍共用原来的工作区。

将旧文件移动到同一磁盘上的这个目录不会释放空间。确认不再需要后再清空。没有定时清理或启动时清理。不要上传缓存，其中可能有安装测试生成的临时账号、浏览器文件和诊断信息。

## 找到统一入口

在任一已关联的工作树根目录运行以下命令。第一条只输出统一清理目录，第二条额外盘点整个目录。两条都不会创建、移动或删除文件。

```powershell
python -B desktop/cache_paths.py --root
python -B desktop/cache_paths.py --summary
```

`files` 是可读到元数据的普通文件数，`bytes` 是这些文件的逻辑字节数。硬链接、压缩和回收站会影响实际可释放空间。`links` 是跳过的链接与重解析点数量，`skipped` 是其他无法盘点或正在变化的项目数。统计不列出单个文件名，也无法判断文件是否正在使用。

未带参数时仍输出所在工作树专用的子目录，供构建和验收使用。独立源码包或无法确认 Git 关联关系时，只使用当前检出目录下的 `.local/cleanup`。如果上级路径是链接或普通文件，工具会停止并提示检查位置。

## 交付前归档

各工作树都使用主工作树的同一个清理目录。已核对的旧文件按 `archive-日期/工作树/原相对路径` 整理，保留需要回查的目录层次。交付时只归档，不批量删除。需要释放空间时，由电脑使用者按上面的步骤手动处理。

- 先确认构建、验收、测试服务和临时转发均已结束。需要继续复测时，清单会标出仍被占用的子目录。正在使用的目录请保留到复测完成。
- 只归档已核实来源、可重建、未纳入 Git 的输出。遇到目录联接、符号链接、不明资料或冲突的目标文件，保持原状。浏览器个人配置、虚拟环境与可用的前端构建单独保留。
- 核对归档前后的文件数、大小及校验值。每次的具体清单留在主工作树 `.local/cache-records/`，可用它找回文件原来的位置。清单、安装包、验收报告和备份均在清理目录之外。

## 哪些文件可以放进来

| 目录 | 内容 | 清空后的影响 |
| --- | --- | --- |
| `archive-日期/`、`tool-cache-日期/` | 已核对的旧构建目录、测试下载、Python 字节码和工具缓存 | 旧缓存不再可复用 |
| `checks-日期/` | 临时验证记录、复测用安装包和测试输出 | 当次临时材料不可恢复 |
| `main/`、`wt-标识/` | 主工作树、各关联工作树的独立缓存 | 对应工作树下次使用时重建 |
| 上述工作树目录内的 `win-摘要/` | 下载副本、打包用解释器、校验清单、运行环境和压缩负载 | 下次生成安装包需要网络和构建工具 |
| 同一层的 `browser/`、`installer/` | 每次独立创建的网页测试样例和临时安装目录 | 正常完成后自动移除该次实例，异常中断时可能留下残件 |

**始终保留**个人资料、工作区、数据库、备份、配置、密钥、本机正在使用的模型、开发环境、正式安装包和验收证据。典型位置有 `.local/postgres`、`.local/memory-models`、`.local/backups`、`.local/releases`、`.local/desktop-qa`、`backend/.env` 和 Windows 用户目录。历史移动清单保存在主工作树的 `.local/cache-records/`，只在本机留存。

## 构建与复查

在任一工作树根目录执行以下命令，只会显示当前工作树的缓存位置。

```powershell
python -B desktop/cache_paths.py
```

普通仓库使用 `.local/cleanup/main`。Git 关联工作树从公共 Git 目录定位主工作树，用当前检出路径的摘要区分目录。源码压缩包、子模块或无法确认主工作树时，使用当前项目自己的清理入口。默认路径已有文件、符号链接或 Windows 目录联接时，脚本中止并报告位置。

- 按[打包说明](architecture.md#生成-windows-x64-安装包)运行。准备脚本、依赖锁、本机编码器或模型声明变化时，会自动选择新的构建目录。打包仍逐文件校验，已有文件校验失败会报错。只需在任务停止后移开对应的 `win-摘要` 目录再重建。
- 需要保留旧的构建方式时，可在 PowerShell 使用 `-Cache`，或在两个 Python 打包入口传入相同的 `--cache`。显式指定的路径由调用者管理。缓存位置变化无需迁移数据库，也不影响软件版本。
- 下载到同一目录下的临时文件，校验 SHA-256 通过后才保存到可复用路径。连接中断或部分临时 HTTP 错误最多尝试三次。校验错误和永久 HTTP 错误直接报告。构建所需的公开资源来自 EDB、GitHub、Python 依赖源和 Hugging Face，不依赖个人模型服务。
- [Chrome 验收](../development/testing-strategy.md#built-workspace-in-chrome)的临时文件和安装验收实例默认使用上述入口。浏览器检查仍在指定测试集群临时建库，完成后只移除该测试库。清理文件夹不能代替数据库管理。
- 独立启动的开发工具仍会按各自的默认值写缓存。临时任务可以在子进程中指定 `TEMP`、`TMP`、`RUFF_CACHE_DIR`、`COVERAGE_FILE`、`NODE_COMPILE_CACHE` 和 pytest 的 `-o cache_dir=...`。这次没有修改全局设置或移动共享的 npm、uv、NuGet 缓存。

## Windows 临时测试

在 PowerShell 中直接把缓存目录作为单个参数交给 pytest。把未转义的 Windows 反斜杠写进 `PYTEST_ADDOPTS` 可能会丢失分隔符，在 `backend/` 下生成以工作区名开头的缓存目录。下面的命令从仓库根目录执行，参数只在该次调用生效。

```powershell
$checkoutCache = python -B desktop/cache_paths.py
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve the checkout cache' }
$testCache = Join-Path $checkoutCache 'pytest'
Push-Location -LiteralPath backend
try {
    uv run --locked --extra dev python -B -m pytest -o "cache_dir=$testCache" -q tests/test_repository_layout.py
} finally {
    Pop-Location
}
```

临时检查留下的旧 pytest 缓存，先核对 `CACHEDIR.TAG`、内容和来源。确认只有缓存后再归入同一清理目录。不要按文件夹名前缀批量移动。

## 验收依据

[实施记录](progress.md)列出实际构建、安装、清理复核和保留范围。[持续集成排查](../agent/modernization.md)记录三条历史失败通知、修复提交以及首次加载和主动刷新分别延迟时的检查。当前分支状态可在 [GitHub Actions](https://github.com/u2piaaa/AgentDemo/actions/workflows/quality.yml) 按提交核对。
