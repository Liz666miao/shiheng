import React, { useRef, useState } from 'react'
import { View, Text } from '@tarojs/components'
import Taro from '@tarojs/taro'
import styles from './index.module.scss'
import { clearLocalIdentity, deleteAccount, errorMessage, exportData } from '@/services/api'
import { assertPrivacyCapability } from '@/services/auth'
import { goBack, requireAuth } from '@/utils/nav'

const NOTICES = [
  {
    title: '保存了什么',
    body: '服务端保存你填写的档案、过敏原与忌口、饮食记录、收藏反馈及会话记录。本机还会保存登录令牌、显示偏好，以及最近的聊天消息和未确认草稿。',
  },
  {
    title: '数据存在哪里',
    body: '数据保存在当前连接的服务端，位置取决于部署配置。启用 AI 时，你主动发送的聊天、食谱文本及完成请求所需的上下文可能交由所配置的模型服务商处理。请勿发送身份证、联系方式等无关敏感信息。',
  },
  {
    title: 'AI 与营养数值',
    body: '推荐理由和营养解读可能由大模型生成；模型不可用或校验失败时使用规则模板，并标明来源。热量、蛋白质等数值由程序按食材库计算，未知数据不当作零。内容仅供参考，不构成医疗建议。',
  },
  {
    title: '关于过敏与安全',
    body: '档案中的过敏原与忌口用于服务端筛选，但食材库可能不完整。食用前请自行核对原料、包装与交叉接触风险。主动在聊天中填写的健康信息也属于发送给模型的文本。',
  },
]

const SettingsPage: React.FC = () => {
  const [exported, setExported] = useState('')
  const [loading, setLoading] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const busy = useRef(false)

  const onExport = async () => {
    if (!requireAuth('/pages/settings/index') || busy.current) return
    busy.current = true
    setLoading(true)
    try {
      const data = await exportData()
      setExported(JSON.stringify(data, null, 2))
    } catch (error: unknown) {
      Taro.showToast({ title: errorMessage(error, '导出失败'), icon: 'none' })
    } finally {
      busy.current = false
      setLoading(false)
    }
  }

  const onCopy = async () => {
    if (!exported) return
    try {
      await assertPrivacyCapability()
      await Taro.setClipboardData({ data: exported })
      Taro.showToast({ title: '已复制', icon: 'success' })
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : '复制失败'
      Taro.showToast({ title: message, icon: 'none' })
    }
  }

  const onDelete = async () => {
    if (!requireAuth('/pages/settings/index') || busy.current) return
    busy.current = true
    try {
      const res = await Taro.showModal({
        title: '注销并删除数据',
        content: '会删除档案、饮食记录、收藏反馈和会话记录，且无法恢复。确定继续吗？',
        confirmText: '删除', confirmColor: '#b64b35',
      })
      if (!res.confirm) return
      setDeleting(true)
      await deleteAccount()
      setExported('')
      Taro.showToast({ title: '已删除并清除本机身份', icon: 'none' })
    } catch (error: unknown) {
      Taro.showToast({ title: errorMessage(error, '删除失败'), icon: 'none' })
    } finally { busy.current = false; setDeleting(false) }
  }

  const onClearLocal = async () => {
    if (busy.current) return
    busy.current = true
    try {
      const res = await Taro.showModal({ title: '清除本机聊天与身份？', content: '清除缓存消息、草稿和登录令牌，不删除服务端数据。未配置微信的演示环境再次登录仍可能使用同一开发账号。', confirmText: '清除' })
      if (!res.confirm) return
      clearLocalIdentity()
      setExported('')
      Taro.showToast({ title: '已清除本机缓存与身份', icon: 'none' })
    } catch { Taro.showToast({ title: '本机存储清理失败，请重试', icon: 'none' }) }
    finally { busy.current = false }
  }

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View className='app-back' onClick={goBack}>‹ 返回</View>
        <Text className={styles.title}>隐私与数据</Text>
        <Text className={styles.subtitle}>了解你的数据如何被使用</Text>
      </View>

      {NOTICES.map((item) => (
        <View key={item.title} className={styles.card}>
          <Text className={styles.cardTitle}>{item.title}</Text>
          <Text className={styles.cardText}>{item.body}</Text>
        </View>
      ))}

      <View className={styles.card}>
        <Text className={styles.cardTitle}>导出我的数据</Text>
        <Text className={styles.cardText}>
          导出为 JSON，包含档案、饮食记录和收藏反馈。
        </Text>
        <View className={styles.actionBtn} onClick={onExport}>
          {loading ? '导出中…' : '导出数据'}
        </View>

        {exported !== '' && (
          <View className={styles.exportBox}>
            <View className={styles.exportHead}>
              <Text className={styles.exportLabel}>导出结果</Text>
              <Text className={styles.copyLink} onClick={onCopy}>
                复制
              </Text>
            </View>
            <View className={styles.exportContent}>{exported}</View>
          </View>
        )}
      </View>

      <View className={styles.card}>
        <Text className={styles.cardTitle}>清除本机聊天与身份</Text>
        <Text className={styles.cardText}>退出本机身份并移除缓存消息、确认草稿；服务端记录不受影响。</Text>
        <View className={styles.actionBtn} onClick={onClearLocal}>清除本机缓存</View>
      </View>

      <View className={styles.card}>
        <Text className={styles.dangerTitle}>删除我的数据</Text>
        <Text className={styles.cardText}>
          删除后档案、记录、收藏都会清空，无法恢复。
        </Text>
        <View className={styles.dangerBtn} onClick={onDelete}>
          {deleting ? '正在删除…' : '注销并删除'}
        </View>
      </View>

      <Text className={styles.footer}>食衡 · 毕业设计演示项目</Text>
    </View>
  )
}

export default SettingsPage
