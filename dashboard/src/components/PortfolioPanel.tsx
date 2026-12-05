import { useMemo } from 'react'
import type { EquityFile, ModeMetrics, VariantKey } from '../types'
import { VARIANT_LABELS } from '../types'
import { fmtPct, fmtUSD, pctClass } from '../lib'

// PortfolioPanel viet lai theo ban A: the equity + duong cong von va
// drawdown. Ban gop dung SVG tu ve tren du lieu equity tinh cua backtest.
interface Props {
  equity: EquityFile | null
  mode: string
  variant: VariantKey
  availableVariants: VariantKey[]
  onVariant: (v: VariantKey) => void
  metrics: ModeMetrics | undefined
  assetLabel: string
}

function LineChart({ points, color, height, fill = true }: {
  points: number[][]
  color: string
  height: number
  fill?: boolean
}) {
  const { path, area, min, max } = useMemo(() => {
    if (points.length < 2) return { path: '', area: '', min: 0, max: 0 }
    const W = 600
    const H = 100
    let mn = Infinity
    let mx = -Infinity
    for (const p of points) {
      if (p[1] < mn) mn = p[1]
      if (p[1] > mx) mx = p[1]
    }
    const span = mx - mn || 1
    const t0 = points[0][0]
    const t1 = points[points.length - 1][0]
    const sx = (t: number) => ((t - t0) / Math.max(1, t1 - t0)) * W
    const sy = (v: number) => H - ((v - mn) / span) * (H - 8) - 4
    const d = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join(' ')
    return {
      path: d,
      area: `${d} L${W},${H} L0,${H} Z`,
      min: mn,
      max: mx,
    }
  }, [points])
  if (points.length < 2) return <div className="text-slate-500 text-xs">Không có dữ liệu.</div>
  return (
    <div>
      <svg viewBox="0 0 600 100" preserveAspectRatio="none" style={{ height, width: '100%' }} className="block">
        {fill && <path d={area} fill={color} opacity={0.12} />}
        <path d={path} fill="none" stroke={color} strokeWidth={1.4} vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="flex justify-between text-[10px] font-mono text-slate-500 mt-0.5">
        <span>min {fmtUSD(min)}</span>
        <span>max {fmtUSD(max)}</span>
      </div>
    </div>
  )
}

export default function PortfolioPanel({ equity, mode, variant, availableVariants, onVariant, metrics, assetLabel }: Props) {
  const series = equity?.series?.[mode]?.[variant] ?? []
  const ddSeries = useMemo(() => {
    let peak = -Infinity
    return series.map(([t, e]) => {
      peak = Math.max(peak, e)
      return [t, peak > 0 ? ((e - peak) / peak) * 100 : 0]
    })
  }, [series])

  return (
    <section className="bg-slate-900/80 border border-slate-800 rounded-lg overflow-hidden flex flex-col">
      <div className="flex items-center gap-2 px-3 py-2 border-b border-slate-800 flex-wrap">
        <h2 className="text-xs font-bold tracking-wider text-slate-200 uppercase">Vốn &amp; Drawdown</h2>
        <span className="text-[10px] font-mono text-slate-500 truncate">{assetLabel}</span>
        <div className="flex gap-1 ml-auto">
          {availableVariants.map((v) => (
            <button
              key={v}
              onClick={() => onVariant(v)}
              className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                v === variant
                  ? 'bg-blue-600 text-white border-blue-500'
                  : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
              }`}
            >
              {v}
            </button>
          ))}
        </div>
      </div>
      <div className="p-3 flex flex-col gap-3">
        <div className="grid grid-cols-4 gap-2">
          <div className="bg-slate-800/60 border border-slate-700/60 rounded p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Equity cuối</div>
            <div className="font-mono text-sm text-slate-100">{metrics ? fmtUSD(metrics.final_equity) : '—'} USD</div>
          </div>
          <div className="bg-slate-800/60 border border-slate-700/60 rounded p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Lãi/lỗ</div>
            <div className={`font-mono text-sm ${pctClass(metrics?.total_return_pct)}`}>
              {metrics ? fmtPct(metrics.total_return_pct) : '—'}
            </div>
          </div>
          <div className="bg-slate-800/60 border border-slate-700/60 rounded p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Max DD</div>
            <div className="font-mono text-sm text-rose-400">{metrics ? fmtPct(metrics.max_drawdown_pct) : '—'}</div>
          </div>
          <div className="bg-slate-800/60 border border-slate-700/60 rounded p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Sharpe</div>
            <div className="font-mono text-sm text-slate-100">
              {metrics?.sharpe !== null && metrics?.sharpe !== undefined ? metrics.sharpe.toFixed(2) : '—'}
            </div>
          </div>
        </div>
        <div>
          <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1">
            Equity curve — {VARIANT_LABELS[variant]}
          </div>
          <LineChart points={series} color="#3b82f6" height={130} />
        </div>
        <div>
          <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1">Drawdown (%)</div>
          <LineChart points={ddSeries} color="#f43f5e" height={64} />
        </div>
      </div>
    </section>
  )
}
