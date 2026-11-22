# 组合菜智能生成方案

## Context（为什么做）

用户反馈：菜谱库覆盖有限，像“土豆炒五花肉”这种常见家常组合没有对应菜谱，但食材库里明明有「土豆」「五花肉」。当前对话只会说“没找到”，显得不智能。

目标：让对话在菜谱库未命中时，先识别“什么炒什么 / 什么炖什么”的菜名，再由 LLM 结合食材库生成结构化做法，最后用程序按食材克数确定性计算营养。回复要自然、可核验，不承诺医疗效果。

范围：后端对话链路 + 小程序对话卡片；不改首页推荐、不改营养计算算法本身。

---

## 一、新增组合服务 `backend/app/services/compose.py`

纯规则 + 营养计算，不依赖 LLM（LLM 只在 `generate.compose_dish` 里做表达）。

### 1. 菜名识别

- `METHODS = 炒|炖|烧|煮|蒸|拌|煎|烤|焖|煸|溜`
- `extract_dish_name(message) -> str | None`
  - 去掉“我想吃 / 想吃 / 做个 / 来一份 / 怎么做 / 的做法 / 请问”等前后缀和标点。
  - 命中记录类词（吃了、喝了、记一下、记录）直接返回 `None`，避免抢 `log_meal`。
  - 合法条件：含做法字、长度 2~20；排除泛化词（推荐、什么、几道、炒菜、来点、菜谱、随便）。
  - 若清洗后与某个食材名完全相同（如只说了“土豆”），返回 `None`。
- `split_components(dish) -> list[str]`
  - 按做法字切分；“红烧肉”“凉拌木耳”“番茄炒蛋”等用 `DISH_ALIASES` 映射到主料。
  - 去掉“丝/片/块/丁/条/末/段”等形态后缀后重试（土豆丝 → 土豆）。
  - 使用 `build_food_index(db)` 的名称/别名精确匹配；再退化为“食材名出现在片段中”的最长匹配。

### 2. 规则组合

- 默认克数：肉 150g、蔬菜 200g、蛋 100g、豆腐 200g、其他主料 100g；按食材名归入集合判断。
- 做法默认调料（单位 g）：
  - 炒：食用油 10 + 盐 2
  - 炖：食用油 5 + 盐 2.5
  - 蒸/煮：盐 2
  - 凉拌：食用油 5 + 盐 1.5 + 醋 5
  - 红烧：食用油 10 + 酱油 10 + 白糖 5
  - 煎：食用油 8 + 盐 2
  - 烤：食用油 5 + 盐 2
- `rule_spec(dish, index)` 返回 `{name, method, servings, minutes, ingredients, steps, description}`；步骤用按做法的固定模板，分钟数按做法给默认值（炒 15、炖 45、蒸 20、凉拌 10 等）。

### 3. 组装与安全校验

`build_dish(spec, index, tags, servings=1) -> {"card", "nutrition", "issues"} | None`

1. 逐个名称过 `index`（名称/别名），未知项丢弃并记 issue。
2. 按 `Ingredient.allergen_codes`、`tags.dislikes`、`tags.diet_type` 过滤；素食/纯素用 `hard_filter.VEGETARIAN_FORBIDDEN / VEGAN_FORBIDDEN`。
3. 过滤后非调料主料必须 ≥ 2，否则返回 `None`。
4. 补默认调料（食材库里有才加）。
5. 用 `calc_nutrition(items, servings, nutrition_db)` 计算；`nutrition_db` 由已匹配的 `Ingredient` 字段构造（kcal/protein/fat/carbs/fiber/sodium/edible_rate）。
6. 生成卡片：
   - `type="composed"`、无 `recipe_id`、`ai_generated=True`、`reason_source="composed"`
   - `name / category / minutes / servings / nutrition / ingredients[{name,grams}] / steps / description`
   - `reason` 不含任何数字，例：“按家常做法把土豆和五花肉配在一起，营养按食材用量计算”

---

## 二、LLM 组合 `backend/app/agents/generate.py`

新增 `async def compose_dish(message, dish, names, must_use=None) -> dict | None`：

- 复用现有 `doubao.chat(..., response_format={"type": "json_object"})` 模式（参考 [generate.py](file:///d:/shiheng/backend/app/agents/generate.py#L231-L249)）。
- System 提示：只允许从给定食材名中选主料，可加常用调料；输出 JSON：
  `{name, method, servings, minutes, ingredients:[{name,grams}], steps:[...], description}`
- 返回后用新增的 pydantic 模型校验；失败或异常返回 `None`，由 `rule_spec` 兜底。
- 模型不可用（`doubao.available=False`）时直接返回 `None`。

## 三、Schema `backend/app/schemas/agent.py`

新增：

- `ComposedIngredient`：`name`(1~50)、`grams`(1~1000)
- `ComposedDish`：`name`(1~50)、`method`、`servings`(1~20)、`minutes`(1~600)、`ingredients`(2~12)、`steps`(1~12)、`description`(≤200)

## 四、编排接入 `backend/app/agents/orchestrator.py`

- `_rule_intent`：在低钠/医疗判断之后、`log_meal` 之前插入
  `if compose.extract_dish_name(text): return "compose"`。
- LLM 意图枚举补 `compose`（“用户明确说出一道菜名/做法”）。
- `route_after_intent` 映射 `"compose": "compose_agent"`。
- `build_orchestrator` 注册 `compose_agent = flows.compose_agent`，并加入 `→ verify` 的边集合。
- `finalize` 的 tips 触发 intent 列表加入 `"compose"`。

## 五、子图节点 `backend/app/agents/flows.py::compose_agent`

参考 [flows.py](file:///d:/shiheng/backend/app/agents/flows.py#L43-L104) 的 `low_sodium_agent` 写法：

1. 从最后一条用户消息取 `dish = compose.extract_dish_name(...)`。
2. 先按菜名精确查现有菜谱：命中且 `second_check(recipe, tags)` 为空 → 返回普通 `recipe` 卡（`recipe_service.recipe_to_brief` + `recipe_id`），`tool_calls=["find_recipe_by_name"]`。
3. 未命中：`build_food_index(db)` → `generate.compose_dish(...)`；LLM 失败用 `compose.rule_spec`。
4. `compose.build_dish(...)`：
   - 成功：`cards=[card]`；`tool_results=[{"name":"compose_dish","output":{"nutrition":nutrition}}]`；`tool_calls=["compose_dish"]`。
   - 回复示例（不含数字，避免数值校验失败）：“菜谱库里没有「土豆炒五花肉」，我按家常做法把它组合成一道菜，营养按用量算在卡片里了。”
   - 失败：温和提示换菜名/报食材，`cards=[]`。
5. 返回 `ai_generated=True`；不写库、不改档案。

## 六、前端小程序

- [api.ts](file:///d:/shiheng/miniprogram/src/services/api.ts#L199-L216) `AgentCard` 增加：
  `category?`, `servings?`, `description?`, `ingredients?: Array<{name: string; grams: number}>`, `steps?: string[]`, `reason_source?`, `ai_generated?`。
- [chat/index.tsx](file:///d:/shiheng/miniprogram/src/pages/chat/index.tsx#L326-L403) `renderCard` 在 `nutrition` 分支后新增 `type === 'composed'` 分支：
  - 标题 + “AI 组合”标签 + 分钟/份数
  - kcal 与三大营养素（遵守 `hideKcal`）
  - reason、食材清单（`土豆 200g`）、步骤（编号，最多展示 8 条）
  - **不绑定点击跳详情**（无 `recipe_id`）
- `index.module.scss` 复用现有卡片类，补充 `aiTag`、`ingredientList/ingredientItem`、`stepList/stepItem` 少量样式。
- （可选）`QUICK_PROMPTS` 增加“土豆炒五花肉”，方便体验。

## 七、测试

- 新增 `backend/tests/test_compose.py`：
  - 菜名抽取（“土豆炒五花肉”“红烧肉的做法”“帮我记一下我吃了土豆炒五花肉”）
  - 主料切分与形态后缀
  - 默认调料注入、默认克数
  - 两次计算营养完全一致（确定性）
  - 过敏原/忌口过滤、主料不足时返回 None
- 扩展 `backend/tests/test_agent_regressions.py`：
  - 播种「土豆」「五花肉」「食用油」「盐」
  - 输入“土豆炒五花肉” → `intent == "compose"`、卡片 `type == "composed"`、`verify.pass` 为真

> 实现前需先读 `tests/test_agent_regressions.py` 的现有 fixture（建库/播种/run_agent 调用方式）与 `chat/index.module.scss` 的实际类名，按现有风格接入。

## 验证

1. 后端测试：
   `$env:PYTHONPATH="d:\shiheng\backend;$env:TEMP\shiheng-preview-deps"; python -m pytest backend/tests/test_compose.py backend/tests/test_agent_regressions.py -q`
2. 启动/重启 8000 端口后端（先杀掉监听 PID），用对话接口发“土豆炒五花肉”，确认：
   - `intent=compose`
   - 返回 1 张 `type=composed` 卡片
   - 卡片含食材克数、步骤、营养
   - `verify.pass=true`，回复无医疗表述
3. 小程序 H5 构建或类型检查，确认组合卡片正常渲染且不跳详情。
