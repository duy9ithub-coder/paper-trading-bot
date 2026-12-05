import type { AssetInfo, ModeMetrics, VariantKey } from '../types'
import { MODE_LABELS, VARIANT_LABELS } from '../types'
import { fmtPct, pctClass } from '../lib'

// BacktestPanel viet lai theo ban A: doi chieu cac bien the backtest cua
// cung mot che do — plain (loi B) vs guarded (hang rao rui ro cua A:
// daily loss limit 5% + khoa drawdown 10%) vs article-faithful (logic
// goc bai Gaddam, chi co o mode co phieu).
interface Props {
  info: AssetInfo | undefined
  mode: string
}

function Row({ label, m, accent }: { label: string; m: ModeMetrics; accent: string }) {
  return (
    <div className={`flex items-center gap-3 rounded border px-3 py-2 ${accent}`}>
      <span className="text-[11px] font-semibold text-slate-200 w-44 shrink-0">{label}</span>
      <span className={`font-mono text-sm w-24 text-right ${pctClass(m.total_return_pct)}`}>
        {fmtPct(m.total_return_pct)}
      </span>
      <span className="font-mono text-xs text-slate-400 w-28 text-right">DD {fmtPct(m.max_drawdown_pct)}</span>
      <span className="font-mono text-xs text-slate-400 w-20 text-right">{m.trades} lệnh</span>
      <span className="font-mono text-xs text-slate-400 w-24 text-right">win {m.win_rate_pct.toFixed(1)}%</span>
      <span className="font-mono text-xs text-slate-500 text-right flex-1">{m.final_equity.toLocaleString('en-US')} USD</span>
    </div>
  )
}

export default function BacktestPanel({ info, mode }: Props) {
  const variants = info?.modes?.[mode] ?? {}
  const plain = variants.plain
  const guarded = variants.guarded
  const article = variants.article
  const delta =
    plain && guarded ? guarded.total_return_pct - plain.total_return_pct : null

  return (
    <section className="bg-slate-900/80 border border-slate-800 rounded-lg overflow-hidden flex flex-col">
      <div className="flex items-center gap-3 px-3 py-2 border-b border-slate-800">
        <h2 className="text-xs font-bold tracking-wider text-slate-200 uppercase">Đối chiếu biến thể backtest</h2>
        <span className="text-[10px] font-mono text-slate-500">{MODE_LABELS[mode]}</span>
      </div>
      <div className="p-3 flex flex-col gap-2">
        {plain && (
          <Row label={VARIANT_LABELS.plain} m={plain} accent="border-slate-700/60 bg-slate-800/40" />
        )}
        {guarded && (
          <Row label={VARIANT_LABELS.guarded} m={guarded} accent="border-emerald-700/40 bg-emerald-900/10" />
        )}
        {article && (
          <Row label={VARIANT_LABELS.article} m={article} accent="border-amber-700/40 bg-amber-900/10" />
        )}
        {!plain && <div className="text-slate-500 text-xs">Không có dữ liệu biến thể.</div>}

        {guarded?.guard && (
          <div className="text-[11px] font-mono text-slate-400 bg-slate-800/50 border border-slate-700/60 rounded px-3 py-2">
            Hàng rào rủi ro: khóa drawdown 10%{' '}
            {guarded.guard.lockout_triggered ? (
              <span className="text-rose-300">
                ĐÃ KÍCH HOẠT
                {guarded.guard.lockout_ts
                  ? ` tại ${new Date(guarded.guard.lockout_ts * 1000).toISOString().slice(0, 16).replace('T', ' ')}`
                  : ''}
              </span>
            ) : (
              <span className="text-emerald-300">chưa kích hoạt</span>
            )}{' '}
            · daily loss limit 5%: {guarded.guard.dll_events} lần chạm.
          </div>
        )}
        {delta !== null && (
          <div className="text-[11px] font-mono text-slate-400">
            Chênh lệch guarded − plain về lãi/lỗ:{' '}
            <span className={pctClass(delta)}>{fmtPct(delta)}</span>
            {info?.kind === 'crypto'
              ? ' — trên BTC 1m, lockout cắt lỗ tại −10% thay vì để trôi tới −54…−75%.'
              : ' — trên nến ngày 5 năm, lockout vĩnh viễn thường khóa đúng đáy 2022 và bỏ lỡ nhịp hồi sau đó (bản live của A có operator reset, backtest tĩnh thì không).'}
          </div>
        )}
        {!article && info?.kind === 'stocks' && (
          <div className="text-[11px] font-mono text-slate-500">
            Chế độ {mode} không có bản article-faithful (bài gốc không có chiến lược này).
          </div>
        )}
      </div>
    </section>
  )
}

export type { VariantKey }
