# Chat Demo

`demo/chat_v2` 是 DeepAnalyze 的浏览器交互 Demo，包含后端 API、workspace 文件层、前端界面，以及本地和 Docker 两种执行模式。

[English README](./README.md)

## 功能概览

- 支持在 workspace 中上传和管理表格、数据库、文本、日志与文档
- 支持常见 workspace 文件的在线预览
- 支持流式展示 `<Analyze> / <Understand> / <Code> / <Execute> / <File> / <Answer>` 区块
- 支持在 workspace 中执行 Python 分析代码
- 支持导出 Markdown 和 PDF 报告
- 支持中英文界面切换
- 支持 local / docker 两种代码执行模式

## 运行前准备

### 1. 模型服务

先启动 DeepAnalyze 模型服务，例如：

```bash
vllm serve DeepAnalyze-8B
```

默认连接 `http://localhost:8000` 附近的 OpenAI 兼容接口。

### 2. Python、uv 与 Node.js

建议：

- Python 使用 `3.12`
- 使用 `uv` 创建并管理后端 `.venv`
- Node.js 使用可运行当前 Next.js 前端的版本

先初始化一次后端虚拟环境：

```bash
cd demo/chat_v2
uv sync
```

首次运行前端前先安装依赖：

```bash
cd demo/chat_v2/frontend
npm install
cd ..
```

### 3. 环境变量

使用示例配置文件：

```bash
cd demo/chat_v2
cp .env.example .env
```

Windows：

```powershell
cd demo/chat_v2
Copy-Item .env.example .env
```

重要说明：

- 请勿在真实部署中保留示例占位密钥/口令。
- 生产环境请设置：

```env
DEEPANALYZE_DEPLOYMENT=production
```

当处于 production 模式时，后端会在启动时拒绝以下不安全配置：

- `DEEPANALYZE_JWT_SECRET` 缺失或仍为示例占位值
- `DEEPANALYZE_MYSQL_URL` 仍使用示例默认账号口令

## 后端环境

后端现在固定使用项目内由 `uv` 管理的 `.venv`。

- `uv sync` 用于创建或更新 `.venv`
- `uv run python backend.py` 始终使用项目内解释器
- `start.bat` 和 `start.sh` 会在启动后端前自动执行 `uv sync --frozen`

## 会话与 Redis

- 会话元数据和聊天消息会保存到 Redis
- 默认 Redis 地址为 `redis://localhost:6379/0`
- `start.bat` 和 `start.sh` 会自动执行 `docker compose up -d redis`
- 也可以手动启动 Redis：

```bash
cd demo/chat_v2
docker compose up -d redis
```

## 执行模式

### local 模式

这是默认推荐模式，适合本机已经具备 Python 数据分析依赖的场景：

```env
DEEPANALYZE_EXECUTION_MODE=local
```

### docker 模式

适合希望隔离执行环境的场景：

```env
DEEPANALYZE_EXECUTION_MODE=docker
```

注意：

- 系统不会自动构建 Docker 镜像
- 如果目标机器没有镜像，Docker 执行会直接失败
- 需要先手动构建镜像

示例：

```bash
cd demo/chat_v2
docker build -t deepanalyze-chat-exec:latest -f Dockerfile.exec .
```

## 如何运行

### Linux / macOS

```bash
cd demo/chat_v2
bash start.sh
```

停止：

```bash
cd demo/chat_v2
bash stop.sh
```

### Windows

```bat
cd demo\chat_v2
start.bat
```

停止：

```bat
cd demo\chat_v2
stop.bat
```

默认地址：

- 前端：`http://localhost:4000`
- 后端 API：`http://localhost:8200`
- 文件服务：`http://localhost:8100`

## 测试与检查

后端测试（pytest）：

```bash
cd demo/chat_v2
uv run pytest
```

也可以通过根目录 `npm test` 触发同样的后端测试：

```bash
cd demo/chat_v2
npm test
```

前端检查（build）：

```bash
cd demo/chat_v2/frontend
npm run build
```

或在根目录一键执行：

```bash
cd demo/chat_v2
npm run check:frontend
```

## PDF 导出

PDF 导出依赖：

- `pypandoc`
- `pandoc`
- `xelatex`

行为说明：

- 如果缺少 `pandoc`，后端会尝试自动下载（默认开启）。
- `xelatex` 仍是必需项，需要手动安装。
- 可通过以下环境变量控制：
  - `DEEPANALYZE_PDF_AUTO_DOWNLOAD_PANDOC`（默认 `true`）
  - `DEEPANALYZE_PDF_PANDOC_CACHE_DIR`（可选，指定 pandoc 缓存目录）

## 目录说明

- `backend.py`：后端启动入口
- `backend_app/`：FastAPI 后端实现
- `frontend/`：Next.js 前端
- `Dockerfile.exec`：执行镜像定义
- `workspace/`：按 session 隔离的工作区
- `logs/`：运行日志

## 扩展点索引（新成员从这里开始）

- 后端服务层扩展点：`backend_app/services/README.md`
- 前端三栏大组件扩展点：`frontend/components/README.md`
