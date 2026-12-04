import { onMounted, onUnmounted, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'

const KEY = 'shiheng:hide_kcal'
const EVENT = 'shiheng:preferences-changed'
let memoryValue: boolean | undefined

function readHidden(): boolean {
  if (memoryValue !== undefined) return memoryValue
  try {
    return uni.getStorageSync(KEY) === '1'
  } catch {
    return false
  }
}

/** 所有页面共用同一个本机显示偏好；tab 页重新显示时也同步。 */
export function useHideKcal() {
  const hidden = ref(readHidden())

  onShow(() => {
    hidden.value = readHidden()
  })

  const sync = () => {
    hidden.value = readHidden()
  }

  onMounted(() => uni.$on(EVENT, sync))
  onUnmounted(() => uni.$off(EVENT, sync))

  const update = (value: boolean) => {
    memoryValue = value
    try {
      uni.setStorageSync(KEY, value ? '1' : '0')
    } catch {
      uni.showToast({ title: '本次已生效，偏好未能保存', icon: 'none' })
    }
    hidden.value = value
    uni.$emit(EVENT)
  }

  return [hidden, update] as const
}
