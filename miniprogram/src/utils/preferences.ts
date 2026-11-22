import { useEffect, useState } from 'react'
import Taro, { useDidShow } from '@tarojs/taro'

const KEY = 'shiheng:hide_kcal'
const EVENT = 'shiheng:preferences-changed'
let memoryValue: boolean | undefined

function readHidden(): boolean {
  if (memoryValue !== undefined) return memoryValue
  try { return Taro.getStorageSync(KEY) === '1' } catch { return false }
}

/** 所有页面共用同一个本机显示偏好；tab 页重新显示时也同步。 */
export function useHideKcal(): [boolean, (hidden: boolean) => void] {
  const [hidden, setHidden] = useState(readHidden)
  useDidShow(() => setHidden(readHidden()))
  useEffect(() => {
    const sync = () => setHidden(readHidden())
    Taro.eventCenter.on(EVENT, sync)
    return () => { Taro.eventCenter.off(EVENT, sync) }
  }, [])
  const update = (value: boolean) => {
    memoryValue = value
    try { Taro.setStorageSync(KEY, value ? '1' : '0') } catch {
      Taro.showToast({ title: '本次已生效，偏好未能保存', icon: 'none' })
    }
    setHidden(value)
    Taro.eventCenter.trigger(EVENT)
  }
  return [hidden, update]
}
