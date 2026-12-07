"""构建食材营养种子数据（数据源：中国食物成分表 标准版 第 6 版）。

原始数据 `app/data/food_composition_6th.json` 共 1725 条，字段为每 100g 可食部数值，
来自公开数据包 cn-food-mcp（MIT）。正式提交前应使用《中国食物成分表 标准版 第 6 版》
或国家食物成分数据公众查询平台（https://fq.chinafcd.org）抽检核对。

输出：
- app/data/ingredients_draft.json        候选种子数据（不自动覆盖 ingredients.json）
- app/data/ingredients_mapping_report.csv 映射与数值差异核对表（Excel 可直接打开）
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "app" / "data"

SOURCE_LABEL = "中国食物成分表 标准版 第6版"

# 现有 46 种食材：规范名 -> 成分表条目名
SEED_MAP: dict[str, str] = {
    "大米": "稻米",
    "面条": "面条(干)",
    "馒头": "馒头(蒸,标准粉)",
    "鸡胸肉": "鸡胸脯肉",
    "鸡腿肉": "鸡腿",
    "鸡蛋": "鸡蛋(白皮)",
    "猪瘦肉": "猪肉(瘦)",
    "五花肉": "猪肉(肥,瘦)",
    "牛肉": "牛肉(瘦)",
    "草鱼": "草鱼",
    "虾仁": "海虾",
    "豆腐": "豆腐",
    "牛奶": "牛乳",
    "番茄": "番茄",
    "黄瓜": "黄瓜",
    "土豆": "土豆",
    "茄子": "茄子",
    "西兰花": "西兰花",
    "菠菜": "菠菜",
    "白菜": "白菜",
    "青椒": "柿子椒",
    "辣椒": "辣椒(尖,青)",
    "胡萝卜": "胡萝卜(红)",
    "洋葱": "洋葱",
    "韭菜": "韭菜",
    "蒜": "大蒜",
    "姜": "姜",
    "葱": "大葱(鲜)",
    "食用油": "花生油",
    "盐": "盐",
    "酱油": "酱油",
    "白糖": "白糖",
    "料酒": "黄酒",
    "醋": "醋",
    "鸡精": "鸡精",
    "淀粉": "淀粉(玉米)",
    "木耳": "木耳(水发)",  # 菜谱按泡发后称重，干木耳数值会让热量/铁虚高十倍
    "香菇": "香菇(鲜)",
    "金针菇": "金针菇",
    "豆芽": "绿豆芽",
    "玉米": "玉米(鲜)",
    "紫菜": "紫菜",
    "海带": "海带(鲜)",
    "花生": "花生仁(生)",
    "芝麻": "芝麻(黑)",
    "粉丝": "粉丝",
}

# 扩展的常见食材：规范名 -> 成分表条目名
EXTRA_MAP: dict[str, str] = {
    # 主食 / 谷薯
    "小米": "小米",
    "糯米": "糯米（江米）",
    "黑米": "黑米（稻米(紫)）",
    "面粉": "小麦粉(特二粉)",
    "燕麦片": "燕麦片",
    "玉米面": "玉米面(黄)",
    "红薯": "甘薯(白心)",
    "山药": "山药",
    "芋头": "芋头",
    "荞麦": "荞麦",
    "年糕": "年糕",
    "米粉": "米粉",
    "油条": "油条",
    "面包": "面包",
    "饼干": "饼干",
    # 肉禽蛋
    "鸡翅": "鸡翅",
    "鸡爪": "鸡爪",
    "鸭肉": "鸭肉(胸脯肉)",
    "羊肉": "羊肉(肥,瘦)",
    "猪肝": "猪肝",
    "猪蹄": "猪蹄",
    "排骨": "排骨(猪)",
    "火腿肠": "肠(火腿肠)",
    "牛腩": "牛肉(腑肋)",
    "鸭蛋": "鸭蛋",
    "鹌鹑蛋": "鹌鹑蛋",
    "培根": "腊肉(培根)",
    # 水产
    "鲫鱼": "鲫鱼",
    "鲤鱼": "鲤鱼",
    "鲈鱼": "鲈鱼",
    "带鱼": "带鱼",
    "三文鱼": "鲑鱼",
    "鳕鱼": "鳕鱼(鳕狭)",
    "大黄花鱼": "大黄花鱼",
    "鱿鱼": "鱿鱼",
    "扇贝": "鲜扇贝",
    "蛤蜊": "蛤蜊",
    "河蟹": "蟹(河蟹)",
    "海参": "海参",
    "虾米": "虾米",
    "虾皮": "虾皮",
    # 蔬菜
    "生菜": "生菜(花叶)",
    "油麦菜": "油麦菜",
    "空心菜": "空心菜",
    "油菜": "油菜",
    "芹菜": "芹菜(茎)",
    "香菜": "香菜",
    "茼蒿": "茼蒿",
    "莴笋": "莴苣",
    "芦笋": "芦笋",
    "菜花": "菜花",
    "卷心菜": "卷心菜",
    "冬瓜": "冬瓜",
    "南瓜": "南瓜",
    "苦瓜": "苦瓜",
    "西葫芦": "西葫芦",
    "丝瓜": "丝瓜",
    "豆角": "豆角",
    "四季豆": "四季豆(菜豆)",
    "豌豆": "豌豆",
    "毛豆": "毛豆(青豆)",
    "荷兰豆": "荷兰豆",
    "莲藕": "莲藕",
    "竹笋": "竹笋",
    "白萝卜": "萝卜(白萝卜)",
    "秋葵": "秋葵",
    "蒜薹": "蒜苔（蒜苗）",
    # 水果
    "苹果": "苹果",
    "香蕉": "香蕉",
    "橙": "橙",
    "橘": "桔",
    "葡萄": "葡萄",
    "西瓜": "西瓜",
    "梨": "梨",
    "桃": "桃",
    "草莓": "草莓",
    "猕猴桃": "猕猴桃",
    "芒果": "芒果",
    "菠萝": "菠萝",
    "柠檬": "柠檬",
    "樱桃": "樱桃",
    "荔枝": "荔枝(鲜)",
    "桂圆": "桂圆(鲜)",
    "柿": "柿",
    # 豆类 / 豆制品
    "黄豆": "大豆(黄豆)",
    "绿豆": "绿豆",
    "赤小豆": "红小豆",
    "黑豆": "黑豆",
    "豆浆": "豆浆",
    "豆腐干": "豆腐干",
    "腐竹": "腐竹",
    "豆腐皮": "豆腐皮",
    "蚕豆": "蚕豆",
    # 乳制品
    "酸奶": "酸奶",
    "奶酪": "奶酪",
    "黄油": "黄油",
    "奶油": "奶油",
    # 菌藻 / 坚果
    "平菇": "平菇(鲜)",
    "银耳": "银耳",
    "核桃": "核桃(干)",
    "松子": "松子(生)",
    "葵花子": "葵花子(生)",
    # 调味
    "番茄酱": "番茄酱(罐头)",
    "腐乳": "腐乳(红)",
    "花椒": "花椒",
    "八角": "八角",
    "蜂蜜": "蜂蜜",
    "辣椒油": "辣椒油",
    "榨菜": "榨菜",
}

# 成分表无对应条目，或条目明显异常：保留现有种子值并标记
MANUAL_KEEP: dict[str, str] = {
    "盐": "成分表条目钠 25127mg/100g 与纯盐理论值不符，保留 39311",
    "料酒": "成分表无料酒条目，黄酒数值偏差大，保留原值待按包装标签核对",
    "鸡精": "成分表无鸡精条目，保留原值待按包装标签核对",
}

# 手工保留条目的来源标注，避免把非成分表数值误标为成分表
SOURCE_OVERRIDE: dict[str, str] = {
    "盐": "理论值（NaCl 含钠 39.3%）",
    "料酒": "原种子数据 · 待核对",
    "鸡精": "原种子数据 · 待核对",
}

# 维生素/矿物质字段 → 成分表字段；植物性食物的维生素A记在“视黄醇当量”。
MICRO_FIELDS: dict[str, str] = {
    "vitamin_a": "retinol_equivalent",
    "vitamin_b1": "vitamin_b1",
    "vitamin_b2": "vitamin_b2",
    "vitamin_c": "vitamin_c",
    "vitamin_e": "vitamin_e",
    "calcium": "calcium",
    "iron": "iron",
    "zinc": "zinc",
    "selenium": "selenium",
    "potassium": "potassium",
}

# 成分表可疑值的校正：菠菜铁 29 与第 6 版公布的 2.9mg/100g 差十倍
VALUE_OVERRIDES: dict[tuple[str, str], float] = {
    ("菠菜", "iron"): 2.9,
}

ALLERGEN_MAP: dict[str, list[str]] = {
    "鸡蛋": ["egg"],
    "鸭蛋": ["egg"],
    "鹌鹑蛋": ["egg"],
    "牛奶": ["milk"],
    "酸奶": ["milk"],
    "奶酪": ["milk"],
    "黄油": ["milk"],
    "奶油": ["milk"],
    "面条": ["gluten"],
    "馒头": ["gluten"],
    "面粉": ["gluten"],
    "面包": ["gluten"],
    "饼干": ["gluten"],
    "油条": ["gluten"],
    "年糕": ["gluten"],
    "火腿肠": ["gluten"],
    "酱油": ["soy", "wheat"],
    "豆腐": ["soy"],
    "豆芽": ["soy"],
    "黄豆": ["soy"],
    "豆浆": ["soy"],
    "豆腐干": ["soy"],
    "腐竹": ["soy"],
    "豆腐皮": ["soy"],
    "蚕豆": ["soy"],
    "草鱼": ["fish"],
    "鲫鱼": ["fish"],
    "鲤鱼": ["fish"],
    "鲈鱼": ["fish"],
    "带鱼": ["fish"],
    "三文鱼": ["fish"],
    "鳕鱼": ["fish"],
    "大黄花鱼": ["fish"],
    "紫菜": ["fish"],
    "虾仁": ["crustacean"],
    "虾米": ["crustacean"],
    "虾皮": ["crustacean"],
    "河蟹": ["crustacean"],
    "鱿鱼": ["mollusk"],
    "扇贝": ["mollusk"],
    "蛤蜊": ["mollusk"],
    "花生": ["peanut"],
    "花生油": ["peanut"],
    "食用油": ["peanut"],
    "芝麻": ["treenut"],
    "核桃": ["treenut"],
    "松子": ["treenut"],
}

CATEGORY_MAP: dict[str, str] = {
    "大米": "主食", "面条": "主食", "馒头": "主食", "小米": "主食", "糯米": "主食",
    "黑米": "主食", "面粉": "主食", "燕麦片": "主食", "玉米面": "主食", "红薯": "主食",
    "山药": "主食", "芋头": "主食", "荞麦": "主食", "年糕": "主食", "米粉": "主食",
    "油条": "主食", "面包": "主食", "饼干": "主食", "粉丝": "主食", "玉米": "主食",
    "鸡胸肉": "肉禽", "鸡腿肉": "肉禽", "鸡蛋": "肉禽", "猪瘦肉": "肉禽", "五花肉": "肉禽",
    "牛肉": "肉禽", "鸡翅": "肉禽", "鸡爪": "肉禽", "鸭肉": "肉禽", "羊肉": "肉禽",
    "猪肝": "肉禽", "猪蹄": "肉禽", "排骨": "肉禽", "火腿肠": "肉禽", "牛腩": "肉禽",
    "鸭蛋": "肉禽", "鹌鹑蛋": "肉禽", "培根": "肉禽",
    "草鱼": "水产", "虾仁": "水产", "鲫鱼": "水产", "鲤鱼": "水产", "鲈鱼": "水产",
    "带鱼": "水产", "三文鱼": "水产", "鳕鱼": "水产", "大黄花鱼": "水产", "鱿鱼": "水产",
    "扇贝": "水产", "蛤蜊": "水产", "河蟹": "水产", "海参": "水产", "虾米": "水产",
    "虾皮": "水产", "紫菜": "水产", "海带": "水产",
    "豆腐": "豆制品", "豆芽": "豆制品", "黄豆": "豆制品", "绿豆": "豆制品",
    "赤小豆": "豆制品", "黑豆": "豆制品", "豆浆": "豆制品", "豆腐干": "豆制品",
    "腐竹": "豆制品", "豆腐皮": "豆制品", "蚕豆": "豆制品",
    "牛奶": "乳制品", "酸奶": "乳制品", "奶酪": "乳制品", "黄油": "乳制品", "奶油": "乳制品",
    "番茄": "蔬菜", "黄瓜": "蔬菜", "土豆": "蔬菜", "茄子": "蔬菜", "西兰花": "蔬菜",
    "菠菜": "蔬菜", "白菜": "蔬菜", "青椒": "蔬菜", "辣椒": "蔬菜", "胡萝卜": "蔬菜",
    "洋葱": "蔬菜", "韭菜": "蔬菜", "蒜": "蔬菜", "姜": "蔬菜", "葱": "蔬菜",
    "生菜": "蔬菜", "油麦菜": "蔬菜", "空心菜": "蔬菜", "油菜": "蔬菜", "芹菜": "蔬菜",
    "香菜": "蔬菜", "茼蒿": "蔬菜", "莴笋": "蔬菜", "芦笋": "蔬菜", "菜花": "蔬菜",
    "卷心菜": "蔬菜", "冬瓜": "蔬菜", "南瓜": "蔬菜", "苦瓜": "蔬菜", "西葫芦": "蔬菜",
    "丝瓜": "蔬菜", "豆角": "蔬菜", "四季豆": "蔬菜", "豌豆": "蔬菜", "毛豆": "蔬菜",
    "荷兰豆": "蔬菜", "莲藕": "蔬菜", "竹笋": "蔬菜", "白萝卜": "蔬菜", "秋葵": "蔬菜",
    "蒜薹": "蔬菜",
    "苹果": "水果", "香蕉": "水果", "橙": "水果", "橘": "水果", "葡萄": "水果",
    "西瓜": "水果", "梨": "水果", "桃": "水果", "草莓": "水果", "猕猴桃": "水果",
    "芒果": "水果", "菠萝": "水果", "柠檬": "水果", "樱桃": "水果", "荔枝": "水果",
    "桂圆": "水果", "柿": "水果",
    "木耳": "菌藻", "香菇": "菌藻", "金针菇": "菌藻", "平菇": "菌藻", "银耳": "菌藻",
    "紫菜": "菌藻", "海带": "菌藻",
    "花生": "坚果", "芝麻": "坚果", "核桃": "坚果", "松子": "坚果", "葵花子": "坚果",
    "食用油": "调味", "盐": "调味", "酱油": "调味", "白糖": "调味", "料酒": "调味",
    "醋": "调味", "鸡精": "调味", "淀粉": "调味", "番茄酱": "调味", "腐乳": "调味",
    "花椒": "调味", "八角": "调味", "蜂蜜": "调味", "辣椒油": "调味", "榨菜": "调味",
}


def load_json(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as fp:
        return json.load(fp)


def num(value) -> float | None:
    if value in (None, "", "-", "—", "Tr", "tr"):
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def main() -> None:
    food_path = DATA_DIR / "food_composition_6th.json"
    seed_path = DATA_DIR / "ingredients.json"
    foods = load_json(food_path)
    old_items = load_json(seed_path)
    old_by_name = {i["name"]: i for i in old_items}

    index: dict[str, dict] = {}
    duplicates: set[str] = set()
    for food in foods:
        name = food.get("name", "")
        if name in index:
            duplicates.add(name)
            continue
        index[name] = food

    mapping = {**SEED_MAP, **EXTRA_MAP}
    records: list[dict] = []
    report: list[dict] = []
    unresolved: list[str] = []

    for canonical, dataset_name in mapping.items():
        old = old_by_name.get(canonical, {})
        food = index.get(dataset_name)
        manual_note = MANUAL_KEEP.get(canonical)

        if manual_note and old:
            values = {k: old.get(k) for k in ("kcal", "protein", "fat", "carbs", "fiber", "sodium")}
            micro = {key: old.get(key) for key in MICRO_FIELDS}
            match_type = "manual"
        elif food:
            values = {
                "kcal": num(food.get("energy")),
                "protein": num(food.get("protein")),
                "fat": num(food.get("fat")),
                "carbs": num(food.get("carbohydrate")),
                "fiber": num(food.get("fiber")),
                "sodium": num(food.get("sodium")),
            }
            micro = {key: num(food.get(src)) for key, src in MICRO_FIELDS.items()}
            match_type = "alias" if dataset_name != canonical else "exact"
        else:
            unresolved.append(canonical)
            if not old:
                continue
            values = {k: old.get(k) for k in ("kcal", "protein", "fat", "carbs", "fiber", "sodium")}
            micro = {key: old.get(key) for key in MICRO_FIELDS}
            match_type = "unresolved"

        for (name, key), corrected in VALUE_OVERRIDES.items():
            if name == canonical:
                micro[key] = corrected

        aliases = list(old.get("aliases", []))
        if dataset_name != canonical and dataset_name not in aliases:
            aliases.append(dataset_name)

        allergens = old.get("allergen_codes")
        if allergens is None:
            allergens = ALLERGEN_MAP.get(canonical, [])
        if canonical == "淀粉" and "gluten" in allergens:
            pass  # 保留原值，报告里提示复核（玉米淀粉通常不含麸质）

        records.append(
            {
                "name": canonical,
                "aliases": aliases,
                "kcal": values["kcal"],
                "protein": values["protein"],
                "fat": values["fat"],
                "carbs": values["carbs"],
                "fiber": values["fiber"],
                "sodium": values["sodium"],
                **micro,
                "edible_rate": old.get("edible_rate", 1.0),
                "allergen_codes": allergens,
                "source": SOURCE_OVERRIDE.get(canonical, SOURCE_LABEL),
            }
        )

        flags: list[str] = []
        if manual_note:
            flags.append(manual_note)
        if match_type == "unresolved":
            flags.append("成分表无对应条目，保留原值")
        if dataset_name in duplicates:
            flags.append("成分表存在同名重复条目，取第一条")
        if food and not manual_note:
            plant_like = CATEGORY_MAP.get(canonical) in {"蔬菜", "水果", "主食", "豆制品", "菌藻", "坚果"}
            if plant_like and values["fiber"] == 0:
                flags.append("膳食纤维=0，可能为未测定")
            if plant_like and values["sodium"] == 0:
                flags.append("钠=0，可能为未测定")
            old_kcal = old.get("kcal")
            new_kcal = values["kcal"]
            if old_kcal and new_kcal and abs(new_kcal - old_kcal) / old_kcal >= 0.1:
                flags.append(f"能量差异 {round((new_kcal - old_kcal) / old_kcal * 100)}%")
        if canonical == "淀粉" and "gluten" in allergens:
            flags.append("玉米淀粉通常不含麸质，建议复核 allergen_codes")
        if not old:
            flags.append("新增食材，可食部待核对")

        report.append(
            {
                "规范名": canonical,
                "类别": CATEGORY_MAP.get(canonical, "未分类"),
                "成分表条目": dataset_name,
                "匹配方式": match_type,
                "能量kcal": values["kcal"],
                "蛋白质g": values["protein"],
                "脂肪g": values["fat"],
                "碳水g": values["carbs"],
                "纤维g": values["fiber"],
                "钠mg": values["sodium"],
                "原能量kcal": old.get("kcal"),
                "原蛋白质g": old.get("protein"),
                "原脂肪g": old.get("fat"),
                "原碳水g": old.get("carbs"),
                "原纤维g": old.get("fiber"),
                "原钠mg": old.get("sodium"),
                "可食部": old.get("edible_rate", 1.0),
                "过敏原": ",".join(allergens),
                "备注": "；".join(flags),
                "数据来源": SOURCE_LABEL,
            }
        )

    draft_path = DATA_DIR / "ingredients_draft.json"
    with draft_path.open("w", encoding="utf-8") as fp:
        json.dump(records, fp, ensure_ascii=False, indent=2)
        fp.write("\n")

    report_path = DATA_DIR / "ingredients_mapping_report.csv"
    with report_path.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(report[0].keys()))
        writer.writeheader()
        writer.writerows(report)

    print(f"成分表条目: {len(foods)}（重名 {len(duplicates)} 组）")
    print(f"纳入食材: {len(records)}（原有 {len(SEED_MAP)} + 新增 {len(records) - len(SEED_MAP)}）")
    print(f"未匹配: {len(unresolved)} {unresolved}")
    print(f"草稿: {draft_path}")
    print(f"报告: {report_path}")


if __name__ == "__main__":
    main()
