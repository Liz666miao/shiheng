// 菜谱的轻量视觉标识：用食物 emoji + 底色代替缺失的图片
const EMOJI_RULES: Array<[RegExp, string]> = [
  [/番茄|西红柿/, '🍅'],
  [/咖喱/, '🍛'],
  [/宫保|鸡丁|鸡翅|鸡腿/, '🍗'],
  [/虾/, '🍤'],
  [/鱼/, '🐟'],
  [/排骨|牛腩|牛肉|肉丝|肉片|红烧肉|木须/, '🥩'],
  [/蛋/, '🥚'],
  [/土豆/, '🥔'],
  [/茄子/, '🍆'],
  [/黄瓜/, '🥒'],
  [/西兰花|花菜/, '🥦'],
  [/玉米/, '🌽'],
  [/蘑菇|香菇|金针菇|木耳/, '🍄'],
  [/豆腐/, '🍲'],
  [/粥/, '🥣'],
  [/面/, '🍜'],
  [/饭/, '🍚'],
  [/汤|羹/, '🍲'],
  [/菠菜|青菜|生菜|油麦菜|空心菜|油菜|白菜|包菜|芹菜|韭菜|莴笋|苦瓜|芦笋|豆角|藕/, '🥬'],
]

const CATEGORY_TINT: Record<string, string> = {
  家常菜: '#fdf1e5',
  主食: '#fbf4dc',
  凉菜: '#eaf6ee',
  汤羹: '#e9f1fa',
}

const DEFAULT_TINT = '#f2f0e8'

export function dishEmoji(name: string, category?: string): string {
  for (const [rule, emoji] of EMOJI_RULES) {
    if (rule.test(name)) return emoji
  }
  if (category === '主食') return '🍚'
  if (category === '凉菜') return '🥗'
  if (category === '汤羹') return '🍲'
  return '🍽️'
}

export function dishTint(category?: string): string {
  return CATEGORY_TINT[category || ''] || DEFAULT_TINT
}

export function greeting(): string {
  const hour = new Date().getHours()
  if (hour < 6) return '夜深了'
  if (hour < 11) return '早上好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
}
