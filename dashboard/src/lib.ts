// Tien ich dinh dang so — so lieu tai chinh dung font mono o tang hien thi
export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const sign = v > 0 ? '+' : ''
  return `${sign}${v.toFixed(digits)}%`
}

export function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return v.toFixed(digits)
}

export function fmtUSD(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return v.toLocaleString('en-US', { maximumFractionDigits: 0 })
}

export function fmtPrice(v: number): string {
  return v.toLocaleString('en-US', {
    minimumFractionDigits: v < 10 ? 4 : 2,
    maximumFractionDigits: v < 10 ? 4 : 2,
  })
}

export function pctClass(v: number | null | undefined): string {
  if (v === null || v === undefined || v === 0) return 'text-slate-300'
  return v > 0 ? 'text-emerald-400' : 'text-rose-400'
}

export function fmtTime(ts: number, daily: boolean): string {
  const d = new Date(ts * 1000)
  if (daily) return d.toISOString().slice(0, 10)
  return d.toISOString().slice(0, 16).replace('T', ' ')
}

// SMA dang [ts, value] tu mang nen [t, o, h, l, c, v] — dung cho panel
// Live Backtest (backend chi tra bars tho, SMA tinh o frontend).
export function smaPoints(candles: number[][], window: number): number[][] {
  const out: number[][] = []
  let s = 0
  for (let i = 0; i < candles.length; i++) {
    s += candles[i][4]
    if (i >= window) s -= candles[i - window][4]
    if (i >= window - 1) out.push([candles[i][0], s / window])
  }
  return out
}
