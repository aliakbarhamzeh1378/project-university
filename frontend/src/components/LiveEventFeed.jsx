import { useState, useEffect } from 'react'
import { X, Video, WifiOff, AlertTriangle, Clock, Car } from 'lucide-react'
import { api, withApiKey } from '../api.js'

const CLASS_LABELS_FA = {
  'کل ناحیه پلاک': 'پلاک خودرو',
  'fire': 'آتش‌سوزی',
  'gun': 'سلاح گرم',
  'person': 'شخص',
}

function translateClass(cls) {
  if (!cls) return null
  return CLASS_LABELS_FA[cls] || cls
}

function EventBadge({ type }) {
  if (type === 'INTRUSION') {
    return (
      <span className="badge-intrusion inline-flex items-center gap-1">
        <AlertTriangle size={11} /> نفوذ به منطقه
      </span>
    )
  }
  return (
    <span className="badge-loitering inline-flex items-center gap-1">
      <Clock size={11} /> توقف غیرمجاز
    </span>
  )
}

function SnapshotModal({ url, onClose }) {
  return (
    <div
      className="fixed inset-0 bg-black/80 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div className="relative max-w-3xl w-full mx-4" onClick={(e) => e.stopPropagation()}>
        <button
          onClick={onClose}
          className="absolute -top-10 left-0 text-gray-400 hover:text-white"
          aria-label="بستن"
        >
          <X size={24} />
        </button>
        <img src={url} alt="تصویر رویداد" className="w-full rounded-xl border border-soc-border" />
      </div>
    </div>
  )
}

function resolveSnapshotUrl(ev) {
  if (ev.snapshot_url) return withApiKey(ev.snapshot_url)
  if (ev.snapshot_path) {
    const name = ev.snapshot_path.split('/').pop()
    if (name) return withApiKey(`/uploads/snapshots/${name}`)
  }
  return null
}

function formatTime(ts) {
  if (!ts) return '-'
  const normalized = ts.endsWith('Z') || ts.includes('+') ? ts : `${ts}Z`
  return new Date(normalized).toLocaleTimeString('fa-IR')
}

function LiveCameraPanel({ nodeId, node, roiPolygon, previewTick }) {
  const [imgSrc, setImgSrc] = useState(null)
  const [hasError, setHasError] = useState(false)

  useEffect(() => {
    setHasError(false)
    setImgSrc(api.getPreviewUrl(nodeId, previewTick))
  }, [nodeId, previewTick])

  const isOnline = node?.status === 'online'
  const svgPoints = (roiPolygon || [])
    .map(([x, y]) => `${(x * 100).toFixed(2)},${(y * 100).toFixed(2)}`)
    .join(' ')

  return (
    <div className="card flex flex-col gap-3 h-[520px]">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-bold text-gray-200 flex items-center gap-2">
          <Video size={16} className="text-blue-400" /> نمای زنده دوربین لبه
        </h2>
        <div className="flex items-center gap-2">
          <span className={isOnline ? 'badge-online' : 'badge-offline'}>
            {isOnline ? 'آنلاین' : 'آفلاین'}
          </span>
          {node && (
            <span className="text-xs text-gray-400">
              {node.fps?.toFixed(1) ?? '0.0'} فریم/ثانیه
            </span>
          )}
        </div>
      </div>

      <div className="relative flex-1 bg-soc-bg border border-soc-border rounded-lg overflow-hidden flex items-center justify-center">
        {imgSrc && !hasError ? (
          <div className="relative w-full h-full flex items-center justify-center">
            <img
              src={imgSrc}
              alt="تصویر زنده گره لبه"
              className="w-full h-full object-contain"
              onLoad={() => setHasError(false)}
              onError={() => setHasError(true)}
            />
            {roiPolygon?.length >= 3 && (
              <svg
                viewBox="0 0 100 100"
                preserveAspectRatio="none"
                className="absolute inset-0 w-full h-full pointer-events-none"
              >
                <polygon
                  points={svgPoints}
                  fill="rgba(59, 130, 246, 0.14)"
                  stroke="#3b82f6"
                  strokeWidth="0.6"
                />
              </svg>
            )}
          </div>
        ) : (
          <div className="text-center text-gray-500 px-6 flex flex-col items-center gap-2">
            <WifiOff size={28} className="text-gray-700" />
            <div className="text-sm">در انتظار دریافت تصویر زنده از {nodeId}...</div>
            <div className="text-xs text-gray-600">
              پس از اجرای گره لبه، تصویر کم‌حجم به صورت خودکار نمایش داده می‌شود.
            </div>
          </div>
        )}
      </div>

      <div className="flex items-center justify-between text-xs text-gray-500">
        <span>شناسه گره: <span dir="ltr" className="font-mono">{nodeId}</span></span>
        <span>
          محدوده ROI:{' '}
          {roiPolygon?.length >= 3 ? `${roiPolygon.length} راس فعال` : 'غیرفعال'}
        </span>
      </div>
    </div>
  )
}

export default function LiveEventFeed({ events, nodeId = 'edge-node-01', node, roiPolygon = [], previewTick }) {
  const [modalUrl, setModalUrl] = useState(null)

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <LiveCameraPanel
        nodeId={nodeId}
        node={node}
        roiPolygon={roiPolygon}
        previewTick={previewTick}
      />

      <div className="card flex flex-col gap-3 h-[520px] overflow-hidden">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-gray-200">
            فید زنده رویدادها
          </h2>
          <span className="text-xs text-gray-500">{events.length} رویداد</span>
        </div>

        <div className="flex-1 overflow-y-auto space-y-2 pl-1">
          {events.length === 0 && (
            <div className="text-center text-gray-600 mt-16 text-sm">
              هنوز رویدادی ثبت نشده است.
            </div>
          )}
          {events.map((ev) => {
            const snapUrl = resolveSnapshotUrl(ev)
            const clsLabel = translateClass(ev.detected_class)
            return (
              <div
                key={ev.id}
                className="flex items-start gap-3 bg-soc-bg border border-soc-border rounded-lg p-3 hover:border-blue-800 transition-colors"
              >
                {snapUrl ? (
                  <img
                    src={snapUrl}
                    alt="تصویر هشدار"
                    className="w-16 h-16 object-cover rounded-lg cursor-pointer border border-soc-border flex-shrink-0"
                    onClick={() => setModalUrl(snapUrl)}
                    onError={(e) => { e.target.style.display = 'none' }}
                  />
                ) : (
                  <div className="w-16 h-16 bg-gray-800 rounded-lg flex items-center justify-center flex-shrink-0 text-gray-600 text-xs">
                    بدون تصویر
                  </div>
                )}

                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <EventBadge type={ev.event_type} />
                    {clsLabel && (
                      <span className="bg-blue-950/70 text-blue-300 border border-blue-800 text-xs px-2 py-0.5 rounded">
                        {clsLabel}
                      </span>
                    )}
                    {ev.plate_text && (
                      <span dir="rtl" className="bg-emerald-950/80 text-emerald-300 border border-emerald-700 text-xs font-bold px-2.5 py-0.5 rounded inline-flex items-center gap-1">
                        <Car size={12} /> {ev.plate_text}
                      </span>
                    )}
                    <span className="text-xs text-gray-400">رهگیری #{ev.track_id}</span>
                    <span className="text-xs text-gray-500">
                      اطمینان {(ev.confidence * 100).toFixed(1)}٪
                    </span>
                  </div>
                  <div className="text-xs text-gray-500 mt-1">
                    {formatTime(ev.timestamp)} | <span dir="ltr" className="font-mono">{ev.node_id}</span>
                  </div>
                  {ev.duration_sec > 0 && (
                    <div className="text-xs text-amber-500 mt-0.5">
                      مدت توقف: {ev.duration_sec.toFixed(1)} ثانیه
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>

        {modalUrl && <SnapshotModal url={modalUrl} onClose={() => setModalUrl(null)} />}
      </div>
    </div>
  )
}
