import type { AssetInfo, ModeKey } from '../types'
import { MODES, MODE_LABELS } from '../types'
import { fmtPct, pctClass } from '../lib'

// TopBar viet lai theo bo cuc cua ban A (trading-dashboard/TopBar.tsx):
// brand + badge trang thai ben trai, bo chon tai san/che do dang pill,
// badge PAPER ONLY / STATIC DATA. Du lieu tinh (backtest) nen khong co
// WebSocket/LIVE nhu ban goc — ghi ro bang badge "STATIC BACKTEST".
interface Props {
  assets: Record<string, AssetInfo>
  assetOrder: string[]
  asset: string
  mode: ModeKey
  onAsset: (a: string) => void
  onMode: (m: ModeKey) => void
}

export default function TopBar({ assets, assetOrder, asset, mode, onAsset, onMode }: Props) {
  const info = assets[asset]
  return (
    <header className="bg-slate-900/95 border-b border-slate-800 sticky top-0 z-30 shadow-md backdrop-blur select-none">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 md:px-4 py-2.5">
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 bg-blue-600/20 border border-blue-500/30 rounded-lg text-blue-400 font-mono font-bold text-sm leading-none">
            T4
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-wider text-slate-100 flex items-center gap-2">
              TOPIC4 MERGED TERMINAL
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-blue-500/20 text-blue-300 border border-blue-500/30 font-mono">
                B×A
              </span>
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 font-mono font-bold">
                BACKTEST
              </span>
            </h1>
            <p className="text-[10px] text-slate-400 font-mono">
              Flink strategies (B) · risk guards + metrics (A) · static results
            </p>
          </div>
        </div>

        <nav className="flex items-center gap-1 flex-wrap">
          {assetOrder.map((sym) => (
            <button
              key={sym}
              onClick={() => onAsset(sym)}
              className={`px-2.5 py-1 rounded text-xs font-semibold font-mono border transition-colors ${
                sym === asset
                  ? 'bg-blue-600 text-white border-blue-500'
                  : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
              }`}
            >
              {sym}
            </button>
          ))}
        </nav>

        <nav className="flex items-center gap-1 flex-wrap">
          {MODES.map((m) => (
            <button
              key={m}
              onClick={() => onMode(m)}
              title={MODE_LABELS[m]}
              className={`px-2.5 py-1 rounded text-xs font-semibold font-mono border transition-colors ${
                m === mode
                  ? 'bg-indigo-600 text-white border-indigo-500'
                  : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
              }`}
            >
              {m}
            </button>
          ))}
        </nav>

        <div className="flex items-center gap-2 ml-auto flex-wrap">
          {info && (
            <span className="text-[11px] font-mono text-slate-400">
              {info.timeframe === '1m' ? 'BTC 1m' : 'Nến ngày'} · {info.bars.toLocaleString('en-US')} nến · Mua &amp; giữ{' '}
              <span className={pctClass(info.benchmark_pct)}>{fmtPct(info.benchmark_pct)}</span>
            </span>
          )}
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-800 text-slate-300 border border-slate-700 text-[11px] font-semibold uppercase tracking-wider">
            <span className="w-2 h-2 rounded-full bg-slate-400" />
            Static backtest data
          </span>
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-emerald-950 text-emerald-300 border border-emerald-800 text-[11px] font-semibold uppercase tracking-wider">
            Paper only
          </span>
        </div>
      </div>
    </header>
  )
}
