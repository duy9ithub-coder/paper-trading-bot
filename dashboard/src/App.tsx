import { useEffect, useMemo, useState } from 'react'
import TopBar from './components/TopBar'
import TradingChart from './components/TradingChart'
import PortfolioPanel from './components/PortfolioPanel'
import StrategyAnalyticsPanel from './components/StrategyAnalyticsPanel'
import BacktestPanel from './components/BacktestPanel'
import SignalHistoryPanel from './components/SignalHistoryPanel'
import LiveBacktestPanel from './components/LiveBacktestPanel'
import type {
  CandlesFile,
  EquityFile,
  MetricsFile,
  ModeKey,
  SignalsFile,
  VariantKey,
} from './types'

// App viet lai theo bo cuc quant terminal cua ban A (trading-dashboard):
// TopBar + luoi panel (chart lon ben trai, cot phai, bang phan tich duoi).
// Khac ban A: du lieu TINH tu backtest that (khong WebSocket/Kafka live),
// doc tu public/data/*.json do backtest_merged.py xuat ra.
const DATA = `${import.meta.env.BASE_URL}data/`

async function fetchJson<T>(url: string): Promise<T> {
  const res = await fetch(url)
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`)
  return (await res.json()) as T
}

export default function App() {
  const [metrics, setMetrics] = useState<MetricsFile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [asset, setAsset] = useState<string>('BTC')
  const [mode, setMode] = useState<ModeKey>('MA')
  const [variant, setVariant] = useState<VariantKey>('plain')
  const [btcTf, setBtcTf] = useState<string>('4h')
  const [candles, setCandles] = useState<CandlesFile | null>(null)
  const [signals, setSignals] = useState<SignalsFile | null>(null)
  const [equity, setEquity] = useState<EquityFile | null>(null)

  useEffect(() => {
    fetchJson<MetricsFile>(`${DATA}metrics.json`)
      .then(setMetrics)
      .catch((e) => setError(`Không tải được data/metrics.json — ${e.message}. Hãy chạy run_all.sh trước.`))
  }, [])

  const isPortfolio = asset === 'PORTFOLIO'

  useEffect(() => {
    setCandles(null)
    setSignals(null)
    setEquity(null)
    if (!isPortfolio) {
      // BTC co 3 khung hien thi (1h/4h/1d gop tu 1m) — file rieng theo khung;
      // co phieu chi co nen ngay.
      const candleUrl =
        asset === 'BTC' ? `${DATA}candles_BTC_${btcTf}.json` : `${DATA}candles_${asset}.json`
      fetchJson<CandlesFile>(candleUrl).then(setCandles).catch(() => setCandles(null))
      fetchJson<SignalsFile>(`${DATA}signals_${asset}.json`).then(setSignals).catch(() => setSignals(null))
    }
    fetchJson<EquityFile>(`${DATA}equity_${asset}.json`).then(setEquity).catch(() => setEquity(null))
  }, [asset, isPortfolio, btcTf])

  const info = metrics?.assets?.[asset]
  const assetOrder = useMemo(() => (metrics ? Object.keys(metrics.assets) : []), [metrics])

  const availableVariants = useMemo<VariantKey[]>(() => {
    const fromMetrics = info?.modes?.[mode] ? (Object.keys(info.modes[mode]) as VariantKey[]) : []
    const order: VariantKey[] = ['plain', 'guarded', 'article']
    return order.filter((v) => fromMetrics.includes(v))
  }, [info, mode])

  useEffect(() => {
    if (availableVariants.length && !availableVariants.includes(variant)) {
      setVariant(availableVariants[0])
    }
  }, [availableVariants, variant])

  const chartSignals = useMemo(() => {
    const all = signals?.signals ?? []
    // COMBINED = MA+RSI+BB cua bai goc — khong tron tin hieu DON
    // (chien luoc chinh dung rieng mot che do).
    return mode === 'COMBINED' ? all.filter((s) => s.strategy !== 'DON') : all.filter((s) => s.strategy === mode)
  }, [signals, mode])

  const modeMetrics = info?.modes?.[mode]?.[variant]

  if (error) {
    return (
      <div className="min-h-screen bg-[#070a10] text-rose-300 flex items-center justify-center p-6 font-mono text-sm">
        {error}
      </div>
    )
  }
  if (!metrics) {
    return (
      <div className="min-h-screen bg-[#070a10] text-slate-400 flex items-center justify-center font-mono text-sm">
        Đang tải dữ liệu backtest…
      </div>
    )
  }

  return (
    <div className="flex flex-col min-h-screen bg-[#070a10] text-slate-100 font-sans">
      <TopBar
        assets={metrics.assets}
        assetOrder={assetOrder}
        asset={asset}
        mode={mode}
        onAsset={setAsset}
        onMode={setMode}
      />
      <main className="flex-1 p-3 md:p-4 flex flex-col gap-3 md:gap-4 max-w-[1600px] w-full mx-auto">
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-3 md:gap-4">
          <div className="lg:col-span-3 h-[520px]">
            {isPortfolio ? (
              <section className="bg-slate-900/80 border border-slate-800 rounded-lg h-full flex items-center justify-center p-6">
                <p className="text-slate-400 text-sm text-center max-w-md">
                  PORTFOLIO là danh mục gộp 5 mã chia đều vốn — không có một chuỗi giá
                  duy nhất để vẽ nến. Chọn từng mã (AAPL/MSFT/NVDA/AMZN/GOOGL) để xem
                  biểu đồ nến + tín hiệu; đường equity của danh mục nằm ở panel Vốn &amp;
                  Drawdown bên dưới.
                </p>
              </section>
            ) : (
              <TradingChart
                data={candles}
                signals={chartSignals}
                daily={asset === 'BTC' ? btcTf === '1d' : info?.timeframe === '1d'}
                title={`Biểu đồ nến — ${asset}`}
                timeframes={asset === 'BTC' ? ['1h', '4h', '1d'] : undefined}
                timeframe={asset === 'BTC' ? btcTf : undefined}
                onTimeframe={asset === 'BTC' ? setBtcTf : undefined}
              />
            )}
          </div>
          <div className="h-[520px]">
            {isPortfolio ? (
              <section className="bg-slate-900/80 border border-slate-800 rounded-lg h-full flex items-center justify-center p-6">
                <p className="text-slate-400 text-sm text-center">
                  Tín hiệu được phát theo từng mã riêng — chọn một mã cụ thể để xem
                  lịch sử tín hiệu kèm lý do.
                </p>
              </section>
            ) : (
              <SignalHistoryPanel signals={signals?.signals ?? []} daily={info?.timeframe === '1d'} mode={mode} />
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 md:gap-4">
          <PortfolioPanel
            equity={equity}
            mode={mode}
            variant={variant}
            availableVariants={availableVariants}
            onVariant={setVariant}
            metrics={modeMetrics}
            assetLabel={info?.label ?? asset}
          />
          <BacktestPanel info={info} mode={mode} />
        </div>

        <StrategyAnalyticsPanel info={info} />

        <LiveBacktestPanel />

        <footer className="text-[11px] font-mono text-slate-500 pb-2">
          Bản gộp Topic 4: lõi chiến lược + backtest của flink-topic4 (B) · bộ metrics và hàng rào
          rủi ro học từ AlgoTrading-ref (A) · giao diện viết lại theo phong cách trading-dashboard
          của A (không sao chép mã nguồn). Mọi số liệu là kết quả backtest thật trên dữ liệu tĩnh —
          không phải giao dịch trực tiếp, không phải lời khuyên đầu tư.
        </footer>
      </main>
    </div>
  )
}
