import { useEffect, useRef } from 'react'
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { SignalItem } from '../types'

// InteractiveChart: bieu do nen TUONG TAC bang lightweight-charts
// (TradingView, open-source — cung thu vien trading-dashboard cua ban A
// dung): crosshair, keo/zoom/pan, truc gia + thoi gian day du, SMA20/50,
// volume o o duoi, marker BUY/SELL gan vao nen chua tin hieu.
// Dung chung cho chart tinh (TradingChart) va panel Live Backtest.
export interface ChartData {
  candles: number[][] // [t, o, h, l, c, v]
  sma20: number[][] // [t, value]
  sma50: number[][]
}

interface Props {
  data: ChartData | null
  signals: SignalItem[]
  intraday: boolean
}

const UP = '#10b981'
const DOWN = '#ef4444'

interface ChartRefs {
  chart: IChartApi
  candle: ISeriesApi<'Candlestick'>
  volume: ISeriesApi<'Histogram'>
  sma20: ISeriesApi<'Line'>
  sma50: ISeriesApi<'Line'>
  markers: ISeriesMarkersPluginApi<Time>
}

export default function InteractiveChart({ data, signals, intraday }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const refsRef = useRef<ChartRefs | null>(null)
  // Trang thai "dang fit toan bo du lieu": sau khi nap data + fitContent thi
  // la true; nguoi dung zoom/pan vao mot doan thi chuyen false. Khi resize
  // container ma van dang fit thi fit lai — neu khong, lightweight-charts
  // giu nguyen barSpacing luc fit ban dau va neo du lieu ve phia phai,
  // de lai khoang trang lon ben trai (loi Xierry gap tren Windows khi
  // phong to cua so sau khi trang da tai o khung hep hon).
  const fittedRef = useRef<boolean>(true)
  const barCountRef = useRef<number>(0)

  // Tao chart mot lan khi mount
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const chart = createChart(container, {
      width: container.clientWidth,
      height: container.clientHeight,
      layout: {
        background: { type: ColorType.Solid, color: '#0b1120' },
        textColor: '#94a3b8',
        fontSize: 11,
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
      },
      grid: {
        vertLines: { color: 'rgba(30,41,59,0.55)' },
        horzLines: { color: 'rgba(30,41,59,0.55)' },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: '#64748b', width: 1, style: 2, labelBackgroundColor: '#1e293b' },
        horzLine: { color: '#64748b', width: 1, style: 2, labelBackgroundColor: '#1e293b' },
      },
      rightPriceScale: { borderColor: '#1e293b' },
      timeScale: {
        borderColor: '#1e293b',
        timeVisible: intraday,
        secondsVisible: false,
      },
    })
    const candle = chart.addSeries(CandlestickSeries, {
      upColor: UP,
      downColor: DOWN,
      borderVisible: true,
      borderUpColor: UP,
      borderDownColor: DOWN,
      wickUpColor: UP,
      wickDownColor: DOWN,
    })
    const volume = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: 'vol',
    })
    chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    chart.priceScale('right').applyOptions({ scaleMargins: { top: 0.06, bottom: 0.18 } })
    const sma20 = chart.addSeries(LineSeries, {
      color: '#22d3ee',
      lineWidth: 1,
      title: 'SMA 20',
      priceLineVisible: false,
      lastValueVisible: false,
    })
    const sma50 = chart.addSeries(LineSeries, {
      color: '#f59e0b',
      lineWidth: 1,
      title: 'SMA 50',
      priceLineVisible: false,
      lastValueVisible: false,
    })
    const markers = createSeriesMarkers(candle, [])
    refsRef.current = { chart, candle, volume, sma20, sma50, markers }

    // Theo doi nguoi dung zoom/pan: khoang nhin khong con bao phu toan bo
    // so nen thi tat che do fit (resize khong duoc ghi de goc nhin cua ho).
    const onRangeChange = (range: { from: number; to: number } | null) => {
      if (!range || barCountRef.current === 0) return
      fittedRef.current = range.to - range.from >= barCountRef.current - 2
    }
    chart.timeScale().subscribeVisibleLogicalRangeChange(onRangeChange)

    const ro = new ResizeObserver((entries) => {
      const r = entries[0].contentRect
      chart.applyOptions({ width: Math.max(1, Math.floor(r.width)), height: Math.max(1, Math.floor(r.height)) })
      // Dang o che do fit toan bo thi fit lai theo kich thuoc moi, tranh
      // du lieu bi neo phai va de trang nua trai chart.
      if (fittedRef.current && barCountRef.current > 0) chart.timeScale().fitContent()
    })
    ro.observe(container)
    return () => {
      ro.disconnect()
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(onRangeChange)
      chart.remove()
      refsRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Cap nhat che do hien thi gio trong ngay khi doi khung
  useEffect(() => {
    refsRef.current?.chart.timeScale().applyOptions({ timeVisible: intraday, secondsVisible: false })
  }, [intraday])

  // Nap du lieu nen/SMA/volume
  useEffect(() => {
    const refs = refsRef.current
    if (!refs || !data) return
    refs.candle.setData(
      data.candles.map((c) => ({
        time: c[0] as UTCTimestamp,
        open: c[1],
        high: c[2],
        low: c[3],
        close: c[4],
      })),
    )
    refs.volume.setData(
      data.candles.map((c) => ({
        time: c[0] as UTCTimestamp,
        value: c[5],
        color: c[4] >= c[1] ? 'rgba(16,185,129,0.45)' : 'rgba(239,68,68,0.45)',
      })),
    )
    refs.sma20.setData(data.sma20.map((p) => ({ time: p[0] as UTCTimestamp, value: p[1] })))
    refs.sma50.setData(data.sma50.map((p) => ({ time: p[0] as UTCTimestamp, value: p[1] })))
    barCountRef.current = data.candles.length
    fittedRef.current = true
    refs.chart.timeScale().fitContent()
  }, [data])

  // Marker tin hieu: gan vao nen lon nhat <= ts cua tin hieu
  useEffect(() => {
    const refs = refsRef.current
    if (!refs || !data || data.candles.length === 0) return
    const times = data.candles.map((c) => c[0])
    const bucketOf = (ts: number): number | null => {
      let lo = 0
      let hi = times.length - 1
      let ans = -1
      while (lo <= hi) {
        const mid = (lo + hi) >> 1
        if (times[mid] <= ts) {
          ans = mid
          lo = mid + 1
        } else hi = mid - 1
      }
      return ans >= 0 ? times[ans] : null
    }
    // Gom marker theo (nen cua khung dang chon x huong x chien luoc): tin
    // hieu 1m cua BTC co toi 1.654 cai, gan het vao vai tram nen 4h — neu
    // cu moi tin hieu mot marker thi nhan chu "MA BUY"/"MA SELL" chong
    // kin chart. Moi nen chi giu tin hieu DAU TIEN cho moi cap
    // (huong, chien luoc).
    const grouped = new Map<string, { t: number; side: string; strategy: string }>()
    for (const s of signals) {
      const t = bucketOf(s.ts)
      if (t === null) continue
      const key = `${t}|${s.side}|${s.strategy}`
      if (!grouped.has(key)) grouped.set(key, { t, side: s.side, strategy: s.strategy })
    }
    const deduped = [...grouped.values()].sort((a, b) => a.t - b.t)
    // Sau gom ma van qua 120 marker thi bo han nhan chu, chi de mui ten —
    // nhan chi doc duoc khi chart du thong thoang.
    const showText = deduped.length <= 120
    const markers: SeriesMarker<Time>[] = deduped.map((m) => ({
      time: m.t as UTCTimestamp,
      position: m.side === 'BUY' ? 'belowBar' : 'aboveBar',
      shape: m.side === 'BUY' ? 'arrowUp' : 'arrowDown',
      color: m.side === 'BUY' ? UP : DOWN,
      text: showText ? `${m.strategy} ${m.side}` : '',
    }))
    refs.markers.setMarkers(markers)
  }, [data, signals])

  return <div ref={containerRef} className="absolute inset-0" />
}
