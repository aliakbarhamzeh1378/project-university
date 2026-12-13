import { Shield, Cpu, Wifi, WifiOff, Zap, Bell, Volume2, VolumeX } from 'lucide-react'

export default function KPICards({ stats, nodes, muted, onToggleMute }) {
  const node = nodes?.[0]
  const isOnline = node?.status === 'online'

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <div className="card flex flex-col gap-2">
        <div className="flex items-center gap-2 text-gray-400 text-xs font-semibold">
          <Shield size={14} className="text-blue-400" /> رویدادهای امروز
        </div>
        <div className="text-3xl font-bold text-white">{stats?.total_today ?? '-'}</div>
        <div className="flex gap-3 text-xs mt-1">
          <span className="flex items-center gap-1.5 text-red-400">
            <span className="w-2 h-2 rounded-full bg-red-500 inline-block" />
            {stats?.intrusion_count ?? 0} نفوذ
          </span>
          <span className="flex items-center gap-1.5 text-amber-400">
            <span className="w-2 h-2 rounded-full bg-amber-500 inline-block" />
            {stats?.loitering_count ?? 0} توقف غیرمجاز
          </span>
        </div>
      </div>

      <div className="card flex flex-col gap-2">
        <div className="flex items-center gap-2 text-gray-400 text-xs font-semibold">
          {isOnline
            ? <Wifi size={14} className="text-emerald-400" />
            : <WifiOff size={14} className="text-gray-500" />}
          وضعیت گره لبه
        </div>
        <div className="flex items-center gap-2">
          <span className={`text-sm font-bold ${isOnline ? 'text-emerald-400' : 'text-gray-500'}`}>
            {isOnline ? 'آنلاین' : 'آفلاین'}
          </span>
          <span dir="ltr" className="text-xs text-gray-500 font-mono">{node?.node_id ?? 'نامشخص'}</span>
        </div>
        {node && (
          <div className="text-xs text-gray-400 flex flex-col gap-0.5">
            <div className="flex items-center gap-2">
              <Cpu size={11} />
              <span>پردازنده {node.cpu_percent.toFixed(0)}٪</span>
              <span>حافظه {node.ram_percent.toFixed(0)}٪</span>
            </div>
            <div>
              {node.fps.toFixed(1)} فریم/ثانیه | مدل{' '}
              <span dir="ltr" className="font-mono text-blue-300">.{node.model_format}</span>
            </div>
          </div>
        )}
      </div>

      <div className="card flex flex-col gap-2">
        <div className="flex items-center gap-2 text-gray-400 text-xs font-semibold">
          <Zap size={14} className="text-yellow-400" /> صرفه‌جویی پهنای باند
        </div>
        <div className="text-3xl font-bold text-yellow-300">
          {stats?.bandwidth_saved_mb != null ? stats.bandwidth_saved_mb.toFixed(2) : '-'}
          <span className="text-sm text-gray-400 mr-1.5">مگابایت</span>
        </div>
        <div className="text-xs text-gray-500">نسبت به ارسال مداوم ویدیوی 720p</div>
      </div>

      <div className="card flex flex-col gap-2">
        <div className="flex items-center gap-2 text-gray-400 text-xs font-semibold">
          <Bell size={14} className="text-blue-400" /> هشدار صوتی
        </div>
        <button
          onClick={onToggleMute}
          className={`mt-1 px-4 py-2 rounded-lg font-semibold text-sm transition-colors flex items-center justify-center gap-2 ${
            muted
              ? 'bg-gray-800 text-gray-400 hover:bg-gray-700'
              : 'bg-blue-700 text-white hover:bg-blue-600'
          }`}
        >
          {muted ? <VolumeX size={16} /> : <Volume2 size={16} />}
          {muted ? 'بی‌صدا' : 'فعال'}
        </button>
        <div className="text-xs text-gray-500">
          {muted ? 'برای فعال‌سازی هشدار کلیک کنید' : 'برای قطع صدا کلیک کنید'}
        </div>
      </div>
    </div>
  )
}
