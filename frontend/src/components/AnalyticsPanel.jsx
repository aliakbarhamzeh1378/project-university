import { useState, useEffect } from 'react'
import { AlertTriangle, Clock } from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
  ResponsiveContainer,
} from 'recharts'
import { api } from '../api.js'

const CLASS_LABELS_FA = {
  'کل ناحیه پلاک': 'پلاک خودرو',
  'fire': 'آتش‌سوزی',
  'gun': 'سلاح گرم',
  'person': 'شخص',
}

function translateClass(cls) {
  if (!cls) return 'شخص'
  return CLASS_LABELS_FA[cls] || cls
}

function EventTable({ events }) {
  const [search, setSearch] = useState('')
  const [typeFilter, setTypeFilter] = useState('')

  const filtered = events.filter(e =>
    (!typeFilter || e.event_type === typeFilter) &&
    (!search || JSON.stringify(e).toLowerCase().includes(search.toLowerCase()))
  )

  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-3 flex-wrap">
        <input
          placeholder="جستجو در رویدادها و پلاک‌ها..."
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="bg-soc-bg border border-soc-border rounded px-3 py-1.5 text-sm text-white w-60"
        />
        <select
          value={typeFilter}
          onChange={e => setTypeFilter(e.target.value)}
          className="bg-soc-bg border border-soc-border rounded px-3 py-1.5 text-sm text-white"
        >
          <option value="">همه انواع رویداد</option>
          <option value="INTRUSION">نفوذ به منطقه</option>
          <option value="LOITERING">توقف غیرمجاز</option>
        </select>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-gray-400 border-b border-soc-border">
              <th className="text-right pb-2 pl-4">شناسه</th>
              <th className="text-right pb-2 pl-4">نوع رویداد</th>
              <th className="text-right pb-2 pl-4">شیء / پلاک</th>
              <th className="text-right pb-2 pl-4">رهگیری</th>
              <th className="text-right pb-2 pl-4">گره</th>
              <th className="text-right pb-2 pl-4">اطمینان</th>
              <th className="text-right pb-2 pl-4">توقف (ثانیه)</th>
              <th className="text-right pb-2">زمان ثبت</th>
            </tr>
          </thead>
          <tbody>
            {filtered.slice(0, 100).map(ev => (
              <tr key={ev.id} className="border-b border-soc-border/40 hover:bg-soc-card/60">
                <td className="py-2 pl-4 text-gray-500">#{ev.id}</td>
                <td className="py-2 pl-4">
                  {ev.event_type === 'INTRUSION' ? (
                    <span className="text-red-400 inline-flex items-center gap-1">
                      <AlertTriangle size={12} /> نفوذ به منطقه
                    </span>
                  ) : (
                    <span className="text-amber-400 inline-flex items-center gap-1">
                      <Clock size={12} /> توقف غیرمجاز
                    </span>
                  )}
                </td>
                <td className="py-2 pl-4">
                  <span className="text-gray-200">{translateClass(ev.detected_class)}</span>
                  {ev.plate_text && (
                    <span dir="rtl" className="mr-2 text-emerald-400 font-bold">
                      [{ev.plate_text}]
                    </span>
                  )}
                </td>
                <td className="py-2 pl-4 text-blue-300">#{ev.track_id}</td>
                <td dir="ltr" className="py-2 pl-4 text-gray-400 font-mono text-right">{ev.node_id}</td>
                <td className="py-2 pl-4">{(ev.confidence * 100).toFixed(1)}٪</td>
                <td className="py-2 pl-4">{ev.duration_sec?.toFixed(1) ?? '-'}</td>
                <td className="py-2 text-gray-400">
                  {new Date(ev.timestamp.endsWith('Z') || ev.timestamp.includes('+') ? ev.timestamp : ev.timestamp + 'Z').toLocaleString('fa-IR')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {filtered.length === 0 && (
          <div className="text-center text-gray-600 py-8 text-sm">رویداد مطابقی یافت نشد</div>
        )}
      </div>
    </div>
  )
}

export default function AnalyticsPanel({ stats }) {
  const [events, setEvents] = useState([])

  useEffect(() => {
    api.getEvents({ limit: 200 }).then(setEvents).catch(() => {})
  }, [stats])

  const hourlyData = Array.from({ length: 24 }, (_, h) => {
    const found = stats?.hourly?.find(x => x.hour === h)
    return {
      hour: `${String(h).padStart(2, '0')}:00`,
      intrusion: found?.intrusion ?? 0,
      loitering: found?.loitering ?? 0,
    }
  })

  return (
    <div className="flex flex-col gap-6">
      <div className="card">
        <h2 className="text-sm font-bold text-gray-200 mb-4">
          نمودار ساعتی رویدادها (امروز)
        </h2>
        <div dir="ltr">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={hourlyData} margin={{ top: 0, right: 10, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
              <XAxis dataKey="hour" tick={{ fontSize: 10, fill: '#6b7280' }} />
              <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} />
              <Tooltip
                contentStyle={{ background: '#111827', border: '1px solid #1f2937', fontSize: 12, direction: 'rtl' }}
                labelStyle={{ color: '#9ca3af' }}
              />
              <Legend wrapperStyle={{ fontSize: 12, color: '#9ca3af' }} />
              <Bar dataKey="intrusion" fill="#ef4444" name="نفوذ" radius={[2, 2, 0, 0]} />
              <Bar dataKey="loitering" fill="#f59e0b" name="توقف غیرمجاز" radius={[2, 2, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="card">
        <h2 className="text-sm font-bold text-gray-200 mb-4">
          تاریخچه رویدادها
        </h2>
        <EventTable events={events} />
      </div>
    </div>
  )
}
