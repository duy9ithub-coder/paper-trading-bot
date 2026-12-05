import type { AssetInfo, VariantKey } from '../types'
import { MODES, MODE_LABELS, VARIANT_LABELS } from '../types'
import { fmtNum, fmtPct, fmtUSD, pctClass } from '../lib'

// StrategyAnalyticsPanel viet lai theo ban A: bang metrics day du theo
// chien luoc x bien the. Bo metrics (Sharpe/Sortino/PF/exposure/turnover/
// alpha) hoc tu backtest/metrics.py cua A, tinh lai boi metrics.py cua
// ban gop voi annualization dung khung thoi gian.
interface Props {
  info: AssetInfo | undefined
}

const VARIANT_ORDER: VariantKey[] = ['plain', 'guarded', 'article']

export default function StrategyAnalyticsPanel({ info }: Props) {
  return (
    <section className="bg-slate-900/80 border border-slate-800 rounded-lg overflow-hidden">
      <div className="flex items-center gap-3 px-3 py-2 border-b border-slate-800">
        <h2 className="text-xs font-bold tracking-wider text-slate-200 uppercase">Phân tích chiến lược</h2>
        <span className="text-[10px] font-mono text-slate-500">
          {info ? info.label : ''} — Sharpe/Sortino theo lợi suất từng nến, annualization{' '}
          {info?.kind === 'crypto' ? '365×1440 (crypto 1m)' : '252 (nến ngày)'}
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs font-mono">
          <thead>
            <tr className="text-slate-400 border-b border-slate-800 bg-slate-900">
              <th className="text-left px-3 py-2 font-semibold">Chế độ</th>
              <th className="text-left px-2 py-2 font-semibold">Biến thể</th>
              <th className="text-right px-2 py-2 font-semibold">Lãi/lỗ</th>
              <th className="text-right px-2 py-2 font-semibold">Alpha</th>
              <th className="text-right px-2 py-2 font-semibold">CAGR</th>
              <th className="text-right px-2 py-2 font-semibold">Sharpe</th>
              <th className="text-right px-2 py-2 font-semibold">Sortino</th>
              <th className="text-right px-2 py-2 font-semibold">PF</th>
              <th className="text-right px-2 py-2 font-semibold">Max DD</th>
              <th className="text-right px-2 py-2 font-semibold">Lệnh</th>
              <th className="text-right px-2 py-2 font-semibold">Win %</th>
              <th className="text-right px-2 py-2 font-semibold">Exposure</th>
              <th className="text-right px-2 py-2 font-semibold">Turnover</th>
              <th className="text-right px-3 py-2 font-semibold">Phí $</th>
            </tr>
          </thead>
          <tbody>
            {info &&
              MODES.flatMap((mode) => {
                const variants = info.modes[mode] ?? {}
                return VARIANT_ORDER.filter((v) => variants[v]).map((v, vi) => {
                  const m = variants[v]!
                  return (
                    <tr key={`${mode}-${v}`} className="border-b border-slate-800/60 hover:bg-slate-800/40">
                      <td className="px-3 py-1.5 text-slate-200 whitespace-nowrap">
                        {vi === 0 ? MODE_LABELS[mode] : ''}
                      </td>
                      <td className="px-2 py-1.5">
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] ${
                            v === 'guarded'
                              ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                              : v === 'article'
                                ? 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                                : 'bg-slate-500/10 text-slate-300 border-slate-500/30'
                          }`}
                        >
                          {VARIANT_LABELS[v]}
                        </span>
                      </td>
                      <td className={`px-2 py-1.5 text-right ${pctClass(m.total_return_pct)}`}>
                        {fmtPct(m.total_return_pct)}
                      </td>
                      <td className={`px-2 py-1.5 text-right ${pctClass(m.alpha_pct)}`}>{fmtPct(m.alpha_pct)}</td>
                      <td className={`px-2 py-1.5 text-right ${pctClass(m.cagr_pct)}`}>{fmtPct(m.cagr_pct)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(m.sharpe)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(m.sortino)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(m.profit_factor)}</td>
                      <td className="px-2 py-1.5 text-right text-rose-400">{fmtPct(m.max_drawdown_pct)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{m.trades}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtNum(m.win_rate_pct, 1)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtPct(m.exposure_pct)}</td>
                      <td className="px-2 py-1.5 text-right text-slate-200">{fmtPct(m.turnover_pct, 0)}</td>
                      <td className="px-3 py-1.5 text-right text-slate-400">{fmtUSD(m.total_fees_usd)}</td>
                    </tr>
                  )
                })
              })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
