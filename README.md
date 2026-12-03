<p align="center">
  <img src="docs/images/banner.svg" alt="AI-Editor — AI 文档、知识库与 Draw.io 创作工作台" width="100%" />
</p>

<h1 align="center">AI-Editor</h1>

<p align="center">
  <strong>把资料变成知识，把想法写成文档，再用图表讲清楚。</strong><br />
  一个开源、本地部署的 AI 文档编辑器，内置知识库与 Draw.io 绘图。
</p>

<p align="center">
  <a href="https://github.com/LittleRockets/AI-Editor/actions/workflows/ci.yml"><img src="https://github.com/LittleRockets/AI-Editor/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22c55e" alt="License: MIT" /></a>
  <a href="#本机开发"><img src="https://img.shields.io/badge/Python-3.11%E2%80%933.13-3776ab?logo=python&logoColor=white" alt="Python 3.11–3.13" /></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/Docker-ready-2496ed?logo=docker&logoColor=white" alt="Docker ready" /></a>
  <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-8b5cf6" alt="PRs welcome" /></a>
</p>

<p align="center">
  <a href="#界面预览">界面预览</a> ·
  <a href="#功能一览">功能一览</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#模型配置">模型配置</a> ·
  <a href="#本机开发">参与开发</a>
</p>

## 界面预览

**一个工作台，完成从资料整理到文档交付。** 编辑正文、插入图表、关联知识库，再导出 Markdown、Word 或 PDF。

![AI-Editor 编辑器主页：分块文档、图表与导出工具](docs/images/editor.jpg)

<p align="center"><sub>真实运行界面。截图使用虚构演示资料与本地规则生成内容，未使用任何真实密钥或私人文档。</sub></p>

## 功能一览

| 能力 | 可以做什么 |
| :--- | :--- |
| **AI 共创写作** | 流式续写、润色、扩写、精简与结构调整；缺失信息用占位符标注。 |
| **分块文档编辑** | 标题、段落、列表、引用、强调框、表格与图片；支持纸张主题与段落锁定。 |
| **本地知识库** | 导入 PDF / DOCX / TXT / MD，查看知识摘录、检索原文，并为续写提供参考片段。 |
| **数据可视化** | 从文本或表格提取数据，生成柱状、折线、饼图、散点与箱线图，继续调整样式。 |
| **Draw.io 绘图** | 从自然语言或代码生成图纸；支持矢量预览、在线画布编辑、增量修改和 `.drawio` / SVG 导出。 |
| **版本与交付** | 保存版本快照、恢复历史内容，导出 Markdown、Word 和 PDF。 |

**没有 API Key，也能开始。** 编辑、快照、导出、知识原文摘录与检索、本地规则绘图均可使用；配置自己的模型后，再启用模型续写、提炼和智能生成。

## 快速开始

### Docker 启动

安装并启动 Docker 后，执行：

```sh
git clone https://github.com/LittleRockets/AI-Editor.git
cd AI-Editor
docker compose up --build -d
```

打开 **[http://127.0.0.1:8000](http://127.0.0.1:8000)**。

1. 首次进入会打开「模型设置」，填写自己的 API 地址、模型名称与 API Key。
2. 点击「保存并应用」，配置自动保存并立即生效，**无需重启**。
3. 也可以选择「稍后配置」，先体验本地编辑和绘图。

> 不需要提前创建 `.env`。模型配置与资料保存在本机，重启或重建容器后仍然保留。

<details>
<summary><strong>8000 端口被占用？</strong></summary>

Windows PowerShell：

```powershell
$env:AI_EDITOR_PORT="8001"
docker compose up --build -d
```

macOS / Linux：

```sh
AI_EDITOR_PORT=8001 docker compose up --build -d
```

然后访问 <http://127.0.0.1:8001>。如需固定端口，在项目根目录 `.env` 中设置 `AI_EDITOR_PORT=8001`。

构建目录、配置文件与数据目录均使用相对路径，可以整体移动项目文件夹。

</details>

## 从资料到交付

### 01 · 导入资料，建立可检索的知识库

按项目整理资料，查看原文摘录与检索结果。在文档中关联知识库后，续写会检索相关片段作为参考。

<details>
<summary>查看知识库与原文检索界面</summary>

![知识库界面：导入资料、查看知识摘录与检索原文](docs/images/knowledge.jpg)

</details>

### 02 · 把流程写成图，把图带回文档

输入流程描述或粘贴代码，生成可继续编辑的 Draw.io 图纸。可在本地预览 SVG，也可进入 Draw.io 画布精修，再插入文档。

![Draw.io 绘图界面：从资料收集到文档交付的流程图](docs/images/diagrams.jpg)

### 03 · 用自己的模型，保存后立即开始

在「模型设置」配置兼容 OpenAI Chat Completions 的接口。再次打开设置时不会回显密钥；Key 留空表示保留，填写新值则替换。

<details>
<summary>查看首次启动的模型配置界面</summary>

![模型设置界面：API 地址、模型名称与空白密钥输入框](docs/images/settings.jpg)

</details>

## 模型配置

| 运行方式 | 网页保存后的配置文件 | 文档、图纸与知识库 |
| :--- | :--- | :--- |
| 本机 Python | 项目根目录 `.env` | `data/` |
| Docker Compose | `data/.env` | `data/`，挂载到容器 `/app/data` |

- **自动创建，持续保留。** 保存后下一次 AI 请求即可使用，下次启动自动读取。
- **密钥不回显。** 不写入浏览器本地存储，不通过配置查询或校验错误返回，不纳入 Git 提交与 Docker 构建。
- **保存不调用模型。** 使用 AI 功能时才发送文本与相关知识片段到你选择的供应商；可用性取决于 Key、模型权限与供应商服务。
- **手动配置也可用。** 参见 [`.env.example`](.env.example)。Docker 中网页保存的 `data/.env` 优先于容器环境中的模型设置；可通过 `AI_EDITOR_CONFIG_FILE` 指定配置文件。

接口示例：DeepSeek 使用 `https://api.deepseek.com`；OpenAI 兼容地址通常包含供应商要求的 `/v1` 路径。模型名称请以供应商实际提供的名称为准。

## 本机开发

需要 **Python 3.11–3.13**、**Node.js 22.12+** 和 npm。

<details>
<summary><strong>使用 Python 与 npm 启动</strong></summary>

```sh
git clone https://github.com/LittleRockets/AI-Editor.git
cd AI-Editor
python -m venv .venv
```

激活虚拟环境：

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```sh
# macOS / Linux
source .venv/bin/activate
```

安装依赖并启动：

```sh
python -m pip install -e .
npm ci
npm run build
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。开发前端可另开终端执行 `npm run dev`，访问终端显示的地址。

使用 uv 时，可用 `uv sync --frozen --group dev` 安装锁定的 Python 依赖，再通过 `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动。

</details>

### 项目结构

```text
AI-Editor/
├── app/                 # FastAPI、文档、知识库与绘图服务
├── frontend/studio/     # React 编辑器与工作台
├── docs/images/         # README 品牌图与真实界面截图
├── tests/               # 功能与配置安全测试
├── scripts/             # 发布文件检查
├── compose.yaml         # Docker 启动配置
└── data/                # 本机运行数据，不纳入版本控制
```

### 检查与构建

```sh
python -m pip install pytest httpx ruff
python -m pytest
npm run typecheck
npm run build
python scripts/check_release.py
```

技术栈：**React · TypeScript · Tailwind CSS · FastAPI · LangChain · SQLite · BM25 · Matplotlib · diagrams.net**。

## 常见问题

<details>
<summary><strong>资料会上传到哪里？</strong></summary>

文档、图纸和知识库保存在本机 `data/`。本地检索使用中文 BM25，无需向量数据库。配置模型后，AI 操作涉及的文本和关联知识片段会发送到你选择的模型供应商。

Draw.io 交互画布加载 `https://embed.diagrams.net`，需要联网，并会接收图纸 XML；本地 SVG 预览与图纸导出可离线使用。

</details>

<details>
<summary><strong>支持哪些资料格式？</strong></summary>

PDF、DOCX、TXT 和 Markdown。单文件上限 12 MB、80 个分块；扫描版 PDF 需先自行 OCR。知识库未配置模型时使用原文摘录，配置模型后可使用模型提炼。

</details>

<details>
<summary><strong>中文图表或 PDF 的字体如何配置？</strong></summary>

Docker 镜像包含 Noto CJK 字体。本机运行可通过 `AI_EDITOR_CJK_FONT` 指定中文字体；PDF 建议使用支持 TrueType 轮廓的字体。

</details>

<details>
<summary><strong>可以直接部署到公网吗？</strong></summary>

当前面向单用户本机使用，默认端口只监听本机，未提供多用户鉴权。对外部署前请增加身份认证、HTTPS 和访问控制。配置文件以明文保存在本机，请保护目录访问权限，不要提交 `.env` 或 `data/`。详见 [安全说明](SECURITY.md)。

</details>

## 参与贡献

欢迎通过 [Issues](https://github.com/LittleRockets/AI-Editor/issues) 反馈问题或提出建议，也欢迎提交 Pull Request。复现步骤、截图与验证结果能帮助我们更快定位问题。

提交前请阅读 [贡献说明](CONTRIBUTING.md)，涉及漏洞或凭据的问题请参见 [安全说明](SECURITY.md)。

## 许可证与致谢

采用 [MIT License](LICENSE)。第三方依赖与 diagrams.net 的相关说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

如果 AI-Editor 对你有帮助，欢迎给项目一个 Star，让更多人发现它。
