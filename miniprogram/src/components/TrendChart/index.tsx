import React, { useEffect, useRef } from 'react'
import { View, Canvas } from '@tarojs/components'
import Taro from '@tarojs/taro'
import uCharts from '@qiun/ucharts'
import styles from './index.module.scss'
import { DiaryStats } from '@/services/api'

export type TrendMetric = 'kcal' | 'protein' | 'fat' | 'carbs'

const META: Record<TrendMetric, { label: string; color: string }> = {
  kcal: { label: '热量', color: '#5b8c6e' },
  protein: { label: '蛋白质', color: '#d98d4f' },
  fat: { label: '脂肪', color: '#c9756b' },
  carbs: { label: '碳水', color: '#6f8fc4' },
}

interface Props {
  series: DiaryStats['series']
  metric: TrendMetric
}

function readCanvas(item: any, width: number, height: number) {
  // 微信 2d canvas 走 node；H5 走 DOM。
  const dpr = Taro.getSystemInfoSync().pixelRatio || 1
  if (item?.node) {
    const canvas = item.node
    canvas.width = width * dpr
    canvas.height = height * dpr
    const ctx = canvas.getContext('2d')
    ctx.scale(dpr, dpr)
    return { ctx, canvas2d: true, pixelRatio: dpr }
  }
  if (typeof document === 'undefined') return null
  const host = document.getElementById('trend-chart')
  const element = (
    host?.tagName === 'CANVAS' ? host : host?.querySelector('canvas')
  ) as HTMLCanvasElement | null
  if (!element) return null
  element.width = width * dpr
  element.height = height * dpr
  element.style.width = `${width}px`
  element.style.height = `${height}px`
  const ctx = element.getContext('2d')
  if (!ctx) return null
  ctx.scale(dpr, dpr)
  return { ctx, canvas2d: true, pixelRatio: dpr }
}

const TrendChart: React.FC<Props> = ({ series, metric }) => {
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    if (!series.length) return
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(() => {
      Taro.createSelectorQuery()
        .select('#trend-chart')
        .fields({ node: true, size: true })
        .exec((res) => {
          const item: any = res?.[0]
          const width = Math.max(item?.width || 320, 280)
          const height = Math.max(item?.height || 180, 160)
          const layer = readCanvas(item, width, height)
          if (!layer) return
          const meta = META[metric]
          new uCharts({
            type: 'column',
            context: layer.ctx,
            canvas2d: layer.canvas2d,
            pixelRatio: layer.pixelRatio,
            width,
            height,
            background: 'transparent',
            animation: true,
            categories: series.map((row) => row.date.slice(5)),
            series: [
              {
                name: meta.label,
                color: meta.color,
                data: series.map((row) => Number(row.totals?.[metric] || 0)),
              },
            ],
            xAxis: { disableGrid: true, fontSize: 9, fontColor: '#8a928a' },
            yAxis: {
              gridType: 'dash',
              dashLength: 4,
              fontSize: 9,
              fontColor: '#8a928a',
              data: [{ min: 0 }],
            },
            legend: { show: false },
            padding: [10, 10, 0, 6],
            dataLabel: false,
            enableScroll: false,
            extra: { column: { width: 12, barBorderRadius: [4, 4, 0, 0] } },
          })
        })
    }, 30)
    return () => {
      if (timer.current) clearTimeout(timer.current)
    }
  }, [series, metric])

  return (
    <View className={styles.wrap}>
      <Canvas id="trend-chart" canvasId="trend-chart" type="2d" className={styles.canvas} />
    </View>
  )
}

export default TrendChart
