# AI-Editor

独立开源的 AI 文档编辑器，附带本地知识库和 Draw.io 绘图。React + FastAPI，数据保存在本机。采用 MIT 许可证。

- 分块编辑、大纲、锁定段落、AI 润色和流式续写。
- 版本快照、恢复、Markdown / Word / PDF 导出。
- 文本生成 Matplotlib 图表，支持柱状、折线、散点、箱线和饼图。
- 自然语言或代码生成 Draw.io 图纸，支持交互修改、SVG 预览与 `.drawio` 导出，并可插入文档。
- 多知识库导入 PDF、DOCX、TXT、MD；中文 BM25 本地检索、知识摘录、关联文档续写。

## 本地启动

需要 Python 3.11–3.13、Node.js 22.12+ 和 npm。

```sh
git clone https://github.com/LittleRockets/AI-Editor.git
cd AI-Editor
python -m venv .venv
```

Windows PowerShell：

```powershell
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

macOS / Linux：

```sh
source .venv/bin/activate
cp .env.example .env
```

编辑 `.env`，填写**自己的**模型供应商配置。API Key 只保存在服务端，不通过接口返回，不会打包进网页。

```dotenv
AI_EDITOR_API_KEY=
AI_EDITOR_BASE_URL=https://api.deepseek.com
AI_EDITOR_MODEL=deepseek-chat
```

使用兼容 OpenAI Chat Completions 的供应商时，修改地址与模型即可。留空 Key 也可启动，编辑、快照、导出、知识库原文摘录及本地规则绘图仍可使用；模型续写和提炼需自行配置 Key。

```sh
python -m pip install -e .
npm ci
npm run build
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。开发前端可另开终端运行 `npm run dev`，打开终端显示的地址。修改 `.env` 后重启后端。

安装了 uv 时，可用 `uv sync --frozen --group dev` 安装锁定的 Python 依赖，再用 `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动。

## Docker

```sh
docker compose up --build -d
```

无需 `.env` 也可以启动，未配置 Key 时使用本地编辑与规则功能。启用模型前，在项目根目录将 `.env.example` 复制为 `.env`，填入自己的 API Key，再运行 `docker compose up -d --force-recreate`。Windows PowerShell 可使用 `Copy-Item .env.example .env`（仅在 `.env` 不存在时执行，避免覆盖已有配置）。

配置中的 `.env`、构建目录和 `./data` 均相对于 `compose.yaml` 所在目录，不依赖项目的 Windows 绝对路径。服务只监听本机 8000 端口，资料持久化到 `./data`。Linux 镜像包含 Noto CJK 字体；本机也可用 `AI_EDITOR_CJK_FONT` 指定中文字体，PDF 建议使用支持 TrueType 轮廓的字体。

如果本机 8000 端口已被占用，可在 `.env` 设置 `AI_EDITOR_PORT=8001`，然后重新运行 `docker compose up -d`，通过 <http://127.0.0.1:8001> 访问。也可在 PowerShell 中临时执行 `$env:AI_EDITOR_PORT="8001"` 后启动。该设置只改变 Docker 对外端口。

## 使用与数据

在「知识库」新建资料库并上传文件，然后在编辑器的知识库选择框中关联。扫描 PDF 需先自行 OCR。每个文件最多 12 MB、80 个分块。检索使用本地 BM25，无需向量数据库。

文档、快照、图纸及知识库保存在 `data/`；不附带任何私人资料或历史文档。没有配置 Key 时显示规则建议，示例图表使用虚构演示数据。

Draw.io 交互画布加载 `https://embed.diagrams.net`，需要联网。图纸 XML 会传给画布进行编辑。离线仍可使用本地 SVG 预览和图纸导出。配置模型后，提交给模型的文本和关联知识片段会发送至用户选择的模型供应商。

本项目面向单用户本机运行，未提供多用户鉴权；部署到公网前应自行增加访问控制。不要提交 `.env`、API Key 或 `data/`。

## 开发检查

```sh
python -m pip install pytest httpx ruff
python -m pytest
npm run typecheck
npm run build
python scripts/check_release.py
```

见 [贡献说明](CONTRIBUTING.md)、[安全说明](SECURITY.md) 和 [第三方说明](THIRD_PARTY_NOTICES.md)。
