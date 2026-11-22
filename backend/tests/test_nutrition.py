"""营养计算模块单元测试"""
from app.services.nutrition import calc_nutrition, to_grams


class TestToGrams:
    def test_grams(self):
        assert to_grams(100, "g")[0] == 100
        assert to_grams(100, "克")[0] == 100

    def test_kg(self):
        assert to_grams(1, "kg")[0] == 1000

    def test_spoon(self):
        assert to_grams(1, "勺")[0] == 5.0
        assert to_grams(2, "汤匙")[0] == 30.0

    def test_piece(self):
        assert to_grams(1, "个")[0] == 50.0
        assert to_grams(3, "个")[0] == 150.0

    def test_适量_salt(self):
        grams, assumed = to_grams(0, "适量", "盐")
        assert grams == 2.0
        assert assumed is True

    def test_适量_default(self):
        grams, assumed = to_grams(0, "适量", "未知食材")
        assert grams == 5.0
        assert assumed is True

    def test_unknown_unit(self):
        assert to_grams(100, "unknown")[0] == 100


class TestCalcNutrition:
    def test_tomato_egg(self):
        """番茄炒蛋：番茄200g + 鸡蛋3个(150g) + 油15g + 盐2g + 糖3g"""
        ingredients = [
            {"name": "番茄", "amount": 200, "unit": "g"},
            {"name": "鸡蛋", "amount": 3, "unit": "个"},
            {"name": "食用油", "amount": 15, "unit": "g"},
            {"name": "盐", "amount": 2, "unit": "g"},
            {"name": "白糖", "amount": 3, "unit": "g"},
        ]
        nutrition_db = {
            "番茄": {"kcal": 19, "protein": 0.9, "fat": 0.2, "carbs": 4.0, "fiber": 0.5, "sodium": 5.0, "edible_rate": 0.97},
            "鸡蛋": {"kcal": 144, "protein": 13.3, "fat": 8.8, "carbs": 2.8, "fiber": 0, "sodium": 131.5, "edible_rate": 0.88},
            "食用油": {"kcal": 899, "protein": 0, "fat": 99.9, "carbs": 0, "fiber": 0, "sodium": 0, "edible_rate": 1.0},
            "盐": {"kcal": 0, "protein": 0, "fat": 0, "carbs": 0, "fiber": 0, "sodium": 39311, "edible_rate": 1.0},
            "白糖": {"kcal": 400, "protein": 0, "fat": 0, "carbs": 99.9, "fiber": 0, "sodium": 0, "edible_rate": 1.0},
        }
        result = calc_nutrition(ingredients, servings=2, nutrition_db=nutrition_db)

        # 番茄: 200*0.97/100 = 1.94
        # 鸡蛋: 3*50*0.88/100 = 1.32
        # 油: 15*1/100 = 0.15
        # 盐: 2*1/100 = 0.02
        # 糖: 3*1/100 = 0.03
        # 总 kcal = 19*1.94 + 144*1.32 + 899*0.15 + 0 + 400*0.03 = 36.86 + 190.08 + 134.85 + 12 = 373.79
        # 每份 = 373.79 / 2 = 186.9
        assert result["kcal"] == 186.9
        assert result["coverage"] == 1.0
        assert result["protein"] is not None
        assert result["fat"] is not None
        assert len(result["warnings"]) == 0

    def test_missing_ingredient(self):
        """缺少营养数据的食材"""
        ingredients = [
            {"name": "番茄", "amount": 100, "unit": "g"},
            {"name": "未知食材", "amount": 50, "unit": "g"},
        ]
        nutrition_db = {
            "番茄": {"kcal": 19, "protein": 0.9, "fat": 0.2, "carbs": 4.0, "fiber": 0.5, "sodium": 5.0, "edible_rate": 1.0},
        }
        result = calc_nutrition(ingredients, servings=1, nutrition_db=nutrition_db)

        # 只有番茄有数据，覆盖度 = 100 / (100+50) = 0.667
        assert result["coverage"] == 0.667
        assert len(result["warnings"]) == 1
        assert "未知食材" in result["warnings"][0]

    def test_null_not_zero(self):
        """缺失的营养素为 None，不当 0"""
        ingredients = [
            {"name": "食材A", "amount": 100, "unit": "g"},
        ]
        nutrition_db = {
            "食材A": {"kcal": 100, "protein": None, "fat": 5, "carbs": 10, "fiber": None, "sodium": None, "edible_rate": 1.0},
        }
        result = calc_nutrition(ingredients, servings=1, nutrition_db=nutrition_db)

        assert result["kcal"] == 100.0
        assert result["protein"] is None  # 缺失不当 0
        assert result["fat"] == 5.0
        assert result["fiber"] is None

    def test_coverage_full(self):
        """所有食材都有数据，覆盖度为 1"""
        ingredients = [
            {"name": "A", "amount": 100, "unit": "g"},
            {"name": "B", "amount": 50, "unit": "g"},
        ]
        nutrition_db = {
            "A": {"kcal": 100, "protein": 10, "fat": 5, "carbs": 10, "fiber": 2, "sodium": 100, "edible_rate": 1.0},
            "B": {"kcal": 200, "protein": 20, "fat": 10, "carbs": 20, "fiber": 4, "sodium": 200, "edible_rate": 1.0},
        }
        result = calc_nutrition(ingredients, servings=1, nutrition_db=nutrition_db)
        assert result["coverage"] == 1.0

    def test_empty_ingredients(self):
        result = calc_nutrition([], servings=1, nutrition_db={})
        assert result["coverage"] == 0.0
        assert result["kcal"] is None
