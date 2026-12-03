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
```

macOS / Linux：

```sh
source .venv/bin/activate
```

首次启动无需准备 `.env` 或 API Key。打开应用后，在「模型设置」填写自己的 API 地址、模型名称和 API Key，点击「保存并应用」即可，**无需重启**。也可以选择「稍后配置」先使用本地编辑、导出、知识摘录和规则绘图。

```sh
python -m pip install -e .
npm ci
npm run build
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。开发前端可另开终端运行 `npm run dev`，打开终端显示的地址。模型设置保存后立即生效；下次启动自动读取。

安装了 uv 时，可用 `uv sync --frozen --group dev` 安装锁定的 Python 依赖，再用 `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动。

## Docker

```sh
docker compose up --build -d
```

首次启动直接运行上面的命令，然后打开 <http://127.0.0.1:8000>，在「模型设置」输入自己的 API Key。不需要提前创建配置文件。

配置中的 `.env`、构建目录和 `./data` 均相对于 `compose.yaml` 所在目录，不依赖项目的 Windows 绝对路径。服务只监听本机 8000 端口，资料持久化到 `./data`。Linux 镜像包含 Noto CJK 字体；本机也可用 `AI_EDITOR_CJK_FONT` 指定中文字体，PDF 建议使用支持 TrueType 轮廓的字体。

如果本机 8000 端口已被占用，可在 `.env` 设置 `AI_EDITOR_PORT=8001`，然后重新运行 `docker compose up -d`，通过 <http://127.0.0.1:8001> 访问。也可在 PowerShell 中临时执行 `$env:AI_EDITOR_PORT="8001"` 后启动。该设置只改变 Docker 对外端口。

## 模型配置的保存位置

- 本机 Python 运行：首次保存自动创建项目根目录 `.env`；保留其中已有的端口和数据目录设置。
- Docker 运行：自动创建 `./data/.env`，通过数据目录持久化；重启、重建容器后仍然有效。
- 页面只返回配置状态、API 地址和模型名，不回显 Key；再次打开设置时 Key 留空表示保留原密钥，输入新值则替换。
- 保存只写入本机文件，不调用模型供应商。后续使用 AI 功能时才调用所配置的供应商，是否可用取决于 Key、模型权限和供应商服务。

支持兼容 OpenAI 的 Chat Completions 接口，例如 DeepSeek 地址 `https://api.deepseek.com`，或 OpenAI 地址 `https://api.openai.com/v1`。请填写供应商实际提供的模型名称。

高级使用可参考 `.env.example` 手动配置；手动改动模型配置文件也会在下一次 AI 请求生效。Docker 中网页保存的 `./data/.env` 优先于容器环境里的模型设置。端口仍通过项目根目录 `.env` 中的 `AI_EDITOR_PORT` 或启动环境变量控制。可通过 `AI_EDITOR_CONFIG_FILE` 指定模型配置文件位置。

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
