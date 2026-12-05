import { useEffect, useMemo, useState } from 'react'
import InteractiveChart from './InteractiveChart'
import type { ModeMetrics, SignalItem } from '../types'
import { MODE_LABELS } from '../types'
import { fmtNum, fmtPct, fmtPrice, fmtTime, fmtUSD, pctClass, smaPoints } from '../lib'

// LiveBacktestPanel: test backtest NGAY tren web bang du lieu that keo
// tu Alpaca qua backend local (server/app.py, FastAPI, cong 8005 —
// cung cong backend dashboard cua ban A). Backend dung chinh code
// cua project (strategy_signals.py + backtest.simulate +
// don_reentry.py) nen so lieu khop ban tinh. Khi backend chua chay
// hoac chua co key Alpaca, panel hien huong dan thay vi loi trang.
const API = 'http://localhost:8005'
const STRATS = ['MA', 'RSI', 'BB', 'COMBINED', 'DON'] as const
const TFS = ['1Min', '5Min', '15Min', '1Hour', '1Day'] as const

interface LiveTrade {
  entry_ts: number
  entry_price: number
  exit_ts: number
  exit_price: number
  qty: number
  pnl: number
  reason: string
}

interface LiveStrategyResult {
  metrics: ModeMetrics
  signals: SignalItem[]
  equity: number[][]
  trades: LiveTrade[]
}

interface LiveResponse {
  symbol: string
  asset_class: string
  timeframe: string
  bars: number[][]
  benchmark_pct: number
  results: Record<string, LiveStrategyResult>
}

type BackendState = 'checking' | 'up' | 'down'

function Guidance() {
  return (
    <div className="text-[11px] font-mono text-slate-400 bg-slate-800/50 border border-slate-700/60 rounded px-3 py-2 leading-relaxed">
      <p className="text-slate-200 font-semibold mb-1">Cách chạy backend Alpaca (2 terminal):</p>
      <p>
        Terminal 1 — backend: <span className="text-cyan-300">cd flink-topic4-merged/server</span> →{' '}
        <span className="text-cyan-300">pip install -r requirements.txt</span> → đặt key PAPER vào biến môi
        trường <span className="text-cyan-300">ALPACA_API_KEY</span> /{' '}
        <span className="text-cyan-300">ALPACA_SECRET_KEY</span> (hoặc copy{' '}
        <span className="text-cyan-300">.env.example</span> thành <span className="text-cyan-300">.env</span>)
        → <span className="text-cyan-300">uvicorn app:app --port 8005</span>.
      </p>
      <p>
        Terminal 2 — dashboard tĩnh như cũ (đang mở trang này). Key chỉ nằm ở máy của bạn (env/.env local),
        không gửi đi đâu ngoài Alpaca. Lấy key tại app.alpaca.markets → Paper Trading → API Keys.
      </p>
    </div>
  )
}

export default function LiveBacktestPanel() {
  const [backend, setBackend] = useState<BackendState>('checking')
  const [keysOk, setKeysOk] = useState<boolean | null>(null)
  const [symbol, setSymbol] = useState('BTC/USD')
  const [timeframe, setTimeframe] = useState<string>('1Day')
  const [start, setStart] = useState('2025-01-01')
  const [end, setEnd] = useState('')
  const [strategies, setStrategies] = useState<string[]>(['DON', 'MA'])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [data, setData] = useState<LiveResponse | null>(null)
  const [activeStrat, setActiveStrat] = useState<string>('DON')

  useEffect(() => {
    fetch(`${API}/api/health`)
      .then((r) => r.json())
      .then((j) => {
        setBackend('up')
        setKeysOk(!!j.alpaca_keys_configured)
      })
      .catch(() => setBackend('down'))
  }, [])

  const chartData = useMemo(() => {
    if (!data) return null
    return { candles: data.bars, sma20: smaPoints(data.bars, 20), sma50: smaPoints(data.bars, 50) }
  }, [data])

  const daily = timeframe === '1Day'
  const active = data?.results[activeStrat]

  async function run() {
    setLoading(true)
    setError(null)
    try {
      const res = await fetch(`${API}/api/backtest`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol,
          timeframe,
          start,
          end: end || undefined,
          strategies,
        }),
      })
      const json = await res.json().catch(() => null)
      if (!res.ok) {
        throw new Error(json?.detail ?? `Backend tra loi HTTP ${res.status}`)
      }
      const resp = json as LiveResponse
      setData(resp)
      if (!resp.results[activeStrat]) {
        setActiveStrat(Object.keys(resp.results)[0])
      }
      setBackend('up')
    } catch (e) {
      setData(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  const toggleStrat = (s: string) =>
    setStrategies((prev) => (prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]))

  const inputCls =
    'bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs font-mono text-slate-100 outline-none focus:border-blue-500'

  return (
    <section className="bg-slate-900/80 border border-slate-800 rounded-lg overflow-hidden">
      <div className="flex items-center gap-3 px-3 py-2 border-b border-slate-800 flex-wrap">
        <h2 className="text-xs font-bold tracking-wider text-slate-200 uppercase">
          Live Backtest — Alpaca
        </h2>
        <span className="text-[10px] font-mono text-slate-500">
          Kéo giá thật từ Alpaca (paper) → backtest bằng chính code của project tại backend local :8005
        </span>
        <span
          className={`ml-auto flex items-center gap-1.5 px-2 py-0.5 rounded border text-[10px] font-mono ${
            backend === 'up'
              ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
              : backend === 'down'
                ? 'bg-rose-500/10 text-rose-300 border-rose-500/30'
                : 'bg-slate-500/10 text-slate-300 border-slate-500/30'
          }`}
        >
          <span className={`w-2 h-2 rounded-full ${backend === 'up' ? 'bg-emerald-400' : backend === 'down' ? 'bg-rose-400' : 'bg-slate-400'}`} />
          {backend === 'up'
            ? `backend OK${keysOk === false ? ' · chưa có key Alpaca' : ''}`
            : backend === 'down'
              ? 'backend chưa chạy'
              : 'đang kiểm tra backend…'}
        </span>
      </div>

      <div className="p-3 flex flex-col gap-3">
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1">
            <span className="text-[10px] uppercase tracking-wider text-slate-400">Mã (vd BTC/USD, AAPL)</span>
            <input value={symbol} onChange={(e) => setSymbol(e.target.value)} className={`${inputCls} w-32`} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[10px] uppercase tracking-wider text-slate-400">Khung</span>
            <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className={inputCls}>
              {TFS.map((tf) => (
                <option key={tf} value={tf}>{tf}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[10px] uppercase tracking-wider text-slate-400">Từ ngày</span>
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className={inputCls} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[10px] uppercase tracking-wider text-slate-400">Đến ngày</span>
            <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className={inputCls} />
          </label>
          <div className="flex flex-col gap-1">
            <span className="text-[10px] uppercase tracking-wider text-slate-400">Chiến lược</span>
            <div className="flex gap-1 flex-wrap">
              {STRATS.map((s) => (
                <button
                  key={s}
                  onClick={() => toggleStrat(s)}
                  className={`px-2 py-1 rounded text-[11px] font-mono border ${
                    strategies.includes(s)
                      ? 'bg-indigo-600 text-white border-indigo-500'
                      : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
          <button
            onClick={run}
            disabled={loading || strategies.length === 0 || !symbol || !start}
            className="px-4 py-1.5 rounded bg-blue-600 hover:bg-blue-500 disabled:bg-slate-700 disabled:text-slate-400 text-white text-xs font-semibold"
          >
            {loading ? 'Đang kéo giá + backtest…' : 'Chạy backtest'}
          </button>
        </div>

        {backend === 'down' && <Guidance />}
        {error && (
          <div className="text-[11px] font-mono text-rose-300 bg-rose-950/40 border border-rose-800/60 rounded px-3 py-2 whitespace-pre-line">
            {error}
          </div>
        )}

        {data && active && chartData && (
          <>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[11px] font-mono text-slate-400">
                {data.symbol} · {data.timeframe} · {data.bars.length.toLocaleString('en-US')} nến · Mua &amp; giữ{' '}
                <span className={pctClass(data.benchmark_pct)}>{fmtPct(data.benchmark_pct)}</span>
              </span>
              <div className="flex gap-1 ml-auto">
                {Object.keys(data.results).map((s) => (
                  <button
                    key={s}
                    onClick={() => setActiveStrat(s)}
                    className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                      s === activeStrat
                        ? 'bg-blue-600 text-white border-blue-500'
                        : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
                    }`}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
            <div className="relative h-[420px] border border-slate-800 rounded overflow-hidden">
              <InteractiveChart data={chartData} signals={active.signals} intraday={!daily} />
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono">
                <thead>
                  <tr className="text-slate-400 border-b border-slate-800">
                    <th className="text-left px-2 py-1.5 font-semibold">Chiến lược</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Lãi/lỗ</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Max DD</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Sharpe</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Sortino</th>
                    <th className="text-right px-2 py-1.5 font-semibold">PF</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Lệnh</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Win %</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Exposure</th>
                    <th className="text-right px-2 py-1.5 font-semibold">Equity cuối</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.results).map(([s, r]) => (
                    <tr
                      key={s}
                      onClick={() => setActiveStrat(s)}
                      className={`border-b border-slate-800/60 cursor-pointer hover:bg-slate-800/40 ${s === activeStrat ? 'bg-slate-800/50' : ''}`}
                    >
                      <td className="px-2 py-1.5 text-slate-200">{MODE_LABELS[s] ?? s}</td>
                      <td className={`px-2 py-1.5 text-right ${pctClass(r.metrics.total_return_pct)}`}>{fmtPct(r.metrics.total_return_pct)}</td>
                      <td className="px-2 py-1.5 text-right text-rose-400">{fmtPct(r.metrics.max_drawdown_pct)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(r.metrics.sharpe)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(r.metrics.sortino)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(r.metrics.profit_factor)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{r.metrics.trades}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(r.metrics.win_rate_pct, 1)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtPct(r.metrics.exposure_pct)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-400">{fmtUSD(r.metrics.final_equity)} USD</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                Danh sách lệnh — {MODE_LABELS[activeStrat] ?? activeStrat} ({active.trades.length} lệnh)
              </div>
              <div className="max-h-[300px] overflow-y-auto border border-slate-800 rounded">
                <table className="w-full text-[11px] font-mono">
                  <thead className="sticky top-0 bg-slate-900">
                    <tr className="text-slate-400 border-b border-slate-800">
                      <th className="text-left px-2 py-1.5 font-semibold">Vào</th>
                      <th className="text-right px-2 py-1.5 font-semibold">Giá vào</th>
                      <th className="text-left px-2 py-1.5 font-semibold">Ra</th>
                      <th className="text-right px-2 py-1.5 font-semibold">Giá ra</th>
                      <th className="text-right px-2 py-1.5 font-semibold">Qty</th>
                      <th className="text-right px-2 py-1.5 font-semibold">PnL $</th>
                      <th className="text-left px-2 py-1.5 font-semibold">Lý do thoát</th>
                    </tr>
                  </thead>
                  <tbody>
                    {active.trades.map((t, i) => (
                      <tr key={i} className="border-b border-slate-800/50 hover:bg-slate-800/40">
                        <td className="px-2 py-1.5 text-slate-400 whitespace-nowrap">{fmtTime(t.entry_ts, daily)}</td>
                        <td className="px-2 py-1.5 text-right text-slate-200">{fmtPrice(t.entry_price)}</td>
                        <td className="px-2 py-1.5 text-slate-400 whitespace-nowrap">{fmtTime(t.exit_ts, daily)}</td>
                        <td className="px-2 py-1.5 text-right text-slate-200">{fmtPrice(t.exit_price)}</td>
                        <td className="px-2 py-1.5 text-right text-slate-400">{t.qty}</td>
                        <td className={`px-2 py-1.5 text-right ${pctClass(t.pnl)}`}>{fmtUSD(t.pnl)}</td>
                        <td className="px-2 py-1.5 text-slate-400">{t.reason}</td>
                      </tr>
                    ))}
                    {active.trades.length === 0 && (
                      <tr>
                        <td colSpan={7} className="px-2 py-3 text-center text-slate-500">Không có lệnh nào trong khoảng này.</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </div>
    </section>
  )
}
