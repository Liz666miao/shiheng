# 食衡 —— 项目精简说明

> 交接用；现状更新于 2026-11-21。任务书目标不等于已实现，历史验证不等于本轮验收。

## 一句话项目

基于大语言模型的个性化菜谱推荐与营养分析微信小程序。用户使用小程序，管理员使用 Web 后台；核心是“确定性计算 + LLM 理解表达”。

## 当前技术栈

- **后端**：Python 3.11+、FastAPI、Pydantic 2、SQLAlchemy async + asyncpg；依赖含 pgvector、Alembic，aiosqlite 保留离线兼容，以 `backend/requirements.txt` 为准。
- **智能体**：LangGraph StateGraph 嵌套子图、`interrupt()` / `Command(resume)`，检查点为 `InMemorySaver`，不是持久化会话执行状态。
- **数据库**：源码默认 PostgreSQL；Alembic `0001_initial → 0002_recipe_vectors`、仅独立 pgvector 数据库的 Compose 已有。显式 SQLite 仅旧预览/离线测试；Redis 与 `uv.lock` 尚无。
- **检索**：`services/recipe.py` + `embedding.py`。已实现 bge-m3 HTTP（1024 维）、`recipe_embeddings` 持久化、pgvector 余弦 SQL 与标签/规则、RRF 融合，无内存向量缓存；未配置、缺有效索引或失败则走规则。真实 PG/模型尚未运行验收。
- **LLM**：豆包 OpenAI 兼容接口，模型名由后端配置；客户端延迟创建、退出关闭，异常降级。无模型时规则推荐和显式数量文本抽取仍可用，闲聊固定提示，不冒充 AI。
- **认证**：HMAC 签名自定义令牌，非标准 JWT。仅微信未配置时允许共享 `local` 开发身份；配置后登录失败为 401/502，不回退 local；失效 Authorization 为 401。
- **前端**：Taro 4 + React 18 + TypeScript + SCSS；后台仍为 `admin/index.html` 原生 HTML/JS 单页。

## 真实路径

```text
shiheng/
├── backend/
│   ├── app/
│   │   ├── api/deps.py        公共用户鉴权
│   │   ├── api/v1/            agent.py / auth.py / recipes.py / recommend.py
│   │   │                     profile.py / diary.py / kitchen.py / favorites.py / admin.py / energy.py
│   │   ├── agents/            orchestrator.py / flows.py / tools.py / generate.py
│   │   │                     state.py / errors.py；recipe_agent.py 为旧推荐流程
│   │   ├── services/          检索、营养、能量、身份、日记、过滤、校验、内容安全等
│   │   ├── schemas/           请求响应模型（含 admin.py、kitchen.py）
│   │   ├── db/                models.py / database.py
│   │   ├── core/config.py     配置定义
│   │   ├── external/llm.py    豆包适配
│   │   └── data/              静态种子：185 种食材、139 道菜谱
│   ├── tests/                 离线回归与显式启用的 PG 集成测试
│   ├── scripts/seed_data.py   按名称增量导入，不自动向量化
│   ├── scripts/index_recipes.py  只读状态 / 显式回填
│   ├── alembic.ini
│   ├── migrations/           env.py、0001_initial、0002_recipe_vectors
│   └── requirements.txt
├── compose.yaml              仅独立 pgvector 数据库
├── miniprogram/               十个页面，支持 H5/微信构建
├── admin/index.html           管理后台
├── docs/DEVELOPMENT.md        开发说明
├── docs/PRD.html              原要求及现状差距
└── README.md                  启动、接口与历史日志
```

当前没有 `agents/nodes/`、`agents/tools/` 或 `app/rag/`；工具在 `tools.py`，检索在 services。RAG 是流程而非格式：JSON 仅作种子，运行知识存于数据库；召回菜谱与确定性营养交给模型生成理由。PG 向量知识库与审核版本一致性已有代码，未完成真实运行验收，详见 `docs/DEVELOPMENT.md` §5.3。

## 当前架构与目标架构

源码：小程序/后台 → REST 鉴权与校验 → 确定性服务 / LangGraph → PostgreSQL 业务表与 pgvector 向量表；可选豆包与 SiliconFlow。数据库保存会话索引，执行检查点仍在内存中，重启后不能保证继续中断。

实际运行：8000/10086/10087 保留旧版后端临时 SQLite（185/139），未热重启/切库；新版 8020/10088 接独立临时 SQLite，状态为 ready=0、pending=139、configured=false，非 PG 预览。本机未发现 Docker/PG 命令或服务环境，真实 PG 迁移、pgvector 查询、真实 bge/LLM 均未验收；原业务库、原 .env、模型密钥未改。

后续：PG 真实集成与数据迁移校验、Redis 限流缓存、持久化 checkpointer、多进程锁、SSE/微信流式、生产部署。A6 管理员助手、照片识别等不能标记为完成。

## 2026-11-21 已确认实现

- 档案/目标、菜谱推荐与详情、营养计算、食材找菜、文本分析、日记统计、收藏反馈、后台审核与日志接口；完整清单见 README，不固定接口总数。
- 每轮清理工具轨迹、营养、卡片及安全状态，保留有限历史和条件；服务端校验会话归属，单进程同会话锁，每轮 `trace_id` 生成记餐幂等键。
- HC-1 可跳过；HC-2 可改名称、克数、份数或取消；HC-3 只能改授权条目的数量与餐次，不可换食物，确认后写入；对话记录固定为该轮服务器日期。HC-4 提供安全下限确认/通用浏览。
- 模型受工具 allowlist 限制，不能调用写工具；需求/食谱结构由 Pydantic 校验。工具结果数值白名单与单位校验失败时，用确定性模板改写并二次校验，不再次调用模型。推荐理由带 `ai_generated` / `reason_source`。
- 推荐反馈按 `user_id` 隔离；仅信服务器食材名称/别名映射，未知或忽略食材质量保留在覆盖率分母中；未知营养为 `None`，低覆盖率不参与营养贴合评分，零值比率正确计算。
- 新日记保存营养快照和原菜名，幂等按用户隔离；厨具必须完整包含菜谱所需集合；注销清理当前用户数据库数据与内存 checkpoints。
- 后台可编辑步骤/图片/描述/厨具；审核展示当前值与待审草稿，批准前重验目标和食材引用；非阻断告警须 `ack_warnings`，`4P+4C+9F` 偏差超过 15% 告警。
- schema 拆分至 `schemas/admin.py`、`schemas/kitchen.py`，公共用户鉴权位于 `api/deps.py`；保留关键安全、事务与数量约束的简短中文注释。
- 首次档案并发创建按 PG/SQLite 方言冲突忽略后重查，不回滚调用方事务；记餐精确映射名称/别名并保留明确数量，未知菜名不误用旧卡片。
- 新知识库代码：`Recipe.knowledge_version` + `RecipeEmbedding`，共 12 张 ORM 表（PG 另有 alembic_version）。嵌入校验数量/index/维度/有限值/范数；召回限定硬过滤允许 ID、内容哈希、模型标识与当前版本，SQL savepoint 失败回退规则，读取不补建。
- 审核事务递增版本并删除旧向量；食材更新涉及全部引用菜谱，删菜同事务删向量。提交后 PG/嵌入配置可用时最多补建 16 条，失败保留规则可读与待索引；后台知识库状态/费用确认按钮、鉴权 GET `/api/v1/admin/knowledge` 与 POST `/api/v1/admin/knowledge/reindex` 已有，模型不能触发管理写操作。真实 PG 验收待补。
- 前端整理首页/聊天视觉与错误、空态；本机历史和确认草稿可恢复，避免重复发送；HC-2 可编辑，HC-3 食物只读。隐私说明、规则/模型来源与每份/当日标识同步校正，隐藏热量跨页生效。

## 验证状态

本节保留此前整理阶段的验证；新知识库专项与浏览器尚在进行，见下文“知识库代码与验证状态”，不沿用旧结果冒充本轮通过。

首次整理时后端完整 `pytest tests/ -q`：**311 passed**（扩充后的最新结果见文末开发记录）；13 条 Python 3.14 / LangSmith 弃用警告。验收与厨具用例使用 `tmp_path` SQLite 和静态种子，禁止外网、`.env` 与业务库；规则/模拟模型回归不等于真实 LLM 独立评测。

前端类型检查、H5/微信构建通过；H5 有包体积及 Webpack 弃用警告。独立临时库的手机宽度浏览器走查覆盖首页/详情/餐盘/档案/收藏空态/隐私/我的、食材匹配及无匹配、文本分析无效克数与计算、跨页隐藏热量、HC-1 跳过、HC-2 修改计算/取消、HC-3 取消，无横向溢出或未捕获异常。后台仅走查概览/列表/编辑表单，审核提交被工具权限拦截，未重试绕过；写入/审核有隔离接口测试，不宣称全部写按钮通过浏览器验收。真实 LLM 与微信真机未测；本轮未动用户业务数据库。历史日志仍保留在 README。

## 配置与启动

配置字段以 `backend/app/core/config.py` 为准，首次可从 `.env.example` 复制，勿覆盖已有配置。常用项：`DATABASE_URL`、`DOUBAO_API_KEY/BASE_URL/MODEL`、`SILICONFLOW_API_KEY`、`EMBEDDING_MODEL/BASE_URL`、`WECHAT_APPID/SECRET`、`JWT_SECRET_KEY`、`ADMIN_TOKEN`、`CORS_ORIGINS`。`JWT_*` 是历史命名，不能据此称标准 JWT；`REDIS_HOST/PORT` 字段不代表已接入 Redis。

安全准备的完整命令见 README“快速开始”：先经用户批准安装/启用 Docker（本次未执行），在根目录为独立数据库设置无默认值的 `POSTGRES_PASSWORD`，执行 `docker compose up -d postgres` 并确认 healthy。Compose 使用 `pgvector/pgvector:0.8.2-pg17`，仅绑定 127.0.0.1:55432、独立卷，不是全套部署。密码通过安全输入提供，不粘贴日志；已有卷不能靠改变量重置密码。

在同一 PowerShell 终端继续后端步骤（仅独立开发库，每步成功后再继续）：

```powershell
Set-Location D:\shiheng\backend
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:DATABASE_URL = "postgresql+asyncpg://shiheng:$([uri]::EscapeDataString($env:POSTGRES_PASSWORD))@127.0.0.1:55432/shiheng"
python -m alembic upgrade head
python -m scripts.seed_data
python -m scripts.index_recipes --status
# 配好后端嵌入密钥、确认发送内容与调用费用后再补建
python -m scripts.index_recipes
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

源码默认 URL 为 `postgresql+asyncpg://shiheng@127.0.0.1:55432/shiheng`，无密码；已有 .env 不覆盖。PG 启动只读检查 `0002_recipe_vectors` 与 vector 扩展，不自动 create_all；首次迁移需扩展安装权限。新依赖仅在临时测试目录安装，实际环境须安装 requirements。换原库前另做备份、数据迁移及关联/档案/日记校验；改 URL、迁移表结构或 seed 不会搬迁用户记录。

以下前端代码块分别从项目根目录新开终端执行：

```powershell
# H5（10086）
cd miniprogram
npm install --legacy-peer-deps
npm run dev:h5
# 微信构建：npm run build:weapp
```

```powershell
# 后台（10087）；开发默认令牌 shiheng-admin，对外部署必须更换
python -m http.server 10087 --bind 127.0.0.1 --directory admin
```

根目录 `启动.bat` 自动查找真实 Python（跳过 WindowsApps 占位程序）、检查依赖、跳过已占用端口，并等待后端/H5/后台 HTTP 就绪；`启动.bat --check` 只检查依赖，不连接业务库。它不代替依赖安装与开发库准备，也不会强制关闭现有服务。H5 开发输出独立为 `dist-h5-dev/`，开发分块固定文件名并禁用缓存；生产仍用哈希文件名。

2026-11-21 预览故障恢复前已保存当前源码快照 `D:\shiheng-current-source-20261121-151554.zip`（143 个文件，逐项 SHA-256 校验）；这是修复前的当前状态，不是最初修改前版本，不含密钥和业务数据库。此前测试收尾关闭预览导致旧页面分块无法加载；恢复服务并强刷后页面正常，本次交付保留临时数据预览运行，原业务库未动。正常使用原配置前需先确认并停止测试服务，不能把端口占用视为已经连接原库。

种子只新增，保留同名条目的 ID、别名、营养及后台编辑；缺失引用整批回滚，不自动 embedding。**PG 禁用 `--force`**；仅明确可废弃的 SQLite 测试库可用且会清空全部业务表，正常启动禁用。索引 CLI 只允许 PG，`--status` 不调用模型，正常模式默认每批 16 条循环回填。

## 2026-11-21 知识库代码与验证状态

修改前备份 `D:/shiheng-before-pgvector-20261121-161018.zip`（144 源码/文档 + 3 一致性数据库快照，147 项 SHA-256/ZIP CRC 通过），是当时当前状态而非最初原版；不含 .env，含数据仅本机保管。

离线 PG 迁移 SQL、ORM DDL 及密码 URL 编码检查已通过；原有 **372 项再次通过，13 条 LangSmith 警告，32.85 s**。新增知识库专项测试与浏览器仍进行中，最终总数和范围待主流程补记；真实 PG 集成用例缺少专用 `SHIHENG_TEST_POSTGRES_URL` 时显式 skip，不计通过。真实 PG 迁移/查询、真实 bge/LLM、微信与全套部署未验收，未修改原库/.env/模型密钥或自动迁移档案。

以下扩库及预览记录保留为历史；旧测试总数/耗时和内存架构不改写为本轮结论。

## 2026-11-21 地方食材扩充

扩充前已备份 `D:\shiheng-before-catalog-20261121-152813.zip`：143 个源码/文档文件及 3 个 SQLite 一致性快照，共 146 项 SHA-256/ZIP CRC 校验通过；原业务库只读备份后文件哈希未变，备份不含密钥，包含数据库数据请仅本机保管。这是扩库前当前版本，不是最初原版。

新增 **28 种食材、77 个别名、36 道菜谱**，合计 **185 / 91**。甘蔗配羊肉汤/马蹄水/排骨汤；茨菇支持慈姑/慈菇/茨菰，并配烧肉/清炒/焖鸡；其余覆盖荸荠、茭白、沙葛、粉葛、藕带、儿菜、芥蓝、佛手瓜、菱角、地方叶菜和菌菇，每种都有主料菜。原 157 食材和 55 菜谱不改；只对当前临时预览库增量导入，原业务库未扩库，模型仍关闭。

营养不是全部补齐：4 种有公开来源的部分字段，24 种暂空；缺失纤维不当零，甘蔗煮味弃渣的糖分溶出未知，不拿甘蔗汁数值替代。每 100 g、净重/干重、kJ 换算及来源授权限制见 `docs/DEVELOPMENT.md` 的“地方食材扩充与数据口径”；非完整营养不得标成低糖/低热量。

扩充后完整后端回归 **348 passed**（13 条 LangSmith 弃用警告），新增 37 项覆盖别名/匹配、空营养、硬过滤、幂等导入及事务回滚。手机宽度浏览器验证羊肉/牛肉/甘蔗、茨菇及别名、竹蔗/马蹄、未知名称混合和慈姑 100 g 营养确认；未捕获异常或失败接口。临时库原用户记录对比一致、原业务库文件哈希未变；本批未改前端源码，未重跑构建，不代表真实模型或微信真机验收。

## 2026-11-21 原有食材菜谱补充

修改前备份 `D:\shiheng-before-more-recipes-20261121-154919.zip`（144 个源码/文档文件和 3 个一致性 SQLite 快照，共 147 项校验通过）。新增 **48 道**原食材菜谱，总数为 **185 种食材 / 139 道菜谱**；使用 88 种原食材，原 157 种中曾用于菜谱的数量从 72 增至 120（包含调味料，不等于全部都是主料）。原 91 道菜与完整食材文件不变。

新增包括鸡胸肉炒西葫芦、香菇蒸鸡胸肉、芹菜炒牛肉、荷兰豆炒虾仁、清蒸鳕鱼、清炒四季豆、腐竹炒木耳、银耳雪梨羹及早餐主食；明确干货干重、去骨去壳净料、实际厨具和含浸泡的总耗时。只增量导入当前临时预览，旧 ID/内容及用户记录保留、原业务库哈希不变；没有迁移数据库、启用外部模型或重新核实全部旧营养来源。

本批新增 24 项回归，完整后端 **372 passed，13 warnings，31.68 s**；手机宽度实际验证七组新增菜谱匹配、银耳雪梨羹详情、60 分钟过滤及未知食材混合，并复测甘蔗/茨菇上一批功能，无横向溢出、未捕获异常或失败接口。本批未改前端源码或重跑构建；模型和微信真机仍未验收，预览保留运行。

## 后续待办

1. SSE/微信流式、微信真机、合法域名与隐私授权联调；openid → `msgSecCheck` 链路未完整，现有本地规则不能代替微信安全验收。
2. 持久化 checkpointer、多进程锁、真正 Redis 限流缓存；PG/pgvector 真实集成验收与原库数据迁移校验。
3. 提示词版本/diff/回滚、真实 bge/LLM 独立评测与检索消融；照片识别为可选项。
4. 全套生产部署、默认及已暴露密钥更换、日志隐私/保留/清理策略。驱动、Alembic、数据库 Compose 已有，迁移/回滚、数据一致性与备份恢复仍待真实验证，不是只改 URL。
