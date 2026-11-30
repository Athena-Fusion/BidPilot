# BidPilot

面向政企信息化项目的投标智能 Agent 工作台。

BidPilot 聚焦软件、数据平台、政务服务、智慧园区等招投标场景，帮助投标团队完成读标、资格条件梳理、废标风险识别、评分规则分析、投标策略生成、响应表整理、标书初稿和合规复核。

当前网页版已经接入真实后端服务：

- Web 入口：<https://athena-fusion.github.io/BidPilot/>
- 后端健康检查：<https://jiehu-claire-bidpilot-api.hf.space/api/health>
- 后端 API 文档：<https://jiehu-claire-bidpilot-api.hf.space/docs>

说明：当前 Hugging Face 后端运行在 `MOCK_MODE=true`，也就是“真实 FastAPI 后端 + 规则化演示分析”。它不是纯前端静态假数据；浏览器会真实请求后端 API。若要接入真实大模型，需要在后端环境中配置 `LLM_API_KEY`、`LLM_BASE_URL` 等变量。

## 核心能力

- 招标摘要：提取项目名称、采购人、预算、截止时间、服务周期、保证金、采购范围等信息。
- 资格要求：识别资质、人员、业绩、格式、商务和技术要求，并给出风险等级。
- 评分分析：拆解技术分、商务分、价格分，标出高权重得分项。
- 风险审查：覆盖价格超限、保证金、签字盖章、资质材料、星号条款、格式要求等常见废标风险。
- 投标策略：输出参与建议、胜算判断、报价提示、材料清单和管理层摘要。
- 标书生成：生成技术方案章节、商务响应、技术响应表、偏离表和报告预览。
- 合规复核：汇总致命问题、警告项、人工确认项和免责声明。
- Agent Trace：展示每一步由哪个 Agent 执行，便于复盘和演示。

## 在线架构

```mermaid
flowchart LR
  User["浏览器用户"] --> Pages["GitHub Pages\nReact + Vite"]
  Pages --> API["Hugging Face Space\nFastAPI 后端"]
  API --> Agents["BidPilot Agents\n读标 / 资格 / 评分 / 风险 / 策略 / 报告"]
  API --> Data["示例招标文件\n知识库\n运行时输出"]
```

前端支持两种模式：

- 真实后端模式：设置 `VITE_API_BASE_URL` 后，所有 API 请求都走指定后端。当前 GitHub Pages 使用此模式。
- 静态演示模式：生产构建未设置 `VITE_API_BASE_URL` 时，才使用前端内置演示数据。

在本地工作台中，静态演示可分析内置样例。上传自己的文件需要后端服务。完成分析后，在“标书生成”中可下载当前 Markdown 报告、全部报告，或生成可编辑的 Word 工作稿。Word 工作稿保留章节、报告表格和待人工确认标记，适合团队继续编写。浏览器保留最近一次成功的分析，工作台上的其它页面使用同一份结果。

规则模式按原文抽取条款。模型提取的商务和技术响应要求需匹配原文，承诺、偏差和成稿证明由投标负责人填写并核验。长文件先按连续区段建立引文索引，分析摘要会注明摘录范围。模型不可用、返回内容解析失败或超过单次分段上限时，执行记录会注明规则分析的使用情况。

上传文件默认在工作区内按规则分析。每份文件可单独勾选使用工作区配置的模型，启用后才将正文或节选发到配置的端点。直接调用分析 API 时，对上传文件显式设置 `local_only: false` 才会使用已配置的模型。

线上构建已经强制接入：

```text
https://jiehu-claire-bidpilot-api.hf.space/api
```

## 技术栈

- 前端：React 18、TypeScript、Vite 8、Tailwind CSS、Lucide React
- 后端：Python 3.12、FastAPI、Pydantic v2、httpx、python-docx、pypdf
- 部署：GitHub Pages 托管前端，Hugging Face Docker Space 托管后端
- CI/CD：GitHub Actions 构建前端并发布 `gh-pages` 分支

## 目录结构

```text
backend/                  FastAPI 后端、Agent 编排、数据模型、服务和测试
backend/data/             示例招标文件、知识库、运行时输出目录
frontend/                 React/Vite 网页端
deploy/huggingface/       Hugging Face Docker Space 部署文件
docs/                     部署、演示、价值说明和适配文档
examples/                 示例输入与输出摘要
.github/workflows/        CI 和 GitHub Pages 发布流程
```

## 本地运行

### 后端

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

常用地址：

- `http://localhost:8000/`
- `http://localhost:8000/docs`
- `http://localhost:8000/api/health`

### 前端

```bash
cd frontend
npm install
npm run dev
```

本地开发时，Vite 会把 `/api` 代理到 `http://localhost:8000`。

如果希望本地前端直接连接线上 Hugging Face 后端：

```powershell
cd frontend
$env:VITE_API_BASE_URL="https://jiehu-claire-bidpilot-api.hf.space/api"
npm run build
npm run preview
```

## 环境变量

### 后端

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `MOCK_MODE` | `true` | 使用规则化演示分析，不调用模型 API。 |
| `OPENAI_COMPATIBLE_MODE` | `false` | 启用 OpenAI 兼容接口调用。 |
| `CUSTOM_MODEL_MODE` | `false` | 使用私有 JSON 推理接口，`LLM_BASE_URL` 填完整端点。 |
| `LLM_API_KEY` | 空 | 模型 API Key，生产环境应放在 Secret 中。 |
| `LLM_BASE_URL` | 空 | OpenAI 兼容服务的基础 URL，或私有 JSON 接口的完整 URL。 |
| `LLM_MODEL` | `deepseek-v4-flash` | 调用的模型名称。 |
| `LLM_JSON_MODE` | `false` | 对支持结构化输出的兼容接口请求 JSON 对象。 |
| `BACKEND_HOST` | `0.0.0.0` | 后端监听地址。 |
| `BACKEND_PORT` | 本地 `8000` / HF `7860` | 后端监听端口。 |
| `DATA_DIR` | `backend/data` | 数据目录。 |
| `OUTPUT_DIR` | `backend/data/outputs` | 报告输出目录。 |

### 前端

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `VITE_API_BASE_URL` | 空 | 后端 API 根路径。线上 Pages 设置为 `https://jiehu-claire-bidpilot-api.hf.space/api`。 |

不要把真实 API Key、客户资料、招标敏感文件、证件、私钥、恢复码等提交到仓库。

## 部署

### 前端：GitHub Pages

`.github/workflows/deploy-pages.yml` 会执行：

1. 使用 Node 24 安装前端依赖。
2. 构建前端，并注入 Hugging Face 后端地址。
3. 只发布 `frontend/dist` 到 `gh-pages` 分支。

### 后端：Hugging Face Space

后端部署为 Docker Space：

- Space：`Jiehu-Claire/bidpilot-api`
- 运行地址：<https://jiehu-claire-bidpilot-api.hf.space>
- 部署文件：`deploy/huggingface/`

提交到 `main` 后，`.github/workflows/deploy-backend.yml` 会先在临时容器内检查健康接口，并实际执行成员登录、扫描 PDF 识别、后台分析和原件读取，再同步后端到该 Space。首次启用前，在 GitHub 仓库 Actions secrets 中添加具有该 Space 写入权限的 `HF_TOKEN`。

部署工作流只从 Git 提交中打包后端源码和内置样例。构建镜像使用仓库根目录的 `.dockerignore` 白名单。企业实例需将工作区放在持久卷并通过 HTTPS 访问。建议将 `OUTPUT_DIR` 设为持久卷下的 `outputs` 子目录，系统会将原始上传保存到它的同级 `uploads` 子目录。

## 验证

本地检查：

```bash
cd frontend
npm audit --audit-level=moderate
npm run build

cd ..
python -m pytest backend/tests
```

远端检查：

```bash
curl https://jiehu-claire-bidpilot-api.hf.space/api/health
curl https://athena-fusion.github.io/BidPilot/
```

后端健康检查应返回：

```json
{"status":"ok","mock_mode":true,"version":"0.1.0"}
```

## 许可

本项目基于 [MIT License](LICENSE) 发布。

## 私有工作区与逐条核验

企业试点可以从仓库根目录启动一个独立实例。Compose 将前端和 API 放在同一来源，数据库、上传原件和核验历史保存在 `workspace` 命名卷中。实例默认在本机 7860 端口提供服务。跨设备使用时，通过组织的 HTTPS 反向代理接入。

```bash
docker compose up --build --detach --wait
docker compose exec bidpilot python -m backend.services.workspace add 王工
```

打开 [本机工作区](http://127.0.0.1:7860/#/workspace)，使用上一步生成的个人密钥登录。升级时，在相同 Compose 项目下再次执行第一条命令即可复用数据卷。执行 `docker compose down` 可以停用实例并保留数据。在线备份可用 `docker compose exec bidpilot python -m backend.services.project_backup backup /var/lib/bidpilot/backup.zip`，随后用 `docker compose cp bidpilot:/var/lib/bidpilot/backup.zip ./backup.zip` 取回归档。每次备份请使用新的归档名称，并将文件保存在组织的备份存储中。

从备份接管服务时，先启动一个空实例，将归档恢复到卷内尚不存在的目录。以下命令把主机上的归档送入容器并核对数据库与原件清单。

```bash
docker compose exec -T bidpilot python -m backend.services.project_backup restore - /var/lib/bidpilot/restored < backup.zip
```

将 `BIDPILOT_OUTPUT_DIR=/var/lib/bidpilot/restored/outputs` 写入该部署的 `.env`，执行 `docker compose up --detach --wait`，再用已有成员密钥打开原项目。若原实例仍在使用，先让成员停止写入，核对备份时间后再切换，避免遗漏备份后发生的修改。

浏览器可直接打开 `/#/responses/demo-sample_001` 试用，示例进度保存在当前浏览器。企业实例按单个组织部署。管理员从仓库根目录创建具名成员，每条命令只输出该成员的个人访问密钥。通过组织内部渠道交付密钥，成员在“登录工作区”中输入。密钥摘要保存在服务端，浏览器凭据保存在当前标签页会话。

```bash
python -m backend.services.workspace add 王工
python -m backend.services.workspace rotate 王工
python -m backend.services.workspace revoke 王工
```

1. 登录后上传招标文件并分析。任务在服务端执行，离开页面或重新启动服务后，可从后台进度和历史结果继续。可在“我的历史分析”打开已保存的结果。从结果进入响应表并创建私有项目。
2. 所有者通过“项目成员”添加已开通的具名成员，选择可编辑或只读。成员可以从自己的项目列表进入，复制项目地址只用于定位。分派负责人和授予项目权限分别操作。
3. 在“投标成稿”上传待提交版本。同一版可一次选择最多 32 个分册，合计最大 200 MB。文件接收完成后在后台解析，可离开页面并稍后查看进度。任务及已接收的分册保存在数据库，服务重启后会继续处理。可下载整个版本，也可从条款证据下载对应分册。逐条核验时，可搜索和关联多处成稿原文。确认“已核验”需要当前版本的证据、指向补遗的替代依据，或填写该项无需成稿佐证的理由。机器识别的文字请对照原件复核。
4. 上传新版成稿后，旧版证据保留，依赖旧稿的已核验项回到“核验中”。在“招标补遗”追加更正文件后，已核验项均需复核，可在原条款上选择替代它的补遗位置。操作记录保留成员、时间和对应条款。
5. “导出 Excel”读取最近保存的全表，保留招标原文位置、补遗和投标成稿证据。项目中所有已引用版本的证据均随工作簿导出，筛选不影响全表导出。选择“导出当前筛选”可单独交付资格审查、符合性审查或某位负责人的清单。两种导出均保留完整招标原文。

PDF 保留物理页码、表格行或识别行。中文和英文扫描页面在后端本地进行 OCR。Word 按段落和表格行保留位置，文本和 Markdown 按行号定位。配置外部模型后，长招标文件分段摘录，保留能匹配原文的引文。`MAX_MODEL_INDEX_PARTS` 控制单次可用的索引分段数，默认为 32。超出上限会标明原因并使用全文规则分析。

### 旧项目与备份

旧版没有身份信息的项目由实例管理员核对后移交。恢复历史上传分析权限可另行移交旧上传 ID。

```bash
python -m backend.services.workspace claim-project 王工 --id PROJECT_UUID
python -m backend.services.workspace claim-upload 王工 --id UPLOAD_ID
python -m backend.services.project_backup backup /backup/bidpilot-projects.zip
python -m backend.services.project_backup restore /backup/bidpilot-projects.zip /data/restored-bidpilot
```

备份包含数据库、身份摘要、项目权限、历史分析、核验记录、成稿、补遗和已登记的上传原件。恢复到新目录后令 `OUTPUT_DIR` 指向其中的 `outputs`。模型凭据和可重新导出的 Markdown 文件由部署环境另行管理。备份内含原始标书，存放在仅运维人员可访问的加密存储。

本地后台 WebKit 端到端验收在独立临时数据库中运行。从 `frontend` 目录执行 `npx playwright-core install webkit`，再执行 `BIDPILOT_TEST_PYTHON=/absolute/path/to/python npm run test:webkit`。Python 环境需要已安装后端依赖。

从仓库根目录执行 `python scripts/verify_public_tenders.py --cache /tmp/bidpilot-public` 可复核公开案例。脚本校验下载原件的摘要，分别比较项目分析和响应表的结果。需要后端依赖和 Node.js 24。用例包含 29 页招标文件的跨页评分表、同一招标文件的 PDF 与 Word 版本、扫描声明函，以及采购人公布的九项资格检查。原件见[内蒙古政府采购网](https://www.ccgp-neimenggu.gov.cn/gpx-bid-file/150202/gpx-tender/2022/8/29/402881dd82e50e610182e857041a251c.pdf?accessCode=c8dd3c0a5b5cb0437b55115899ab8fab)、[深圳口岸办 2026 年公开附件](https://ka.sz.gov.cn/gkmlpt/content/12/12913/post_12913107.html)和[2025 年评审附件](https://ka.sz.gov.cn/gkmlpt/content/12/12274/post_12274864.html)。
