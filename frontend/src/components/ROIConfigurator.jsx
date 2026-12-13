import { useRef, useState, useEffect, useCallback } from 'react'
import { RefreshCw, CheckCircle2, XCircle } from 'lucide-react'
import { api } from '../api.js'

const GRID_SIZE = 20

function drawGrid(ctx, w, h) {
  ctx.strokeStyle = 'rgba(31, 41, 55, 0.55)'
  ctx.lineWidth = 1
  for (let x = 0; x <= w; x += GRID_SIZE) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke()
  }
  for (let y = 0; y <= h; y += GRID_SIZE) {
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke()
  }
}

function drawPolygon(ctx, points, w, h) {
  if (points.length === 0) return
  ctx.beginPath()
  const [fx, fy] = points[0]
  ctx.moveTo(fx * w, fy * h)
  for (let i = 1; i < points.length; i++) {
    ctx.lineTo(points[i][0] * w, points[i][1] * h)
  }
  ctx.closePath()
  ctx.fillStyle = 'rgba(59,130,246,0.18)'
  ctx.fill()
  ctx.strokeStyle = '#3b82f6'
  ctx.lineWidth = 2.5
  ctx.stroke()

  for (const [px, py] of points) {
    ctx.beginPath()
    ctx.arc(px * w, py * h, 5, 0, Math.PI * 2)
    ctx.fillStyle = '#60a5fa'
    ctx.fill()
    ctx.strokeStyle = '#ffffff'
    ctx.lineWidth = 1.5
    ctx.stroke()
  }
}

export default function ROIConfigurator({ nodeId = 'edge-node-01', previewTick, onSaved }) {
  const canvasRef = useRef(null)
  const bgImageRef = useRef(null)
  const [points, setPoints] = useState([])
  const [threshold, setThreshold] = useState(10)
  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState(null)
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [hasLiveImage, setHasLiveImage] = useState(false)
  const [manualTick, setManualTick] = useState(Date.now())

  const renderCanvas = useCallback(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    const w = canvas.width
    const h = canvas.height
    ctx.clearRect(0, 0, w, h)
    ctx.fillStyle = '#0a0e1a'
    ctx.fillRect(0, 0, w, h)

    if (bgImageRef.current) {
      ctx.drawImage(bgImageRef.current, 0, 0, w, h)
    }

    drawGrid(ctx, w, h)
    drawPolygon(ctx, points, w, h)

    ctx.fillStyle = 'rgba(10, 14, 26, 0.78)'
    ctx.fillRect(w - 310, 8, 302, 24)
    ctx.fillStyle = '#e5e7eb'
    ctx.font = '12px Vazirmatn, Tahoma, sans-serif'
    ctx.textAlign = 'right'
    ctx.fillText(
      points.length < 3
        ? 'برای تعیین محدوده روی تصویر کلیک کنید (حداقل ۳ نقطه)'
        : `${points.length} نقطه انتخاب شده است`,
      w - 14,
      24,
    )
    ctx.textAlign = 'left'
  }, [points])

  useEffect(() => {
    api.getRoi().then(data => {
      if (data?.polygon?.length >= 3) setPoints(data.polygon)
      if (data?.loitering_threshold_sec) setThreshold(data.loitering_threshold_sec)
    }).catch(() => {})
  }, [])

  useEffect(() => {
    const tick = autoRefresh ? (previewTick || manualTick) : manualTick
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => {
      bgImageRef.current = img
      setHasLiveImage(true)
      renderCanvas()
    }
    img.onerror = () => {
      if (!bgImageRef.current) setHasLiveImage(false)
      renderCanvas()
    }
    img.src = api.getPreviewUrl(nodeId, tick)
  }, [nodeId, previewTick, manualTick, autoRefresh, renderCanvas])

  useEffect(() => {
    renderCanvas()
  }, [renderCanvas])

  const handleCanvasClick = useCallback((e) => {
    const canvas = canvasRef.current
    const rect = canvas.getBoundingClientRect()
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height))
    setPoints(prev => [...prev, [+nx.toFixed(4), +ny.toFixed(4)]])
  }, [])

  const handleSave = async () => {
    if (points.length > 0 && points.length < 3) {
      setStatus({ ok: false, text: 'حداقل ۳ نقطه انتخاب کنید (یا محدوده را پاک کنید)' })
      return
    }
    setSaving(true)
    try {
      await api.updateRoi({ polygon: points, loitering_threshold_sec: threshold })
      setStatus({ ok: true, text: 'ذخیره شد و با گره لبه همگام‌سازی شد' })
      onSaved?.()
    } catch {
      setStatus({ ok: false, text: 'خطا در ذخیره - اتصال به سرور را بررسی کنید' })
    } finally {
      setSaving(false)
      setTimeout(() => setStatus(null), 4000)
    }
  }

  return (
    <div className="card flex flex-col gap-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <h2 className="text-sm font-bold text-gray-200">
            تنظیم محدوده ممنوعه (ROI)
          </h2>
          <p className="text-xs text-gray-400 mt-1">
            مستقیماً روی تصویر زنده دوربین کلیک کنید تا چندضلعی محدوده ممنوعه رسم شود. تغییرات بدون نیاز به راه‌اندازی مجدد روی گره لبه اعمال می‌شوند.
          </p>
        </div>

        <div className="flex items-center gap-3 text-xs">
          <span className={hasLiveImage ? 'badge-online' : 'badge-offline'}>
            {hasLiveImage ? 'تصویر زنده فعال' : 'شبکه پیش‌فرض'}
          </span>
          <label className="flex items-center gap-1.5 text-gray-400 cursor-pointer">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="rounded border-soc-border bg-soc-bg"
            />
            بروزرسانی خودکار تصویر
          </label>
          <button
            onClick={() => setManualTick(Date.now())}
            className="btn-secondary text-xs flex items-center gap-1.5 px-2.5 py-1.5"
          >
            <RefreshCw size={12} /> بروزرسانی تصویر
          </button>
        </div>
      </div>

      <canvas
        ref={canvasRef}
        width={640}
        height={360}
        className="w-full max-w-4xl rounded-lg border border-soc-border cursor-crosshair"
        onClick={handleCanvasClick}
      />

      <div className="flex items-center gap-4 flex-wrap">
        <label className="text-xs text-gray-300 flex items-center gap-2">
          آستانه توقف غیرمجاز (ثانیه):
          <input
            type="number"
            min={1}
            max={300}
            value={threshold}
            onChange={e => setThreshold(Number(e.target.value))}
            className="w-20 bg-soc-bg border border-soc-border rounded px-2 py-1 text-white text-sm"
          />
        </label>
        <button
          onClick={() => setPoints(prev => prev.slice(0, -1))}
          disabled={points.length === 0}
          className="btn-secondary text-sm disabled:opacity-40"
        >
          حذف آخرین نقطه
        </button>
        <button
          onClick={() => setPoints([])}
          className="btn-secondary text-sm"
        >
          پاک کردن محدوده
        </button>
        <button
          onClick={handleSave}
          disabled={saving}
          className="btn-primary text-sm"
        >
          {saving ? 'در حال ذخیره...' : 'ذخیره و همگام‌سازی با لبه'}
        </button>
      </div>

      {status && (
        <div className={`text-sm flex items-center gap-1.5 ${status.ok ? 'text-emerald-400' : 'text-red-400'}`}>
          {status.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
          <span>{status.text}</span>
        </div>
      )}

      <div dir="ltr" className="text-xs text-gray-600 font-mono text-left">
        Points: {points.map(([x, y]) => `(${x.toFixed(2)},${y.toFixed(2)})`).join(' -> ')}
      </div>
    </div>
  )
}
