// Kieu du lieu cho dashboard — khop voi file JSON do backtest_merged.py xuat ra
// (dashboard/public/data/*.json). Cau truc panel + dat ten hoc theo
// trading-dashboard cua ban A (AlgoTrading-ref), du lieu la cua ban B.

export interface GuardInfo {
  dll_events: number
  lockout_triggered: boolean
  lockout_ts: number | null
}

export interface ModeMetrics {
  final_equity: number
  total_return_pct: number
  benchmark_return_pct: number
  alpha_pct: number
  cagr_pct: number | null
  max_drawdown_pct: number
  sharpe: number | null
  sortino: number | null
  trades: number
  wins: number
  win_rate_pct: number
  profit_factor: number | null
  exposure_pct: number
  turnover_pct: number
  total_fees_usd: number
  avg_holding_bars: number
  bars: number
  guard?: GuardInfo
}

export type VariantKey = 'plain' | 'guarded' | 'article'

export interface AssetInfo {
  label: string
  kind: 'crypto' | 'stocks'
  timeframe: string
  bars: number
  from: string
  to: string
  benchmark_pct: number
  modes: Record<string, Partial<Record<VariantKey, ModeMetrics>>>
}

export interface MetricsFile {
  assets: Record<string, AssetInfo>
  assumptions: Record<string, unknown>
}

export interface CandlesFile {
  symbol: string
  timeframe: string
  candles: number[][] // [t, o, h, l, c, v]
  sma20: number[][] // [t, value]
  sma50: number[][]
}

export interface SignalItem {
  ts: number
  iso: string
  strategy: string
  side: 'BUY' | 'SELL'
  price: number
  reason: string
}

export interface SignalsFile {
  symbol: string
  signals: SignalItem[]
}

export interface EquityFile {
  symbol: string
  series: Record<string, Partial<Record<VariantKey, number[][]>>> // mode -> variant -> [ts, equity][]
}

export const MODES = ['MA', 'RSI', 'BB', 'COMBINED', 'DON'] as const
export type ModeKey = (typeof MODES)[number]

export const MODE_LABELS: Record<string, string> = {
  MA: 'MA Crossover 20/50',
  RSI: 'RSI Wilder (14)',
  BB: 'Bollinger Bands 20/2σ',
  COMBINED: 'Kết hợp cả ba',
  DON: 'DON-REENTRY-NOWIN ★ (chiến lược chính)',
}

export const VARIANT_LABELS: Record<VariantKey, string> = {
  plain: 'Cơ bản (không hàng rào)',
  guarded: 'Có hàng rào rủi ro (A)',
  article: 'Article-faithful (gốc)',
}
