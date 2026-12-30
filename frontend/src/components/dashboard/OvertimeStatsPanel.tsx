import React, { useEffect, useMemo, useState } from 'react';
import { ClockIcon, CalendarDaysIcon, TrophyIcon, UsersIcon } from '@heroicons/react/24/outline';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import { dashboardAPI } from '@/utils/api';
import { NO_LEGAL_ENTITY } from '@/utils/api/system.api';
import type { OvertimeLegalEntity, OvertimeStats } from '@/utils/api/system.api';

/**
 * Tab "Tăng ca" của Dashboard: tổng giờ OT trong năm, theo tháng, người OT nhiều nhất —
 * chia theo pháp nhân (Đơn vị làm việc HIỆN TẠI của nhân viên).
 * Số liệu = giờ tăng ca ĐÃ DUYỆT do BE tính (GET /api-hrm/dashboard/overtime-stats/) —
 * FE không tự cộng lại, danh sách pháp nhân cũng lấy từ BE.
 */

// Màu theo pháp nhân, gán theo thứ tự cố định của danh sách BE trả về (không theo thứ hạng),
// đã kiểm tra phân biệt được với người mù màu. "Chưa có pháp nhân" luôn là xám.
const ENTITY_COLORS = ['#1B65B8', '#D97706', '#0D9488', '#C026D3']; // slot đầu = primary-500
const NO_ENTITY_COLOR = '#6B7280';

const fmtHours = (v: number) => `${(v || 0).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} giờ`;

const entityLabel = (e: OvertimeLegalEntity) => (e.code === NO_LEGAL_ENTITY ? e.name : e.code);

interface EntityView extends OvertimeLegalEntity {
  key: string; // dataKey cho recharts (mã pháp nhân có thể chứa ký tự lạ)
  label: string;
  color: string;
}

const Card = ({ icon: Icon, label, value, sub }: { icon: React.ElementType; label: string; value: string; sub?: string }) => (
  <div className="bg-white rounded-2xl border border-gray-100 border-l-4 border-l-primary-500 shadow-sm p-5 min-w-0">
    <div className="h-9 w-9 bg-primary-100 text-primary-600 rounded-xl flex items-center justify-center mb-3">
      <Icon className="h-5 w-5" />
    </div>
    <p className="text-[11px] font-medium text-gray-600 uppercase tracking-wide">{label}</p>
    <p className="text-2xl font-extrabold text-gray-900 tracking-tight mt-0.5 truncate" title={value}>{value}</p>
    {sub && <p className="text-xs text-gray-600 mt-1 truncate" title={sub}>{sub}</p>}
  </div>
);

const Swatch = ({ color }: { color: string }) => (
  <span className="inline-block h-2.5 w-2.5 rounded-sm shrink-0" style={{ backgroundColor: color }} />
);

const EntityChip = ({ entity }: { entity?: EntityView }) =>
  entity ? (
    <span className="inline-flex items-center gap-1.5 text-gray-700 whitespace-nowrap">
      <Swatch color={entity.color} />
      {entity.label}
    </span>
  ) : (
    <span className="text-gray-400">—</span>
  );

const MonthTooltip = ({ active, payload, entities }: any) => {
  if (!active || !payload?.length) return null;
  const m = payload[0].payload;
  const parts = (entities as EntityView[]).filter((e) => (m[e.key] || 0) > 0);
  return (
    <div className="bg-gray-900/95 rounded-xl px-3 py-2 shadow-xl text-xs max-w-[240px]">
      <p className="text-white/60 mb-0.5">Tháng {m.month}</p>
      <p className="text-white font-bold text-sm">{fmtHours(m.hours)}</p>
      {parts.length > 1 && parts.map((e) => (
        <p key={e.key} className="flex items-center gap-1.5 text-white/80">
          <Swatch color={e.color} />
          <span className="truncate">{e.label}</span>
          <span className="ml-auto pl-2 tabular-nums text-white">{fmtHours(m[e.key])}</span>
        </p>
      ))}
      <p className="text-white/80 mt-0.5">{m.employee_count} người tăng ca</p>
      {m.top && <p className="text-white/80 mt-0.5 truncate">Nhiều nhất: {m.top.full_name} ({fmtHours(m.top.hours)})</p>}
    </div>
  );
};

const OvertimeStatsPanel: React.FC = () => {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [legalEntity, setLegalEntity] = useState(''); // '' = tất cả pháp nhân
  const [data, setData] = useState<OvertimeStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    dashboardAPI.getOvertimeStats(year, legalEntity)
      .then((res) => { if (!cancelled) setData(res); })
      .catch((err: any) => {
        if (!cancelled) setError(err?.response?.data?.error || err.message || 'Lỗi khi tải thống kê tăng ca');
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [year, legalEntity]);

  // Danh sách pháp nhân lấy từ BE (luôn đủ cả năm, không phụ thuộc bộ lọc) → màu giữ nguyên khi lọc.
  const entities: EntityView[] = useMemo(() => {
    let slot = 0;
    return (data?.legal_entities ?? []).map((e, i) => ({
      ...e,
      key: `e${i}`,
      label: entityLabel(e),
      color: e.code === NO_LEGAL_ENTITY ? NO_ENTITY_COLOR : ENTITY_COLORS[slot++ % ENTITY_COLORS.length],
    }));
  }, [data]);
  const entityByCode = useMemo(() => new Map(entities.map((e) => [e.code, e])), [entities]);
  const selected = legalEntity ? entityByCode.get(legalEntity) : undefined;
  // Cột chồng theo pháp nhân khi xem tất cả; lọc 1 pháp nhân thì chỉ còn cột của pháp nhân đó.
  const chartEntities = selected ? [selected] : entities;
  const allTotal = entities.reduce((sum, e) => sum + e.total_hours, 0);

  const chartData = useMemo(() => (data?.months ?? []).map((m) => {
    const row: Record<string, any> = { ...m };
    entities.forEach((e) => { row[e.key] = m.by_legal_entity?.[e.code] || 0; });
    return row;
  }), [data, entities]);

  const peakMonth = useMemo(() => {
    if (!data) return null;
    return data.months.reduce((best, m) => (m.hours > (best?.hours ?? 0) ? m : best), null as OvertimeStats['months'][number] | null);
  }, [data]);

  const top = data?.top_employees[0];
  const scopeLabel = selected ? ` · ${selected.label}` : '';
  const showEntityColumns = !selected && entities.length > 1;

  const pill = (active: boolean) =>
    `inline-flex items-center gap-2 h-9 rounded-lg border px-3 text-sm transition-colors ${
      active
        ? 'border-primary-500 bg-primary-50 text-primary-700 font-semibold'
        : 'border-gray-200 bg-white text-gray-700 hover:border-gray-300 hover:bg-gray-50'
    }`;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-gray-900">Thống kê tăng ca năm {year}{scopeLabel}</h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Giờ tăng ca đã duyệt, chia theo pháp nhân hiện tại của nhân viên.
            Giờ tính lương có thể thấp hơn do đối chiếu chấm công.
          </p>
        </div>
        <select
          value={year}
          onChange={(e) => setYear(Number(e.target.value))}
          className="h-9 rounded-lg border border-gray-200 bg-white px-3 text-sm text-gray-800 focus:border-primary-500 focus:ring-primary-500"
          aria-label="Chọn năm"
        >
          {[thisYear, thisYear - 1, thisYear - 2].map((y) => <option key={y} value={y}>Năm {y}</option>)}
        </select>
      </div>

      {entities.length > 0 && (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Chọn pháp nhân">
          <button type="button" className={pill(!legalEntity)} aria-pressed={!legalEntity} onClick={() => setLegalEntity('')}>
            Tất cả pháp nhân
            <span className="tabular-nums text-gray-500 font-normal">{fmtHours(allTotal)}</span>
          </button>
          {entities.map((e) => (
            <button key={e.code} type="button" className={pill(legalEntity === e.code)} aria-pressed={legalEntity === e.code}
              onClick={() => setLegalEntity(e.code)} title={e.name}>
              <Swatch color={e.color} />
              {e.label}
              <span className="tabular-nums text-gray-500 font-normal">
                {fmtHours(e.total_hours)}{allTotal > 0 ? ` · ${Math.round((e.total_hours / allTotal) * 100)}%` : ''}
              </span>
            </button>
          ))}
        </div>
      )}

      {loading && !data ? (
        <div className="bg-white rounded-2xl border border-gray-100 shadow-sm flex items-center justify-center py-16">
          <div className="animate-spin rounded-full h-7 w-7 border-b-2 border-primary-600" />
        </div>
      ) : error ? (
        <div className="bg-white rounded-2xl border border-red-100 shadow-sm p-6 text-sm text-red-600 text-center">{error}</div>
      ) : data && (
        <div className={`space-y-5 transition-opacity ${loading ? 'opacity-50 pointer-events-none' : ''}`}>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Card icon={ClockIcon} label={`Tổng giờ OT năm ${year}${scopeLabel}`} value={fmtHours(data.total_hours)} />
            <Card icon={CalendarDaysIcon} label="Tháng OT cao nhất"
              value={peakMonth ? `Tháng ${peakMonth.month}` : '—'}
              sub={peakMonth ? fmtHours(peakMonth.hours) : 'Chưa có giờ tăng ca'} />
            <Card icon={TrophyIcon} label="OT nhiều nhất năm"
              value={top ? top.full_name : '—'}
              sub={top ? `${fmtHours(top.hours)} · ${top.employee_code}${top.department ? ` · ${top.department}` : ''}` : 'Chưa có giờ tăng ca'} />
            <Card icon={UsersIcon} label="Số người có tăng ca" value={`${data.employee_count}`} sub="Trong năm" />
          </div>

          <div className="bg-white rounded-2xl border border-gray-100 border-l-4 border-l-primary-500 shadow-sm p-5">
            <div className="flex flex-wrap items-start justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-gray-900">Giờ tăng ca theo tháng{scopeLabel}</h3>
                <p className="text-xs text-gray-500 mt-0.5">Rê chuột vào cột để xem giờ từng pháp nhân, số người và người tăng ca nhiều nhất tháng</p>
              </div>
              {chartEntities.length > 1 && (
                <div className="flex flex-wrap gap-3 text-xs text-gray-700">
                  {chartEntities.map((e) => (
                    <span key={e.key} className="inline-flex items-center gap-1.5"><Swatch color={e.color} />{e.label}</span>
                  ))}
                </div>
              )}
            </div>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f3f4f6" vertical={false} />
                <XAxis dataKey="month" tickFormatter={(m) => `T${m}`} tick={{ fontSize: 11, fill: '#4b5563' }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: '#4b5563' }} axisLine={false} tickLine={false} width={40}
                  tickFormatter={(v) => `${v}h`} allowDecimals={false} />
                <Tooltip content={<MonthTooltip entities={chartEntities} />} cursor={{ fill: 'rgba(27, 101, 184, 0.06)' }} />
                {chartEntities.map((e, i) => (
                  <Bar key={e.key} dataKey={e.key} name={e.label} stackId="ot" fill={e.color} maxBarSize={36}
                    stroke="#ffffff" strokeWidth={chartEntities.length > 1 ? 1 : 0}
                    radius={i === chartEntities.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div className="bg-white rounded-2xl border border-gray-100 border-l-4 border-l-primary-500 shadow-sm p-5 min-w-0">
              <h3 className="text-sm font-bold text-gray-900 mb-3">Theo tháng{scopeLabel}</h3>
              <div className="overflow-x-auto rounded-xl border border-gray-100">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 border-b border-gray-100">
                    <tr>
                      <th className="text-left px-3 py-2.5 font-semibold text-gray-600">Tháng</th>
                      {showEntityColumns && entities.map((e) => (
                        <th key={e.key} className="text-right px-3 py-2.5 font-semibold text-gray-600 whitespace-nowrap">
                          <span className="inline-flex items-center gap-1.5"><Swatch color={e.color} />{e.label}</span>
                        </th>
                      ))}
                      <th className="text-right px-3 py-2.5 font-semibold text-gray-600">Tổng giờ</th>
                      <th className="text-right px-3 py-2.5 font-semibold text-gray-600">Số người</th>
                      <th className="text-left px-3 py-2.5 font-semibold text-gray-600">OT nhiều nhất</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-50">
                    {data.months.filter((m) => m.hours > 0).map((m) => (
                      <tr key={m.month}>
                        <td className="px-3 py-2 font-medium text-gray-800 whitespace-nowrap">Tháng {m.month}</td>
                        {showEntityColumns && entities.map((e) => (
                          <td key={e.key} className="px-3 py-2 text-right tabular-nums text-gray-700 whitespace-nowrap">
                            {m.by_legal_entity?.[e.code] ? fmtHours(m.by_legal_entity[e.code]) : '—'}
                          </td>
                        ))}
                        <td className="px-3 py-2 text-right tabular-nums font-semibold text-gray-900 whitespace-nowrap">{fmtHours(m.hours)}</td>
                        <td className="px-3 py-2 text-right tabular-nums text-gray-700">{m.employee_count}</td>
                        <td className="px-3 py-2 text-gray-700">
                          {m.top ? <><span className="font-medium text-gray-900">{m.top.full_name}</span> · {fmtHours(m.top.hours)}</> : '—'}
                        </td>
                      </tr>
                    ))}
                    {data.months.every((m) => m.hours <= 0) && (
                      <tr><td colSpan={4 + (showEntityColumns ? entities.length : 0)} className="px-3 py-6 text-center text-gray-500">
                        Chưa có giờ tăng ca đã duyệt trong năm {year}{scopeLabel}
                      </td></tr>
                    )}
                  </tbody>
                  {data.total_hours > 0 && (
                    <tfoot className="bg-primary-50 border-t-2 border-primary-200">
                      <tr>
                        <td className="px-3 py-2 font-bold text-gray-900">Cả năm</td>
                        {showEntityColumns && entities.map((e) => (
                          <td key={e.key} className="px-3 py-2 text-right tabular-nums font-bold text-gray-900 whitespace-nowrap">{fmtHours(e.total_hours)}</td>
                        ))}
                        <td className="px-3 py-2 text-right tabular-nums font-bold text-gray-900 whitespace-nowrap">{fmtHours(data.total_hours)}</td>
                        <td className="px-3 py-2 text-right tabular-nums font-bold text-gray-900">{data.employee_count}</td>
                        <td className="px-3 py-2" />
                      </tr>
                    </tfoot>
                  )}
                </table>
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-gray-100 border-l-4 border-l-primary-500 shadow-sm p-5 min-w-0">
              <h3 className="text-sm font-bold text-gray-900 mb-3">Top {data.top_employees.length || 10} người tăng ca nhiều nhất năm{scopeLabel}</h3>
              <div className="overflow-x-auto rounded-xl border border-gray-100">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 border-b border-gray-100">
                    <tr>
                      <th className="text-left px-3 py-2.5 font-semibold text-gray-600 w-8">#</th>
                      <th className="text-left px-3 py-2.5 font-semibold text-gray-600">Nhân viên</th>
                      <th className="text-left px-3 py-2.5 font-semibold text-gray-600">Phòng ban</th>
                      <th className="text-left px-3 py-2.5 font-semibold text-gray-600">Pháp nhân</th>
                      <th className="text-right px-3 py-2.5 font-semibold text-gray-600">Giờ OT</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-50">
                    {data.top_employees.map((p, i) => (
                      <tr key={p.employee_id}>
                        <td className="px-3 py-2 tabular-nums text-gray-500">{i + 1}</td>
                        <td className="px-3 py-2">
                          <p className="font-medium text-gray-900">{p.full_name}</p>
                          <p className="text-[11px] text-gray-500">{p.employee_code}</p>
                        </td>
                        <td className="px-3 py-2 text-gray-700">{p.department || '—'}</td>
                        <td className="px-3 py-2"><EntityChip entity={entityByCode.get(p.legal_entity || NO_LEGAL_ENTITY)} /></td>
                        <td className="px-3 py-2 text-right tabular-nums font-semibold text-gray-900 whitespace-nowrap">{fmtHours(p.hours)}</td>
                      </tr>
                    ))}
                    {data.top_employees.length === 0 && (
                      <tr><td colSpan={5} className="px-3 py-6 text-center text-gray-500">Chưa có giờ tăng ca đã duyệt trong năm {year}{scopeLabel}</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default OvertimeStatsPanel;
