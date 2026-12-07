import React, { useState } from 'react'
import { View, Text, Input } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import {
  ActivityLevel,
  EnergyTargets,
  Goal,
  ProfileData,
  decideTarget,
  getProfile,
  updateProfile,
} from '@/services/api'
import { goBack } from '@/utils/nav'

const ACTIVITIES: { label: string; value: ActivityLevel }[] = [
  { label: '久坐', value: 'sedentary' },
  { label: '轻度', value: 'light' },
  { label: '中度', value: 'moderate' },
  { label: '高度', value: 'active' },
  { label: '极高', value: 'very_active' },
]

const GOALS: { label: string; value: Goal }[] = [
  { label: '减脂', value: 'lose' },
  { label: '维持', value: 'maintain' },
  { label: '增肌', value: 'gain' },
  { label: '控糖', value: 'control_sugar' },
]

const DIETS = [
  { label: '普通', value: 'normal' },
  { label: '素食', value: 'vegetarian' },
  { label: '纯素', value: 'vegan' },
]

const SPICE_LABELS = ['不辣', '微辣', '中辣', '重辣']

const MINUTES = [15, 30, 45, 60, 90]

const CUISINES = [
  { label: '不限', value: '' },
  { label: '家常', value: '家常' },
  { label: '川菜', value: '川菜' },
  { label: '粤菜', value: '粤菜' },
]

const COOKWARE_OPTIONS = ['炒锅', '蒸锅', '炖锅', '电饭煲', '烤箱']

const SPECIALS = [
  { label: '孕期', value: 'pregnancy' },
  { label: '哺乳期', value: 'lactation' },
  { label: '已确诊慢性病', value: 'chronic' },
  { label: '饮食失调史', value: 'eating_disorder' },
]

const DEFAULT_FORM: Partial<ProfileData> = {
  gender: 'female',
  age: 25,
  height_cm: 165,
  weight_kg: 55,
  activity: 'light',
  goal: 'maintain',
  allergy_codes: [],
  dislikes: [],
  diet_type: 'normal',
  spice_level: 1,
  max_minutes: 45,
  cookware: [],
  special_flags: [],
}

function num(value: number | null | undefined): string {
  return value == null ? '—' : String(Math.round(value))
}

const ProfilePage: React.FC = () => {
  const [form, setForm] = useState<Partial<ProfileData>>(DEFAULT_FORM)
  const [result, setResult] = useState<EnergyTargets | null>(null)
  const [allergyOptions, setAllergyOptions] = useState<Array<{ code: string; label: string }>>([])
  const [dislikesText, setDislikesText] = useState('')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useDidShow(() => {
    setLoading(true)
    getProfile()
      .then((p) => {
        setForm(p)
        setResult(p.targets || null)
        setAllergyOptions(p.allergy_options || [])
        setDislikesText((p.dislikes || []).join('、'))
        setError('')
      })
      .catch((e: any) => setError(e?.message || '读取档案失败'))
      .finally(() => setLoading(false))
  })

  const patch = (updates: Partial<ProfileData>) => setForm((prev) => ({ ...prev, ...updates }))

  const toggle = (key: 'allergy_codes' | 'special_flags', value: string) => {
    const list = (form[key] as string[]) || []
    patch({
      [key]: list.includes(value) ? list.filter((v) => v !== value) : [...list, value],
    } as Partial<ProfileData>)
  }

  const onSave = async () => {
    const age = Number(form.age)
    const height = Number(form.height_cm)
    const weight = Number(form.weight_kg)
    if (!age || age < 10 || age > 100) {
      Taro.showToast({ title: '年龄需在 10-100 之间', icon: 'none' })
      return
    }
    if (!height || height < 100 || height > 230) {
      Taro.showToast({ title: '身高需在 100-230 cm', icon: 'none' })
      return
    }
    if (!weight || weight < 25 || weight > 200) {
      Taro.showToast({ title: '体重需在 25-200 kg', icon: 'none' })
      return
    }

    const dislikes = dislikesText
      .split(/[,，、\s]+/)
      .map((s) => s.trim())
      .filter(Boolean)

    setSaving(true)
    setError('')
    try {
      const res = await updateProfile({
        ...DEFAULT_FORM,
        ...form,
        age,
        height_cm: height,
        weight_kg: weight,
        dislikes,
      })
      setForm(res)
      setResult(res.targets || null)
      setDislikesText((res.dislikes || []).join('、'))
      Taro.showToast({ title: '已保存', icon: 'success' })
    } catch (e: any) {
      setError(e?.message || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  const onTargetDecision = async (action: 'adjust' | 'browse') => {
    setSaving(true)
    try {
      const res = await decideTarget(action)
      setForm(res)
      setResult(res.targets || null)
      Taro.showToast({
        title: action === 'browse' ? '已切换为通用浏览' : '已按安全下限调整',
        icon: 'none',
      })
    } catch (e: any) {
      setError(e?.message || '操作失败')
    } finally {
      setSaving(false)
    }
  }

  if (loading && !result) {
    return (
      <View className={styles.page}>
        <View className={styles.header}>
          <View className='app-back' onClick={goBack}>‹ 返回</View>
          <Text className={styles.subtitle}>正在读取档案…</Text>
        </View>
      </View>
    )
  }

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View className='app-back' onClick={goBack}>‹ 返回</View>
        <Text className={styles.title}>我的目标与档案</Text>
        <Text className={styles.subtitle}>
          身体数据只用于服务端计算，不会写进模型提示词
        </Text>
      </View>

      <View className={styles.card}>
        <Text className={styles.sectionTitle}>身体数据</Text>

        <View className={styles.field}>
          <Text className={styles.label}>性别</Text>
          <View className={styles.segment}>
            <View
              className={classnames(styles.segmentItem, form.gender === 'male' && styles.segmentActive)}
              onClick={() => patch({ gender: 'male' })}
            >
              男
            </View>
            <View
              className={classnames(styles.segmentItem, form.gender === 'female' && styles.segmentActive)}
              onClick={() => patch({ gender: 'female' })}
            >
              女
            </View>
          </View>
        </View>

        <View className={styles.inputRow}>
          <Text className={styles.label}>年龄</Text>
          <View className={styles.inputWrap}>
            <Input
              className={styles.input}
              type="number"
              value={String(form.age ?? '')}
              onInput={(e) => patch({ age: Number(e.detail.value) })}
            />
            <Text className={styles.unit}>岁</Text>
          </View>
        </View>

        <View className={styles.inputRow}>
          <Text className={styles.label}>身高</Text>
          <View className={styles.inputWrap}>
            <Input
              className={styles.input}
              type="number"
              value={String(form.height_cm ?? '')}
              onInput={(e) => patch({ height_cm: Number(e.detail.value) })}
            />
            <Text className={styles.unit}>cm</Text>
          </View>
        </View>

        <View className={styles.inputRow}>
          <Text className={styles.label}>体重</Text>
          <View className={styles.inputWrap}>
            <Input
              className={styles.input}
              type="number"
              value={String(form.weight_kg ?? '')}
              onInput={(e) => patch({ weight_kg: Number(e.detail.value) })}
            />
            <Text className={styles.unit}>kg</Text>
          </View>
        </View>

        <View className={styles.field}>
          <Text className={styles.label}>活动量</Text>
          <View className={styles.chipRow}>
            {ACTIVITIES.map((a) => (
              <Text
                key={a.value}
                className={classnames(styles.chip, form.activity === a.value && styles.chipActive)}
                onClick={() => patch({ activity: a.value })}
              >
                {a.label}
              </Text>
            ))}
          </View>
        </View>

        <View className={styles.field}>
          <Text className={styles.label}>目标</Text>
          <View className={styles.segment}>
            {GOALS.map((g) => (
              <Text
                key={g.value}
                className={classnames(styles.segmentItem, form.goal === g.value && styles.segmentActive)}
                onClick={() => patch({ goal: g.value })}
              >
                {g.label}
              </Text>
            ))}
          </View>
          {form.goal === 'control_sugar' && (
            <Text className={styles.hint}>
              控糖只作为低糖偏好标签，不构成血糖管理建议。
            </Text>
          )}
        </View>
      </View>

      <View className={styles.card}>
        <Text className={styles.sectionTitle}>饮食偏好</Text>

        <View className={styles.field}>
          <Text className={styles.label}>饮食类型</Text>
          <View className={styles.segment}>
            {DIETS.map((d) => (
              <Text
                key={d.value}
                className={classnames(
                  styles.segmentItem,
                  form.diet_type === d.value && styles.segmentActive
                )}
                onClick={() => patch({ diet_type: d.value as ProfileData['diet_type'] })}
              >
                {d.label}
              </Text>
            ))}
          </View>
        </View>

        <View className={styles.field}>
          <Text className={styles.label}>辣度偏好</Text>
          <View className={styles.chipRow}>
            {SPICE_LABELS.map((label, level) => (
              <Text
                key={label}
                className={classnames(styles.chip, form.spice_level === level && styles.chipActive)}
                onClick={() => patch({ spice_level: level })}
              >
                {label}
              </Text>
            ))}
          </View>
        </View>

        <View className={styles.field}>
          <Text className={styles.label}>可接受的最长耗时</Text>
          <View className={styles.chipRow}>
            {MINUTES.map((m) => (
              <Text
                key={m}
                className={classnames(styles.chip, form.max_minutes === m && styles.chipActive)}
                onClick={() => patch({ max_minutes: m })}
              >
                {m} 分钟
              </Text>
            ))}
          </View>
        </View>

        <View className={styles.field}>
          <Text className={styles.label}>菜系偏好</Text>
          <View className={styles.chipRow}>
            {CUISINES.map((c) => (
              <Text
                key={c.value || 'any'}
                className={classnames(styles.chip, (form.cuisine || '') === c.value && styles.chipActive)}
                onClick={() => patch({ cuisine: c.value })}
              >
                {c.label}
              </Text>
            ))}
          </View>
        </View>

        <View className={styles.field}>
          <Text className={styles.label}>常用厨具</Text>
          <Text className={styles.hint}>不选表示不限；只推荐用这些厨具能完成的菜。</Text>
          <View className={styles.chipRow}>
            {COOKWARE_OPTIONS.map((name) => {
              const list = form.cookware || []
              const active = list.includes(name)
              return (
                <Text
                  key={name}
                  className={classnames(styles.chip, active && styles.chipActive)}
                  onClick={() =>
                    patch({
                      cookware: active ? list.filter((v) => v !== name) : [...list, name],
                    })
                  }
                >
                  {name}
                </Text>
              )
            })}
          </View>
        </View>

        <View className={styles.field}>
          <Text className={styles.label}>忌口（用顿号或逗号分隔）</Text>
          <Input
            className={styles.inputFull}
            value={dislikesText}
            placeholder="如：香菜、内脏"
            placeholderClass={styles.placeholder}
            onInput={(e) => setDislikesText(e.detail.value)}
          />
        </View>
      </View>

      <View className={styles.card}>
        <Text className={styles.sectionTitle}>过敏原</Text>
        <Text className={styles.hint}>
          选中的过敏原会在数据库查询阶段过滤，模型无法关闭。
        </Text>
        <View className={styles.chipRow}>
          {allergyOptions.map((opt) => (
            <Text
              key={opt.code}
              className={classnames(
                styles.chip,
                (form.allergy_codes || []).includes(opt.code) && styles.chipDanger
              )}
              onClick={() => toggle('allergy_codes', opt.code)}
            >
              {opt.label}
            </Text>
          ))}
        </View>

        <Text className={styles.sectionTitle} style={{ marginTop: '32rpx' }}>
          特殊人群
        </Text>
        <Text className={styles.hint}>
          选中后不生成个性化热量目标，只做摄入汇总。
        </Text>
        <View className={styles.chipRow}>
          {SPECIALS.map((item) => (
            <Text
              key={item.value}
              className={classnames(
                styles.chip,
                (form.special_flags || []).includes(item.value) && styles.chipDanger
              )}
              onClick={() => toggle('special_flags', item.value)}
            >
              {item.label}
            </Text>
          ))}
        </View>
      </View>

      <View className={styles.card}>
        <View className={styles.submitBtn} onClick={onSave}>
          {saving ? '保存中…' : '保存档案'}
        </View>
        {error && <Text className={styles.errorText}>{error}</Text>}
      </View>

      {result && (
        <View className={styles.card}>
          <View className={styles.resultHead}>
            <Text className={styles.cardTitle}>每日目标</Text>
            <Text className={styles.bmi}>BMI {form.bmi ?? result.bmi ?? '—'}</Text>
          </View>

          {result.options && result.options.length > 0 && (
            <View className={styles.warnBox} style={{ marginBottom: '20rpx' }}>
              <Text className={styles.warnTitle}>目标触及安全下限</Text>
              <Text className={styles.warnText}>{result.floor_reason}</Text>
              <View className={styles.chipRow} style={{ marginTop: '16rpx' }}>
                {result.options.map((opt) => (
                  <Text
                    key={opt.key}
                    className={styles.chip}
                    onClick={() => onTargetDecision(opt.key)}
                  >
                    {opt.label}
                  </Text>
                ))}
              </View>
              <Text className={styles.warnText}>系统不提供低于安全下限的目标。</Text>
            </View>
          )}

          {result.restricted ? (
            <View className={styles.warnBox}>
              <Text className={styles.warnTitle}>
                {result.browse_only ? '通用浏览模式' : '暂不提供个性化热量目标'}
              </Text>
              <Text className={styles.warnText}>{result.reason}</Text>
              {result.browse_only && (
                <View className={styles.chipRow} style={{ marginTop: '16rpx' }}>
                  <Text className={styles.chip} onClick={() => onTargetDecision('adjust')}>
                    恢复个性化目标
                  </Text>
                </View>
              )}
            </View>
          ) : (
            <View>
              <View className={styles.kcalRow}>
                <Text className={styles.kcalValue}>{num(result.kcal)}</Text>
                <Text className={styles.kcalUnit}>kcal / 天</Text>
              </View>
              <View className={styles.metaRow}>
                <Text className={styles.metaItem}>基础代谢 {num(result.bmr)}</Text>
                <Text className={styles.metaItem}>日常消耗 {num(result.tdee)}</Text>
              </View>
              <View className={styles.macroGrid}>
                <View className={styles.macroItem}>
                  <Text className={styles.macroValue}>{num(result.protein_g)}g</Text>
                  <Text className={styles.macroLabel}>蛋白质</Text>
                </View>
                <View className={styles.macroItem}>
                  <Text className={styles.macroValue}>{num(result.fat_g)}g</Text>
                  <Text className={styles.macroLabel}>脂肪</Text>
                </View>
                <View className={styles.macroItem}>
                  <Text className={styles.macroValue}>{num(result.carbs_g)}g</Text>
                  <Text className={styles.macroLabel}>碳水</Text>
                </View>
                <View className={styles.macroItem}>
                  <Text className={styles.macroValue}>{num(result.fiber_g)}g</Text>
                  <Text className={styles.macroLabel}>膳食纤维</Text>
                </View>
              </View>
            </View>
          )}

          <Text className={styles.tip}>
            采用 Mifflin-St Jeor 公式估算，结果仅供日常参考，不构成医疗建议。
          </Text>
        </View>
      )}

      <View className={styles.resetLink} onClick={() => Taro.navigateTo({ url: '/pages/settings/index' })}>
        隐私与数据
      </View>
    </View>
  )
}

const AuthorizedProfilePage: React.FC = () => <AuthGate><ProfilePage /></AuthGate>

export default AuthorizedProfilePage
