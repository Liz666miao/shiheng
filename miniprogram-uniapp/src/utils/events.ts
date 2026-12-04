/**
 * uni-app 的 input / picker 事件在不同端都带 detail，但 Vue 模板默认按 Event 校验。
 * 统一在这里取值，避免每个页面重复断言。
 */
export function eventValue(event: Event): string {
  const detail = (event as unknown as { detail?: { value?: string } }).detail
  return detail?.value ?? ''
}
