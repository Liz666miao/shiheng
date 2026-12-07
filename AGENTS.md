# AGENTS.md 开工说明

> 给任何接手这个项目的人或 AI 看的第一个文件。先读这里，再读 `项目索引.md`。

## 一句话

「食衡」——基于大语言模型的个性化菜谱推荐与营养分析微信小程序（毕业设计，广州航海学院 软件工程，李梓豪 / 指导教师 刘海英）。

## 怎么把项目跑起来

```powershell
# 一键启动（后端 8000 + 小程序 H5 10086）
.\启动.bat
```

手动启动：

```powershell
# 后端
cd backend
python -m venv .venv; .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item ..\.env.example .env    # 首次，填 DOUBAO_API_KEY
python -m scripts.seed_data       # 首次
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 小程序 H5
cd miniprogram-uniapp
npm install --legacy-peer-deps
npm run dev:h5
```

访问：

| 服务 | 地址 |
|---|---|
| 小程序 H5 | http://localhost:10086（必须 localhost，不要 127.0.0.1） |
| 后端 API 文档 | http://127.0.0.1:8000/docs |
| 管理后台 | 见 `admin/`，令牌 `shiheng-admin` |

## 硬性约定

1. **营养数字只能由程序算**。热量、蛋白、脂肪、碳水、钠、BMR/TDEE 都由 `services/` 里的代码按克数计算，LLM 只负责理解需求和表达，不许自己编数值。
2. **不产生医疗功效幻觉**。不得出现“治疗/治愈/降糖/抗抑郁”等表述；`services/safety.py` 的 `BANNED_WORDS` 会拦截。涉及用药一律停止并建议就医。
3. **回答不能偏离饮食助手定位**。超出饮食范围的问题要说明原因后引导回来，不要硬答。
4. **`.env` 与 `*.db` 不入库**。Key 走本机文件或私下传输。
5. **旧 Taro 工程已删除**，回滚靠分支 `backup/before-vant-removal`（已推送到 Gitee 与 GitHub）或快照 `d:\shiheng-backup\miniprogram-20261204-before-vant`，不要凭记忆重写。
6. 前端（Vue/TS）用 2 空格缩进、单引号、不加分号；注释用中文。
7. 改完代码至少跑一遍对应构建；涉及后端的跑 pytest。

## 常用命令

```powershell
# 后端测试（本机需要额外依赖目录，否则缺 pgvector）
cd backend
$env:PYTHONPATH="d:\shiheng\backend;$env:TEMP\shiheng-preview-deps"
python -m pytest -q

# 前端检查
cd miniprogram-uniapp
npx vue-tsc --noEmit
npm run build:h5
npm run build:mp-weixin
```

## 遇到问题先查

- 出过什么错、怎么修的：`docs/错误台账.md`
- 改一块会影响哪几块：`docs/模块地图.md`
- 当前进度与待办：`项目记忆.md`
