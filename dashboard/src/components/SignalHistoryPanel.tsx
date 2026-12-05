import { useMemo, useState } from 'react'
import type { SignalItem } from '../types'
import { fmtPrice, fmtTime } from '../lib'

// SignalHistoryPanel viet lai theo ban A: nhat ky tin hieu Flink theo
// thoi gian, co ly do (reason) cho tung tin hieu — ly do duoc sinh tu
// chi tiet chi bao trong signals.jsonl cua ban B.
interface Props {
  signals: SignalItem[]
  daily: boolean
  mode: string
}

const STRAT_COLORS: Record<string, string> = {
  MA: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  RSI: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
  BB: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  DON: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
}
const PAGE = 400

export default function SignalHistoryPanel({ signals, daily, mode }: Props) {
  const [filter, setFilter] = useState<string>('ALL')
  const [showAll, setShowAll] = useState(false)

  const filtered = useMemo(() => {
    let list = signals
    // COMBINED chi la MA+RSI+BB — DON (chien luoc chinh) xem o che do rieng
    if (mode === 'COMBINED') list = list.filter((s) => s.strategy !== 'DON')
    else list = list.filter((s) => s.strategy === mode)
    if (filter !== 'ALL') list = list.filter((s) => s.strategy === filter)
    return [...list].sort((a, b) => b.ts - a.ts)
  }, [signals, filter, mode])

  const shown = showAll ? filtered : filtered.slice(0, PAGE)
  const strategies = useMemo(
    () => Array.from(new Set(signals.map((s) => s.strategy))).sort(),
    [signals],
  )

  return (
    <section className="bg-slate-900/80 border border-slate-800 rounded-lg overflow-hidden flex flex-col h-full min-h-[360px]">
      <div className="flex items-center gap-2 px-3 py-2 border-b border-slate-800">
        <h2 className="text-xs font-bold tracking-wider text-slate-200 uppercase">Lịch sử tín hiệu</h2>
        <span className="text-[10px] font-mono text-slate-500">{filtered.length} tín hiệu</span>
        <div className="flex gap-1 ml-auto">
          {['ALL', ...strategies].map((st) => (
            <button
              key={st}
              onClick={() => setFilter(st)}
              className={`px-1.5 py-0.5 rounded text-[10px] font-mono border ${
                filter === st
                  ? 'bg-blue-600 text-white border-blue-500'
                  : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>
      <div className="flex-1 overflow-y-auto">
        <table className="w-full text-[11px] font-mono">
          <thead className="sticky top-0 bg-slate-900">
            <tr className="text-slate-400 border-b border-slate-800">
              <th className="text-left px-3 py-1.5 font-semibold">Thời gian</th>
              <th className="text-left px-2 py-1.5 font-semibold">CL</th>
              <th className="text-left px-2 py-1.5 font-semibold">Chiều</th>
              <th className="text-right px-2 py-1.5 font-semibold">Giá</th>
              <th className="text-left px-3 py-1.5 font-semibold">Lý do</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((s, i) => (
              <tr key={`${s.ts}-${s.strategy}-${i}`} className="border-b border-slate-800/50 hover:bg-slate-800/40">
                <td className="px-3 py-1.5 text-slate-400 whitespace-nowrap">{fmtTime(s.ts, daily)}</td>
                <td className="px-2 py-1.5">
                  <span className={`px-1.5 py-0.5 rounded border text-[10px] ${STRAT_COLORS[s.strategy] ?? 'bg-slate-500/15 text-slate-300 border-slate-500/30'}`}>
                    {s.strategy}
                  </span>
                </td>
                <td className={`px-2 py-1.5 font-bold ${s.side === 'BUY' ? 'text-emerald-400' : 'text-rose-400'}`}>
                  {s.side}
                </td>
                <td className="px-2 py-1.5 text-right text-slate-200">{fmtPrice(s.price)}</td>
                <td className="px-3 py-1.5 text-slate-400">{s.reason}</td>
              </tr>
            ))}
            {shown.length === 0 && (
              <tr>
                <td colSpan={5} className="px-3 py-4 text-center text-slate-500">
                  Không có tín hiệu nào.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {filtered.length > PAGE && (
        <button
          onClick={() => setShowAll(!showAll)}
          className="px-3 py-2 text-[11px] font-mono text-blue-300 bg-slate-800/60 border-t border-slate-800 hover:bg-slate-800"
        >
          {showAll ? 'Thu gọn' : `Hiển thị tất cả ${filtered.length} tín hiệu (đang xem ${PAGE})`}
        </button>
      )}
    </section>
  )
}
