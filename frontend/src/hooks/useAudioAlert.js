import { useCallback, useRef } from 'react'

export function useAudioAlert() {
  const mutedRef = useRef(false)

  const beep = useCallback((type = 'INTRUSION') => {
    if (mutedRef.current) return
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)()
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.type = 'square'
      osc.frequency.value = type === 'INTRUSION' ? 880 : 440
      gain.gain.setValueAtTime(0.1, ctx.currentTime)
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.4)
      osc.start()
      osc.stop(ctx.currentTime + 0.4)
    } catch {}
  }, [])

  const setMuted = useCallback((v) => { mutedRef.current = v }, [])
  return { beep, setMuted, mutedRef }
}
