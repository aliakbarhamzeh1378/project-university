import { useState, useEffect, useCallback } from 'react'
import { Shield } from 'lucide-react'
import KPICards from './components/KPICards.jsx'
import LiveEventFeed from './components/LiveEventFeed.jsx'
import ROIConfigurator from './components/ROIConfigurator.jsx'
import AnalyticsPanel from './components/AnalyticsPanel.jsx'
import { useWebSocket } from './hooks/useWebSocket.js'
import { useAudioAlert } from './hooks/useAudioAlert.js'
import { api } from './api.js'

const TABS = ['نمای زنده و هشدارها', 'تنظیم محدوده (ROI)', 'تحلیل و تاریخچه']

export default function App() {
  const [activeTab, setActiveTab] = useState(0)
  const [stats, setStats] = useState(null)
  const [nodes, setNodes] = useState([])
  const [events, setEvents] = useState([])
  const [roiPolygon, setRoiPolygon] = useState([])
  const [previewTick, setPreviewTick] = useState(Date.now())
  const [muted, setMuted] = useState(false)
  const [selectedNodeId, setSelectedNodeId] = useState(null)

  const { beep, setMuted: setAudioMuted } = useAudioAlert()

  // All node ids seen so far (from heartbeats + existing events), so the
  // dashboard works with more than one edge node.
  const nodeOptions = (() => {
    const ids = new Set()
    nodes.forEach((n) => n?.node_id && ids.add(n.node_id))
    events.forEach((e) => e?.node_id && ids.add(e.node_id))
    return [...ids]
  })()

  const activeNodeId =
    selectedNodeId || nodes?.[0]?.node_id || events?.[0]?.node_id || 'edge-node-01'
  const activeNode = nodes.find((n) => n.node_id === activeNodeId) || null
  const isLive = activeNode?.status === 'online'

  const refreshData = useCallback(() => {
    api.getStats().then(setStats).catch(() => {})
    api.getNodes().then(setNodes).catch(() => {})
    api.getEvents({ limit: 50 }).then(setEvents).catch(() => {})
    api.getRoi().then(d => {
      if (Array.isArray(d?.polygon)) setRoiPolygon(d.polygon)
    }).catch(() => {})
  }, [])

  useEffect(() => {
    refreshData()
    const interval = setInterval(refreshData, 30_000)
    return () => clearInterval(interval)
  }, [refreshData])

  const handleWsMessage = useCallback((msg) => {
    if (msg.type === 'new_event') {
      const ev = msg.data
      setEvents(prev => [ev, ...prev].slice(0, 200))
      beep(ev.event_type)
      api.getStats().then(setStats).catch(() => {})
    } else if (msg.type === 'heartbeat') {
      setNodes(prev => {
        const existing = prev.find(n => n.node_id === msg.data.node_id)
        if (existing) {
          return prev.map(n => n.node_id === msg.data.node_id ? { ...n, ...msg.data } : n)
        }
        return [msg.data, ...prev]
      })
    } else if (msg.type === 'preview_updated') {
      setPreviewTick(Date.now())
    } else if (msg.type === 'roi_updated') {
      if (Array.isArray(msg.data?.polygon)) {
        setRoiPolygon(msg.data.polygon)
      }
    }
  }, [beep])

  useWebSocket(handleWsMessage)

  const handleToggleMute = () => {
    const next = !muted
    setMuted(next)
    setAudioMuted(next)
  }

  return (
    <div dir="rtl" className="min-h-screen bg-soc-bg text-right">
      <header className="border-b border-soc-border bg-soc-card px-6 py-4">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-blue-600 flex items-center justify-center text-white">
              <Shield size={18} />
            </div>
            <div>
              <h1 className="text-white font-bold text-sm">
                سامانه پایش تصویری لبه
              </h1>
              <p className="text-gray-400 text-xs">مرکز کنترل و تشخیص خودکار رویداد</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            {nodeOptions.length > 1 && (
              <select
                value={activeNodeId}
                onChange={(e) => setSelectedNodeId(e.target.value)}
                className="bg-soc-bg border border-soc-border text-gray-300 text-xs rounded-lg px-2 py-1.5 focus:outline-none focus:border-blue-500"
                aria-label="انتخاب گره لبه"
              >
                {nodeOptions.map((id) => (
                  <option key={id} value={id}>{id}</option>
                ))}
              </select>
            )}
            <div
              className={`flex items-center gap-2 text-xs font-semibold ${
                isLive ? 'text-emerald-400' : 'text-gray-500'
              }`}
              title={isLive ? 'گره لبه آنلاین است' : 'گره لبه آفلاین یا متصل نشده'}
            >
              <span
                className={`w-2 h-2 rounded-full inline-block ${
                  isLive ? 'bg-emerald-400 animate-pulse' : 'bg-gray-600'
                }`}
              />
              {isLive ? 'زنده' : 'آفلاین'}
            </div>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-6 space-y-6">
        <KPICards
          stats={stats}
          nodes={nodes}
          muted={muted}
          onToggleMute={handleToggleMute}
        />

        <div className="flex gap-2 border-b border-soc-border">
          {TABS.map((tab, i) => (
            <button
              key={tab}
              onClick={() => setActiveTab(i)}
              className={`px-4 py-2 text-sm font-medium transition-colors ${
                activeTab === i
                  ? 'text-white border-b-2 border-blue-500'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        {activeTab === 0 && (
          <LiveEventFeed
            events={events.filter((ev) => !ev.node_id || ev.node_id === activeNodeId)}
            nodeId={activeNodeId}
            node={activeNode}
            roiPolygon={roiPolygon}
            previewTick={previewTick}
          />
        )}
        {activeTab === 1 && (
          <ROIConfigurator
            nodeId={activeNodeId}
            previewTick={previewTick}
            onSaved={refreshData}
          />
        )}
        {activeTab === 2 && <AnalyticsPanel stats={stats} />}
      </main>

      <footer className="border-t border-soc-border mt-12 py-4 text-center text-xs text-gray-600">
        سامانه پایش تصویری لبه | پروژه کارشناسی ۱۴۰۵
      </footer>
    </div>
  )
}
