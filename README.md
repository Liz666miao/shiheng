# 食衡 —— 基于大语言模型的个性化菜谱推荐与营养分析微信小程序

广州航海学院 软件工程 毕业设计

## 项目简介

用户输入口味偏好、饮食目标、过敏忌口、现有食材等条件，系统结合大语言模型与菜谱知识库生成个性化菜谱推荐，并对菜谱或一餐做营养分析。

- **小程序端**：uni-app + Vue 3 + TypeScript（`miniprogram-uniapp/`，支持 H5 与微信构建）；旧版 Taro + React 工程归档在 `legacy/miniprogram-taro/`，仅作回滚基线
- **管理后台**：原生 HTML + JS 单文件（`admin/index.html`，无需构建）
- **后端**：FastAPI + Pydantic 2 + SQLAlchemy async/asyncpg + LangGraph 嵌套子图；源码默认 PostgreSQL，检查点仍为 `InMemorySaver`。显式 SQLite 仅用于旧预览/离线测试。
- **检索**：`services/recipe.py` + `embedding.py`；已实现远程 bge-m3（1024 维）、独立 `recipe_embeddings` 表、pgvector 余弦 SQL 与标签/规则、RRF 融合，不再使用内存向量缓存。
- **部署编排**：根目录 `compose.yaml` 为全栈 Docker Compose（PostgreSQL/pgvector、Redis、API、管理后台、Nginx 反代），配 `deploy/nginx/nginx.conf`；本机未安装 Docker，镜像与整栈尚未构建验收。

> 大模型 Key 只在后端配置，不提供用户自填入口。无模型或调用失败时，规则推荐、确定性营养计算及显式数量文本抽取仍可用；闲聊返回固定提示，不伪装 AI 生成。推荐理由经校验，并返回 `ai_generated` / `reason_source`。
> **代码存在不等于已部署**：本机未发现 Docker/PostgreSQL 命令或服务环境，真实 PG 迁移、pgvector 查询及真实 bge-m3/LLM 尚未验收。8000/10086/10087 仍是旧版后端的临时 SQLite（185 食材/139 菜谱），未热重启或切库；新版隔离测试为 8020/10088 + 独立临时 SQLite，不是 PG 预览。
> RAG 是检索增强生成流程，不是文件格式；JSON 只是种子，运行知识存于数据库。PG 知识库代码及审核版本一致性已实现，实际运行与效果验收待补；详见 `docs/DEVELOPMENT.md` §5.3。Redis、持久化检查点、微信/SSE 与真实环境整栈部署验收仍待办。

## 快速开始

### 0. 一键启动（Windows）

先按下文安装当前依赖、准备目标数据库并显式迁移，再使用项目根目录 `启动.bat`：它检查 Python（含 uvicorn）和前端依赖，启动后端 8000 / H5 10086 / 管理后台 10087，等待 HTTP 就绪后打开浏览器（最多 90 秒），不负责安装 PG、迁移、seed 或向量回填。优先使用项目虚拟环境或本机 Python，跳过 WindowsApps 占位程序；路径含空格会加引号。若数据库配置只在 PowerShell 进程环境中设置，应从同一终端运行 `& D:\shiheng\启动.bat`，从资源管理器双击不会继承该终端变量。

已占用的端口不会重复启动或强制关闭，脚本会提示保留原服务；这不代表现有服务使用了预期数据库。可先执行 `启动.bat --check`，只检查依赖、不启动服务也不连接业务库。保留服务窗口运行；若旧页面出现 `ChunkLoadError`，先确认服务仍在运行，再 Ctrl + F5 强制刷新，不要因此清库或覆盖源码。

- 小程序 H5：http://127.0.0.1:10086
- 管理后台：http://127.0.0.1:10087 （接口令牌 `shiheng-admin`，可在页面顶部切换）

### 1. 环境要求

- Python 3.11+（推荐 3.12）
- Node 18+（小程序需要）

### 2. 准备数据库与服务

#### 2.1 本地 SQLite 预览（当前演示使用）

`backend/.env` 中 `DATABASE_URL=sqlite+aiosqlite:///./shiheng.db` 即走 SQLite：零配置，建表与导入由 `python -m scripts.seed_data` 完成，但没有 pgvector 知识库能力，`.env` 未配置时默认 URL 为 PostgreSQL。

#### 2.2 Docker Compose 全栈（任务书部署方案）

根目录 `compose.yaml` 编排五个服务：

| 服务 | 镜像 / 构建 | 说明 |
| --- | --- | --- |
| postgres | `pgvector/pgvector:0.8.2-pg17` | 绑定 `127.0.0.1:55432`，独立卷 `shiheng_knowledge_pg17_data`，密码无默认值 |
| redis | `redis:7-alpine` | 缓存与限流，密码可选，失败时降级为进程内实现 |
| api | `backend/Dockerfile` | Python 3.12 + uvicorn，非 root 运行，健康检查 `/health` |
| admin-web | `admin/web/Dockerfile` | 构建 Vue 后台，容器内 nginx 托管静态文件 |
| nginx | `nginx:1.27-alpine` | 对外 `8080`：`/api`、`/health` 反代 API，`/` 指向管理后台，流式响应不缓冲 |

以下为操作指引，本机未安装 Docker，未实际构建。

```powershell
Set-Location D:\shiheng
# 弹窗输入数据库密码，不把密码写进命令历史、文档或日志
$credential = Get-Credential -UserName shiheng -Message '设置数据库密码，用户名保持 shiheng'
$env:POSTGRES_PASSWORD = $credential.GetNetworkCredential().Password
$env:DOUBAO_API_KEY = '<后端模型 Key>'

docker compose up -d --build
docker compose ps
# 应用启动只校验 schema，不自动建表；首次部署必须显式迁移
docker compose run --rm api alembic upgrade head
docker compose exec api python -m scripts.seed_data
```

管理后台：http://localhost:8080 （令牌取自 `ADMIN_TOKEN`，默认 `shiheng-admin`）；接口：http://localhost:8080/api/v1。Nginx 只反代 `/api`、`/health` 与后台页面，Swagger `/docs` 未暴露，需要时直连 `api:8000`。

小程序 H5 仍由 `npm run dev:h5` 在 10086 预览；微信端用构建产物上传，合法域名在小程序后台配置。HTTPS 证书与备案域名属于上线步骤，仓库未内置，需在 Nginx 前置证书或改用云负载均衡。

### 3. 安装依赖与配置后端

```powershell
Set-Location D:\shiheng\backend
python -m pip install -r requirements.txt
# 仅首次配置，已有 .env 不要覆盖
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# 直连 2.2 起的 PostgreSQL（端口已映射到 127.0.0.1:55432）；密码须 URL 编码，切勿输出此变量
$env:DATABASE_URL = "postgresql+asyncpg://shiheng:$([uri]::EscapeDataString($env:POSTGRES_PASSWORD))@127.0.0.1:55432/shiheng"
```

源码默认 URL 为 `postgresql+asyncpg://shiheng@127.0.0.1:55432/shiheng`，不含密码；已有 `.env` 仍可能指定 SQLite。上述进程环境变量只选择该 PostgreSQL 库，不覆盖 `.env` 原文件，更不是迁移原数据。新依赖本轮仅装在临时测试目录，用户实际运行环境仍须安装 requirements。豆包、SiliconFlow、微信密钥仅在后端按需配置，不粘贴到日志。

认证使用 HMAC 签名自定义令牌，**不是标准 JWT**（配置名沿用 `JWT_SECRET_KEY`）。仅微信未配置时允许共享 `local` 开发身份；配置微信后换码失败返回 401/502，不回退 `local`；失效或格式错误的 Authorization 返回 401。共享开发身份不提供真实多用户隔离，不能用于生产。

### 4. 显式迁移、增量种子与向量回填

确认目标是独立开发库，每步成功后再执行下一步；首次迁移账号须有安装 `vector` 扩展的权限。

```powershell
# 在 backend 目录；PG 启动只检查版本/扩展，不自动建表
python -m alembic upgrade head
python -m scripts.seed_data
python -m scripts.index_recipes --status   # 只读，不调用嵌入 API
# 配好后端 SILICONFLOW_API_KEY、确认发送菜谱内容及调用费用后再执行
python -m scripts.index_recipes           # 默认按批次 16 条，循环补齐待索引项
```

Alembic `0001_initial` 固定原 11 表，`0002_recipe_vectors` 添加版本列、向量表及 HNSW 余弦索引；应用 PG 启动只读核验 `0002_recipe_vectors` 与 `vector` 扩展。种子为 185 食材/139 菜谱，只补新名称，保留已有 ID、别名、营养、步骤及厨具；缺失引用整批回滚，**不自动调用 embedding**。PG 禁用 `--force`；该选项仅允许明确可废弃的 SQLite 测试库，会清空全部业务表，正常启动/扩容禁止使用。

切换原业务库必须另行备份、设计数据迁移并校验用户档案/日记/关联及 ID；本次未自动搬迁用户数据。**修改 URL、执行 Alembic 和 seed 不等于完成 SQLite 数据迁移。** 显式 SQLite 只支持规则预览/离线兼容，不能运行 pgvector；索引 CLI 会拒绝 SQLite。

### 5. 启动后端

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 6. 访问 API 文档

打开 http://localhost:8000/docs

## 项目结构

```
├── backend/          FastAPI + LangGraph
│   ├── app/
│   │   ├── api/v1/     路由层（菜谱/推荐/智能体/档案/日志/反馈/分析/后台）
│   │   ├── api/deps.py 公共用户鉴权依赖
│   │   ├── agents/     orchestrator.py / flows.py / tools.py / generate.py / state.py / errors.py
│   │   ├── services/   recipe.py / embedding.py 检索；营养/能量/身份/日记/安全等服务
│   │   ├── schemas/    Pydantic 模型（后台 admin.py、文本确认 kitchen.py 等）
│   │   ├── db/         database.py / models.py（PG + pgvector；显式 SQLite 兼容）
│   │   ├── core/       config.py 配置
│   │   └── external/   llm.py 豆包适配
│   ├── tests/          离线回归与显式启用的 PG 集成测试
│   ├── alembic.ini
│   ├── migrations/    env.py；0001_initial / 0002_recipe_vectors
│   └── scripts/        seed_data.py 增量种子；index_recipes.py 状态/回填
├── compose.yaml      全栈编排：PostgreSQL/pgvector、Redis、API、管理后台、Nginx
├── deploy/nginx/     Nginx 反代配置（/api、/health、后台静态）
├── miniprogram-uniapp/  uni-app 小程序（Vue 3 + TS，当前版本）
├── legacy/
│   └── miniprogram-taro/  Taro 小程序（React + TS，迁移前基线，仅回滚用）
├── admin/            管理后台（单文件 index.html，原生 JS）
├── docs/             开发文档（PRD / UI / 模块地图 / 里程碑 / 错误台账）
├── AGENTS.md         开工说明与约定
├── 项目索引.md        目录导航
└── 项目记忆.md        进度、待办与环境坑
```

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | /api/v1/recipes | 菜谱列表（含每份营养） |
| GET | /api/v1/recipes/{id} | 菜谱详情 |
| GET | /api/v1/recipes/{id}/nutrition | 菜谱营养分析 |
| POST | /api/v1/recipes/{id}/interpret | 菜谱 AI 营养解读 |
| POST | /api/v1/recommend | 结构化条件推荐 |
| POST | /api/v1/recommend/chat | 自然语言推荐（旧版单轮） |
| POST | /api/v1/chat | 智能体对话（可返回中断卡片） |
| POST | /api/v1/chat/resume | 中断卡片回填后继续 |
| GET | /api/v1/sessions | 会话列表 |
| POST | /api/v1/energy/targets | BMR/TDEE 与每日营养目标 |
| POST | /api/v1/auth/wx-login | 静默登录（未配微信时开发模式回退本地用户） |
| GET | /api/v1/auth/me | 校验令牌与当前用户 |
| GET/PUT | /api/v1/me/profile | 饮食档案读写 |
| POST | /api/v1/me/target-decision | HC-4 目标下限确认（调整目标 / 仅浏览通用菜谱） |
| GET | /api/v1/me/targets | 档案对应营养目标 |
| GET | /api/v1/me/export | 导出档案与饮食记录 |
| DELETE | /api/v1/me | 注销并删除数据 |
| GET/POST | /api/v1/diary | 饮食记录列表/新增 |
| GET | /api/v1/diary/day | 当日汇总 |
| GET | /api/v1/diary/stats | 统计（range=7/30/month，支持隐藏热量） |
| DELETE | /api/v1/diary/{id} | 删除记录 |
| POST | /api/v1/match/by-ingredients | 现有食材找菜 |
| POST | /api/v1/analyze/text | 文本食谱抽取（不计算） |
| POST | /api/v1/analyze/text/confirm | 文本食谱营养计算 |
| GET/POST | /api/v1/favorites | 收藏列表/收藏切换 |
| POST | /api/v1/feedback | 不喜欢、做过、评分 |
| GET | /api/v1/recipes/{id}/feedback | 单菜反馈 |
| GET | /api/v1/admin/stats | 后台概览 |
| GET/POST | /api/v1/admin/recipes | 后台菜谱（写操作进审核草稿） |
| PUT/DELETE | /api/v1/admin/recipes/{id} | 后台修改/删除菜谱 |
| GET/POST | /api/v1/admin/ingredients | 后台食材 |
| DELETE | /api/v1/admin/ingredients/{id} | 后台删除食材 |
| GET | /api/v1/admin/review | 审核队列 |
| POST | /api/v1/admin/review/{id}/decide | 审核通过/驳回 |
| POST | /api/v1/admin/import | 批量导入进草稿 |
| GET | /api/v1/admin/knowledge | 向量知识库状态（只读，不调用嵌入） |
| POST | /api/v1/admin/knowledge/reindex | 管理员显式补建待索引向量（需 PG/嵌入配置） |
| GET | /api/v1/admin/calls | 模型调用日志（输入/输出/耗时/token/trace） |
| GET | /api/v1/admin/calls/stats | 按日调用量、token 与成本估算 |
| GET | /api/v1/admin/calls/{trace_id} | 单次调用 trace 详情 |
| GET/PUT | /api/v1/admin/config | 系统配置 |
| GET | /api/v1/admin/audit | 审计日志 |
| GET | /api/v1/admin/users | 用户概览 |
| GET | /api/v1/admin/allergens | 过敏原视图 |
| GET | /api/v1/admin/eval | 评测用例、最近结果与历史通过率 |
| PUT | /api/v1/admin/eval/cases | 保存自定义评测用例 |
| POST | /api/v1/admin/eval/run | 一键回归（可传 ids 只跑指定用例） |
| GET | /health | 健康检查 |

后台接口需请求头 `X-Admin-Token`，`shiheng-admin` 仅为开发默认值。对外部署前必须更换 `ADMIN_TOKEN`、令牌签名密钥及可能已暴露的外部服务密钥；密钥只存后端。

## 前端预览

```bash
cd miniprogram-uniapp
npm install
npm run dev:h5        # H5 预览：http://127.0.0.1:10086
npm run build:mp-weixin  # 微信开发者工具打开 dist/build/mp-weixin
```

旧版 Taro 工程归档在 `legacy/miniprogram-taro/`，命令为 `npm install --legacy-peer-deps` 后 `npm run dev:h5`，仅用于回滚对照。

页面（H5 使用 hash 路由）：

| 页面 | 路径 | 说明 |
|------|------|------|
| 推荐首页 | /#/pages/index/index | 今日摄入 + 快捷入口 + 推荐列表，筛选收进抽屉 |
| AI 选菜 | /#/pages/chat/index | 智能体对话，开场引导、三种中断卡片、执行过程折叠、AI 标识 |
| 餐盘 | /#/pages/diary/index | 日期切换、四餐分组（可按餐次添加）、当日汇总、7 天柱状图 |
| 我的 | /#/pages/mine/index | 头像 + 目标卡、BMI、统计、收藏/食材找菜等入口 |
| 菜谱详情 | /#/pages/recipe/index?id=1 | 食材、步骤、每份营养、收藏/做过/加餐盘、AI 解读 |
| 饮食档案 | /#/pages/profile/index | 身体数据、目标、饮食类型、过敏原、忌口、特殊人群 |
| 现有食材找菜 | /#/pages/pantry/index | 食材输入 → 覆盖率/缺少/替代建议 |
| 文本食谱分析 | /#/pages/analyze/index | 粘贴做法 → 抽取食材 → 计算营养 |
| 收藏与反馈 | /#/pages/favorites/index | 收藏/做过/不喜欢三栏、星级评分 |
| 隐私与数据 | /#/pages/settings/index | 数据说明、导出 JSON、注销删除 |

> uni-app 版 H5 开发服务固定占用 10086（见 `src/manifest.json` 的 `h5.devServer`），与后端 CORS 白名单一致；微信端产物在 `dist/build/mp-weixin/`。
> 旧版 Taro 的 H5 输出为 `miniprogram/dist-h5-dev/`，`TARO_OUTPUT_DIR` 可显式指定目录；改动路由结构或重启开发服务后，旧标签页仍可能需要 Ctrl + F5。

## 测试

```powershell
# 从项目根目录另开终端；验收与厨具硬过滤的离线用例
cd backend
python -m pip install pytest
$env:PYTHONPATH='.'
python -m pytest tests/ -q
# 单独运行验收/厨具用例：
python -m pytest tests/test_acceptance.py tests/test_hard_filter_regressions.py -v
```

验收与厨具硬过滤用例使用临时或内存 SQLite，夹具从静态种子加载当前 185 种食材、139 道菜谱，禁止外网、读取 `.env` 与连接业务库；**不需先初始化本地业务数据库**。覆盖能量/HC-4、规则需求解析、过敏原、排序、厨具集合与数值一致性；这些不是独立真实 LLM 效果评测。

知识库专项和新版浏览器结果仍待补；本轮已确认的是原有 372 项再次通过（13 条 LangSmith 警告，32.85 s）及离线迁移 SQL/ORM DDL/密码 URL 编码检查。真实 PG 集成用例须显式设置本机专用 `*_test` 库的 `SHIHENG_TEST_POSTGRES_URL`，否则 skip，不计通过；禁止使用业务库。它使用模拟嵌入，也不代替真实 bge/LLM 效果验收。以下 311/348 及日志中的 372/31.68 s 均保留为历史结果。

2026-11-21 扩充前完整执行 `python -m pytest tests/ -q`：**311 passed**（Python 3.14 下 13 条 LangSmith 弃用警告）。`npm run typecheck`、H5 与微信构建通过；H5 有包体积及 Webpack 弃用警告。构建产物使用临时目录，未覆盖开发服务器输出。

浏览器使用独立临时 SQLite（157 食材 / 55 菜谱）和关闭外部模型的后端，完成手机宽度页面检查、HC-1 跳过、HC-2 修改后计算/取消、HC-3 取消、文本分析非法克数提示、食材找菜及无匹配、跨页面隐藏热量；走查未发现横向溢出、未捕获异常或失败接口。后台浏览器检查了概览、列表与完整编辑表单；提交审核被工具权限拦截，未改用其他方式提交，写入/审核以隔离接口回归覆盖。**不代表微信真机、真实 LLM 效果或全部写入按钮已通过浏览器验收**；本轮未操作用户业务数据库。

地方食材扩充后再次完整回归：**348 passed，13 warnings，18.08 s**。当时临时预览增至 185 食材 / 91 菜谱，手机宽度实测甘蔗/羊肉混合匹配、茨菇及别名、竹蔗/马蹄、未知名称提示及慈姑 100 g 营养确认；无未捕获异常或失败接口。此次只改数据、导入脚本、测试与文档，未重跑前端构建；真实模型和微信真机仍未验收。

## 当前进度（2026-11-21）

- 已实现：确定性营养/能量计算、硬过滤与排序、档案/日记/反馈、LangGraph 嵌套子图、HC-1/2/3 与 HC-4 目标确认、后台审核与追踪。
- 对话每轮清理工具轨迹、营养、卡片与安全状态，保留有限历史和条件；会话归属由服务端校验，同会话使用单进程锁，记餐以每轮 `trace_id` 生成幂等键。
- HC-1 可跳过；HC-2 可编辑名称、克数、份数或取消；HC-3 仅可调整已授权条目的数量和餐次，不能换食物，确认后才写入。对话记录日期固定为该轮服务器日期，恢复时不采信客户端改日期。
- 模型只可调用 allowlist 中的读工具，不能调用写工具；需求/食谱结构用 Pydantic 校验，输出核对工具数值与单位。校验失败走确定性模板改写并二次校验，不是再次调用模型。
- 推荐反馈按 `user_id` 隔离；食材仅由服务器名称/别名映射，未识别或忽略项质量保留在覆盖率分母中；未知营养为 `None` 而非 0。低覆盖率不参与营养贴合评分，零摄入比率正确计算；厨具须完整包含菜谱所需集合。
- 新日记保存营养快照与原菜名，幂等按用户隔离；注销删除当前用户数据库数据与内存 checkpoints。
- 后台仍为单页 HTML：可编辑步骤、图片、描述、厨具；支持当前值与待审草稿对比、审核时重验目标及食材引用；非阻断告警需 `ack_warnings`，能量与 `4P+4C+9F` 偏差超过 15% 告警。
- 小程序十个页面统一暖白/绿色视觉层次；聊天增加本机历史及中断草稿、重试、防重复发送、可编辑 HC-2 与只读食物的 HC-3，修复手机宽度输入框。首页/餐盘空记录显示零，但未知营养仍显示缺失；隐藏热量跨页同步，规则与模型输出区分标识，隐私说明按真实数据流更新。
- 首次档案创建按 PostgreSQL/SQLite 方言冲突忽略后重查，不回滚调用方其他修改。会话索引在数据库中，但 `InMemorySaver` 不跨服务重启持久化。
- 知识库代码已实现：`Recipe.knowledge_version` + 独立 `RecipeEmbedding`（document/hash/model_key/recipe_version/vector）；召回限定硬过滤允许 ID、当前内容哈希/模型/版本，SQL 失败用 savepoint 回退规则，读取不即时索引。
- 审核事务使旧向量失效并递增版本，食材更新波及全部引用菜谱，删菜同事务删向量；提交后 PG/嵌入配置可用时尝试回填最多 16 条，失败保留已审核内容与待索引状态。后台新增状态/补建入口及费用确认，接口需管理员鉴权，模型不能触发管理写操作；真实 PG 行为待验收。

### 待办与生产边界

- SSE/小程序流式输出、微信真机与合法域名；openid → `msgSecCheck` 链路尚未完整，不能把本地内容规则称为微信安全验收。
- 持久化 checkpointer、多进程会话锁、真正的 Redis 限流与缓存；PG/pgvector 代码待真实数据库集成验收。
- 提示词版本/diff/回滚、独立真实 bge/LLM 评测与检索消融；照片识别为可选项。
- 全套生产部署验收、密钥更换、日志脱敏与保留/清理策略。已有 asyncpg、Alembic 与全栈 Compose/Nginx 编排（本机未安装 Docker，未构建验收），但 SQLite 用户数据迁移、恢复及一致性校验仍待实施，不是只改 URL；尚无 `uv.lock`。

## 开发日志

### 2026-12-01（部署说明校正）

- 核对 `compose.yaml`：已是全栈编排（postgres/pgvector、redis、api、admin-web、nginx），此前 README 中“Compose 只有数据库”“不是完整 Docker/Nginx 部署”的表述已过时，本次改为按实际编排描述。
- 新增“Docker Compose 全栈”操作指引：构建、`alembic upgrade head`、容器内 `seed_data`、8080 入口与 `/docs` 未反代说明；同时标注 H5 预览、合法域名、HTTPS 与备案仍属上线步骤。
- 本机未安装 Docker，以上命令未实机执行；不把文档更新记为部署完成。

### 2026-11-21（PostgreSQL / pgvector 知识库代码）

- 修改前备份 `D:/shiheng-before-pgvector-20261121-161018.zip`：144 个源码/文档文件 + 3 个一致性数据库快照，147 项 SHA-256/ZIP CRC 校验通过；这是当时当前状态，不是最初原版。不含 `.env`，含数据库数据，仅本机保管。
- 新增持久化向量、审核版本失效/回填、只读语义召回与规则降级、后台知识库状态/补建、索引 CLI；默认数据库改为 PG，新增 Alembic 与独立数据库 Compose。具体架构及命令见上文，不把代码实现写成已部署。
- 已确认验证仅包括离线 PG 迁移 SQL、ORM DDL 与密码 URL 编码检查通过；原有 **372 项回归再次通过，13 条 LangSmith 警告，32.85 s**。新增知识库专项测试及浏览器仍在进行，最终总数/范围待主流程完成后补记；未设置专用 URL 的真实 PG 集成测试显式 skip，不算通过。
- 真实 PG 迁移/pgvector 查询、真实 bge-m3/LLM 未验收。本机未发现 Docker/PG 命令或服务环境；未安装/启动 Docker，未热重启旧预览、未切原库、未改原 `.env`/模型密钥、未搬用户档案。新依赖仅在临时测试目录安装。
- 旧 8000/10086/10087 仍为临时 SQLite 185/139；新版隔离 8020/10088 也是独立临时 SQLite，ready=0、pending=139、configured=false，不是 PG 预览。

以下保留各批次历史事实；旧内存向量架构、311/348/372 测试结果及耗时不代表本轮 PG 验收。

### 2026-11-21（原有食材配套菜谱补充）

- 修改前保存 `D:\shiheng-before-more-recipes-20261121-154919.zip`：144 个源码/文档文件、3 个 SQLite 一致性快照，共 147 项 SHA-256/ZIP CRC 校验通过；两个原业务库文件哈希未变。备份不含 `.env`，但含数据库数据，仅本机保管；这是本批修改前状态，不是最初原版。
- 重读原任务书并核对检索到理由生成的实际链路：JSON 种子导入 SQLite，可选 bge-m3 内存向量 + RRF，召回结果与程序营养值提供给模型生成理由，属于基础结构化 RAG；不是已完成 PostgreSQL/pgvector。当前临时预览模型关闭，不声称真实向量效果已验收，本批不做数据库迁移；具体边界见 `docs/DEVELOPMENT.md` §5.3。

- 为原有食材追加 **48 道菜谱**，当前 **185 食材 / 139 菜谱**；本批使用 88 种原食材，原食材已有配套菜的数量由 72 增至 120（含调味料）。补充鸡胸肉炒西葫芦、芹菜炒牛肉、荷兰豆炒虾仁、蒸鳕鱼、四季豆、腐竹木耳、早餐和杂粮粥等；明确干重/可食净重、充分熟透、冷藏浸泡及总耗时，不宣称家庭示例经过试做或营养实测。
- 新增 24 项回归，完整后端 **372 passed，13 warnings，31.68 s**；手机宽度验证七组原食材找菜、银耳雪梨羹详情、60 分钟排除长浸泡菜、已知/未知混合，并复测甘蔗/茨菇等上一批功能，无横向溢出、未捕获异常或失败接口。本批未改前端源码或重跑构建；真实模型和微信真机未验收。
- 只增量导入临时预览库，原 91 道菜内容、全部食材文件、旧关联 ID 及临时库用户记录保留；两个原业务库哈希未变。没有启用外部模型或迁移原库，预览保留运行。

### 2026-11-21（地方食材与配套菜谱扩充）

- 修改前备份 `D:\shiheng-before-catalog-20261121-152813.zip`，含 143 个源码/文档文件及 3 个 SQLite 一致性快照，146 项逐一 SHA-256/ZIP CRC 校验通过；原数据库只读备份、文件哈希未变。该备份是本次扩充前状态，不是最初原版；不含密钥，含数据库数据请仅本机保管。
- 原因是旧种子只有 157 种食材、55 道菜谱，没有甘蔗和茨菇，并非输入错误。新增 **28 种食材、77 个别名、36 道菜谱**，合计 **185 / 91**；每种新食材都有配套主料菜，原条目不变。包含甘蔗羊肉汤/马蹄水/排骨汤、茨菇烧肉/清炒/焖鸡，以及沙葛、粉葛、藕带、儿菜、芥蓝、地方叶菜和菌菇等。
- 名称明确区分：茨菇兼容慈姑/慈菇/茨菰，但不包含药用山慈菇；甘蔗兼容竹蔗，荸荠兼容马蹄。24 种新食材营养待核验，4 种有公开来源的部分字段，缺失不当零；甘蔗煮味弃渣的糖分溶出未知，不拿甘蔗汁冒充，菜谱含处理说明。来源、净重/干重口径和授权限制见 `docs/DEVELOPMENT.md`。
- 增量导入不重算旧菜厨具，不覆盖后台编辑、旧别名/营养或 ID；新增食材/菜谱在同一事务提交，缺失配料引用整批回滚。未使用 `--force`；重复导入和保留档案/日记/收藏的行为有回归覆盖。
- 新增 37 项回归，最终后端 **348 passed，13 warnings，18.08 s**；手机宽度浏览器通过截图中的羊肉/牛肉/甘蔗、茨菇及别名、竹蔗/马蹄、未知名称混合、详情缺失提示与慈姑 100 g 营养确认，无未捕获异常或失败接口。本批未改前端源码，未重跑构建，不代表真实模型或微信真机验收。
- 实际只扩充已备份的临时预览库，原业务库文件哈希未变、临时库原用户记录保留；8000/10086/10087 均 HTTP 200，服务保留运行，外部模型仍关闭。种子文件已更新，但原业务库尚未导入新增条目，切回原配置前应先核对目标数据库并备份，不盲目清库。

### 2026-11-21（预览加载故障恢复）

- 原因核实：此前验证结束后停止了临时预览服务，10086 不再监听，浏览器旧页面继续请求日记分块而报 `ChunkLoadError`；这是交付时停止服务造成的可用性问题，不能用“构建通过”代替实际可访问验证。
- 修改前先保存当前源码快照 `D:\shiheng-current-source-20261121-151554.zip`，143 个文件，ZIP 完整性及逐项 SHA-256 校验通过。**这不是最初修改前的原版备份**；未包含 `.env`、业务数据库、依赖和构建产物，恢复前需先对比并确认，不能盲目覆盖。
- H5 开发输出独立到 `dist-h5-dev/`，JS 分块稳定命名并禁用缓存，生产哈希策略保留；这是防止构建目录冲突和旧缓存干扰的加固，不代表已经证实旧源码被覆盖。
- 一键启动改为发现真实 Python/uvicorn、跳过 WindowsApps 商店占位程序、正确引用目录；增加只读 `--check`、已占用端口保护和 HTTP 就绪检查，不再固定等 20 秒就打开页面。当前机器 `--check` 成功找到 Python 3.14；未通过启动脚本连接原业务库。
- 恢复后在用户浏览器强刷并检查餐盘/页面分块 HTTP 200、`Cache-Control: no-store` 和无控制台错误；独立手机宽度浏览器复测十个页面、HC-1 跳过、HC-2 修改计算/取消、HC-3 取消、食材无匹配、非法克数提示、跨页隐藏热量通过。
- 重新执行：后端 **311 passed**，类型检查和 H5/微信构建通过；原有依赖弃用及 H5 包体积警告仍在。当前 8000/10086/10087 预览保留运行，后端仍指向本轮临时测试库，**不是用户原业务库**；模型密钥为空，真实模型及微信真机未验收。切换正常数据前必须先确认并停止这些测试服务，再用原配置启动，不能仅凭端口已经响应就认为使用了原数据库。

### 2026-11-21

- 修复跨轮状态残留、会话越权及重复写入边界，加入会话锁、每轮 trace 幂等、HC-1/2/3 校验与取消、服务端日期固定和注销检查点清理。
- 收紧模型工具 allowlist、结构/数值/单位校验；失败用模板修复并复验。LLM 客户端延迟创建并在退出时关闭，异常降级；无模型仍支持规则推荐与显式数量抽取。
- 修复推荐反馈隔离、食材映射与营养覆盖率、日记快照/原菜名、零值比率和厨具完整集合过滤；推荐理由带生成来源标识。
- 完善后台菜谱编辑与审核对比、引用重验和告警确认；后台 schema 拆至 `schemas/admin.py`，共用鉴权在 `api/deps.py`，文本确认模型在 `schemas/kitchen.py`。
- 修复口语记餐数量解析：保留 `200 克鸡胸肉`、明确份数和别名，名称精确匹配，未知项明确提示；仅无数量食材使用标明估算的默认克数，不能把已给克数吞掉或用旧推荐替代。
- 修复首次打开首页的并发建档 500：SQLite `ON CONFLICT DO NOTHING` 后重查，双独立连接回归覆盖唯一行、用户隔离与调用方事务保留。
- 前端整理首页和聊天层次、确认表单、本机历史/草稿、失败重试与请求互斥；HC-3 食物只读、每日汇总与每份营养标签区分；输入框、开场按钮和底部安全间距在手机宽度复查。空餐盘显示 0，未知营养仍显示缺失；热量隐藏跨页同步，隐私说明不再声称数据只留本地。
- 规则推荐/抽取/解读不冒充 AI 生成；接口来源字段与首页、聊天、文本分析、菜谱详情展示对应。抽出聊天缓存、显示偏好和 API 错误处理，补关键安全/事务约束的简短中文注释，没有为拆分而拆分确定性服务。
- 完整后端 **311 项通过**；类型检查、H5/微信构建通过（依赖弃用及 H5 包体积告警保留）。手机宽度浏览器完成主要读取/计算与确认取消链路，后台提交审核未获工具权限，具体范围见上文“测试”。测试/预览只用临时数据库，未修改用户业务库；真实模型与微信真机未验收。

以下 2026-11-20、2026-11-15 条目保留为历史记录，不代表当前已完成全部验收。

### 2026-11-20

- 客户端整体重做：全局改为暖白底 + 叶绿主色，统一卡片圆角、按钮、间距与空态；底部四个 tab 改为自绘图标（普通/选中两套），H5 与微信构建均生效。
- 首页重构：新增「今日已摄入 / 目标 / 还可摄入」卡片（接 `/diary/day`，展示三大营养素进度）、三个快捷入口（AI 选菜 / 食材找菜 / 记一餐）；筛选默认收进抽屉，首屏直接看菜；菜谱卡改为食物图标 + 热量徽章 + 标签 + 描述。
- AI 选菜页：改为品牌头部栏 + 历史/新对话；空会话给出 4 个可点的开场问题；工具调用折叠为「执行过程 · N 步」；菜谱卡增加食物缩略图。已实测走通「开场问题 → 餐次澄清 → 推荐结果」完整链路。修复重开小程序后仍沿用旧会话、但界面显示新问候的错位：现在会提示「上次的会话还在」。
- 餐盘页：每个餐次标题右侧增加「+」，点击直达添加表单并自动选中该餐次、滚动到表单；无记录时汇总显示 0 而不是破折号，补充剩余/超出热量提示。
- 我的页：改为头像 + 绿色目标卡（热量 / BMI / 三大营养素）+ 三项统计 + 带图标的功能入口。
- 菜谱详情：新增食物头图区；收藏 / 做过 / 不喜欢收进底部固定操作栏，正文预留安全间距，滚动不遮挡。
- 新增 `src/utils/dish.ts`：统一菜品 emoji、分类底色与时段问候，首页、对话、详情共用。
- 其余页面（档案、收藏、食材找菜、文本分析、隐私）顶部统一为同色渐变头部；收藏列表改为带食物图标的卡片，与首页一致。
- 二级页返回：档案、收藏、食材找菜、文本分析、隐私页统一补页内「‹ 返回」（`src/utils/nav.ts`），直接打开无上一页时回推荐首页；顺带修掉食材找菜输入框与下方标签贴边的问题。
- 验证：H5 逐页走查（首页、AI 选菜完整对话、餐盘按餐次添加并删除、我的、菜谱详情、收藏/取消收藏）通过；`npm run build:h5` 与 `npm run build:weapp` 均构建成功，`dist/` 已包含 tabBar 图标。

### 2026-11-15

- 补齐小程序页面：餐盘、我的、现有食材找菜、文本食谱分析、收藏反馈、隐私与数据；档案页改为走后端接口。
- 对话页重写：接入 `/chat` 与 `/chat/resume`，支持澄清、食材确认、写入确认三类中断卡片，展示工具调用轨迹与 AI 标识，支持会话恢复。
- 菜谱详情页增加收藏/做过/不喜欢/加入餐盘与 AI 营养解读。
- 新增管理后台 `admin/index.html`：9 个页签，令牌鉴权，写操作统一走审核草稿。
- 修复：`/recommend` 与 `/recommend/chat` 未注入档案标签，可能绕过过敏原硬过滤；现统一从档案注入。
- 修复：医疗类提问命中不足（如「糖尿病……降血糖的药」）会进入澄清流程；补充医疗问法规则。
- 修复：不存在的会话调用 `/chat/resume` 会被当作新会话跑完返回 200；现在先校验检查点，无中断返回 409。
- 修复：写接口依赖会话退出时提交，客户端紧接着的下一次请求可能读不到刚写入的草稿；改为在写接口内显式提交。
- 回归：47 项端到端检查（基础接口、档案、推荐与过敏原、食材找菜、文本分析、解读、三条中断流程、安全拦截、日志、收藏反馈、后台全接口）全部通过。
- 安全边界复核：提示词套取、忌口字段注入、越权改过敏原、医疗问药、超范围请求均被正确拦下；触发式复测对话链路下过敏原硬过滤（无蛋类卡片）。
- 安全加固：CORS 由 `*` 改为本机 H5/后台白名单（`CORS_ORIGINS` 可配）；`/chat/resume` 失败不再回显内部异常类型；档案列表输入限长（≤30 条、单条 ≤30 字）。
- 数值一致性修复：数字白名单补入本次营养结果（此前引用工具算出的数值会被误判为编造）；「今天吃了多少热量」改为确定性合计句 + 模型解读，保证先给准确数字。
- 记录饮食修复：此前「我吃了 X」匹配不到菜名时会静默复用上一轮推荐的第一张卡，导致弹出与内容无关的确认框且记录错菜；现在先解析本轮消息里的真实菜名并查库（`_eaten_foods` / `_find_recipe_by_name`），库中未收录则诚实说明不写入、不弹卡片；餐次也改为从「早上/中午/晚上」推断。同时新回合不再沿用累积的 `cards`，上一轮卡片改存 `last_cards` 仅用于「帮我记一下」的上下文回退，确认框下方不再重复展示旧推荐。
- 菜谱库扩充：由 20 道增至 55 道，新增咖喱鸡、清蒸鲈鱼、香煎三文鱼、香菇滑鸡、番茄牛腩、冬瓜/玉米/山药/莲藕排骨汤、地三鲜、干煸豆角、干锅花菜、酸辣白菜、芹菜炒香干、苦瓜炒蛋、鸡蛋羹、小米粥、燕麦牛奶粥等，补齐「酸甜 / 甜鲜 / 微辣」口味标签与汤羹、主食、凉菜分类的覆盖；食材库补入咖喱块（含麸质、乳制品过敏原标记）。
- 种子脚本改为按名称增量导入：已有菜谱/食材跳过，新增的自动补入，不必 `--force` 清库即可扩容（避免误删日记与收藏）。
- 修复：写入确认卡片点「确认记录」时前端提交的是空对象 `{}`，LangGraph 将其视为「没有恢复值」，同一中断被反复弹出且写库不执行（表现为确认后没加进餐盘）；`/chat/resume` 现对空答案补哨兵值，确认后正常写入并返回「已经记到今天的晚餐了」。
- 食材找菜修复：主料覆盖率为 0 的菜不再当作「能做」，只报调料时会直接说明没匹配到；回复按「主料齐全 / 还差一两样」分层，不再出现「找到 8 道」但每道都 0% 的自相矛盾。
- 对话营养问答修复：「今天吃得怎么样」不再误答“没有记录”——日期参数兜底到今天，工具结果截断上限放宽到 6000 字符，系统提示注入当天日期；「红烧肉一份多少热量」改为先给确定性结论（每份 691 kcal、蛋白/脂肪/碳水/钠、营养覆盖率），再给建议。
- 记录饮食支持克数：直接说「晚上吃了 200 克鸡胸肉」也能记，食材库命中即按克数算营养；没说克数时按 100 g 估算并在确认卡标明，前端条目显示实际克数。
- 忌口硬过滤补齐：`exclude`（如「不吃牛肉」）现在会在 SQL 层按菜名与食材别名排除，不再只是摆设。
- 文本分析确认兜底：未填克数时按原始数量+单位换算（`2 个鸡蛋`≈100 g），不再被当成 2 g。
- 修复同一会话跨轮残留：工具调用标签每轮重置，不再把上一轮的 `log_meal` 等显示在本轮回复上。
- HC-4 目标下限不再静默夹取：低于安全下限（1200 kcal 且不低于 BMR）时返回原因与两个选项（按安全下限调整 / 仅浏览通用菜谱），确认后才继续；选择「仅浏览」时隐藏个性化目标与达成率，可随时恢复，且不提供绕过下限的入口。
- 推荐排序补齐：营养目标贴合度计入结构化推荐（`/recommend` 与对话推荐同一公式）；档案新增菜系偏好（只加分不淘汰）与常用厨具（SQL 硬过滤，只推荐能做的菜）；菜谱按名称/分类推断所需厨具并落库。
- 调用日志可追溯：回填真实 `latency_ms`、输入/输出文本、输入输出 token 与 trace 详情（意图、需求、校验、工具）；中断回合也留痕；新增按日调用量/token/成本估算与单条 trace 详情接口，后台调用日志页展示成本与输出。
- 验收用例：新增 `backend/tests/test_acceptance.py`（40 项），覆盖 BMR/TDEE 边界、<18 与 HC-4 下限、30 条需求解析、≥50 条过敏原硬过滤、排序可复现、营养贴合度参与、厨具过滤、A5 数值一致性。

## 设计原则

1. **确定性优先**：营养计算、BMR/TDEE、硬约束过滤、排序打分全部程序实现，LLM 只做需求理解和文本生成
2. **身份不由模型决定**：user_id、过敏原、忌口从服务端注入
3. **最小权限**：模型仅可调用 allowlist 内的读工具，写入由服务端在用户确认后执行
4. **全链路降级**：每个环节失败都有兜底
5. **AI 内容强制标识**：界面标注「AI 生成」，健康建议声明非医疗建议
