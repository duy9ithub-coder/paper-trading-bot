import type { CandlesFile, SignalItem } from '../types'
import InteractiveChart from './InteractiveChart'

// TradingChart: khung panel + tieu de + bo chon khung thoi gian (cho
// BTC: 1h/4h/1d gop tu 1m, hoc theo timeframe aggregator cua ban A).
// Phan ve do InteractiveChart (lightweight-charts) dam nhiem — thay
// ban Canvas 2D tinh truoc day.
interface Props {
  data: CandlesFile | null
  signals: SignalItem[]
  daily: boolean
  title: string
  timeframes?: string[]
  timeframe?: string
  onTimeframe?: (tf: string) => void
}

const TF_LABELS: Record<string, string> = { '1h': '1 giờ', '4h': '4 giờ', '1d': '1 ngày' }

export default function TradingChart({ data, signals, daily, title, timeframes, timeframe, onTimeframe }: Props) {
  return (
    <section className="bg-slate-900/80 border border-slate-800 rounded-lg overflow-hidden flex flex-col h-full">
      <div className="flex items-center gap-3 px-3 py-2 border-b border-slate-800 flex-wrap">
        <h2 className="text-xs font-bold tracking-wider text-slate-200 uppercase">{title}</h2>
        <span className="text-[10px] font-mono text-slate-500">
          {data ? `${data.symbol} · khung ${TF_LABELS[data.timeframe] ?? data.timeframe} · kéo/zoom/pan + crosshair` : ''}
        </span>
        {timeframes && timeframe && onTimeframe && (
          <div className="flex gap-1">
            {timeframes.map((tf) => (
              <button
                key={tf}
                onClick={() => onTimeframe(tf)}
                className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                  tf === timeframe
                    ? 'bg-blue-600 text-white border-blue-500'
                    : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
        )}
        <div className="flex items-center gap-3 ml-auto text-[10px] font-mono text-slate-400">
          <span className="flex items-center gap-1"><span className="w-3 h-[2px] bg-cyan-400 inline-block" /> SMA20</span>
          <span className="flex items-center gap-1"><span className="w-3 h-[2px] bg-amber-500 inline-block" /> SMA50</span>
          <span className="flex items-center gap-1"><span className="text-emerald-400">▲</span> BUY</span>
          <span className="flex items-center gap-1"><span className="text-rose-400">▼</span> SELL</span>
        </div>
      </div>
      <div className="flex-1 min-h-0 relative">
        {data ? (
          <InteractiveChart data={data} signals={signals} intraday={!daily} />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center text-slate-500 text-sm">
            Đang tải dữ liệu nến…
          </div>
        )}
      </div>
    </section>
  )
}
