// Record from the mic and hand back a 16 kHz mono WAV (what Sarvam speech-to-text expects).
export async function startRecording(maxMs = 30000) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  const rec = new MediaRecorder(stream)
  const chunks = []
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
  const done = new Promise((resolve) => { rec.onstop = () => resolve() })
  rec.start()
  const timer = setTimeout(() => rec.state === 'recording' && rec.stop(), maxMs)
  return {
    async stop() {
      clearTimeout(timer)
      if (rec.state === 'recording') rec.stop()
      await done
      stream.getTracks().forEach((t) => t.stop())
      return toWav(new Blob(chunks, { type: rec.mimeType }))
    },
    cancel() { clearTimeout(timer); if (rec.state === 'recording') rec.stop(); stream.getTracks().forEach((t) => t.stop()) },
  }
}

async function toWav(blob, rate = 16000) {
  const ctx = new AudioContext()
  const audio = await ctx.decodeAudioData(await blob.arrayBuffer())
  ctx.close()
  const off = new OfflineAudioContext(1, Math.ceil(audio.duration * rate), rate)
  const src = off.createBufferSource()
  src.buffer = audio
  src.connect(off.destination)
  src.start()
  const pcm = (await off.startRendering()).getChannelData(0)
  const buf = new ArrayBuffer(44 + pcm.length * 2)
  const v = new DataView(buf)
  const str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)))
  str(0, 'RIFF'); v.setUint32(4, 36 + pcm.length * 2, true); str(8, 'WAVE'); str(12, 'fmt ')
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true)
  v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data')
  v.setUint32(40, pcm.length * 2, true)
  for (let i = 0; i < pcm.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, pcm[i])) * 0x7fff, true)
  return new Blob([buf], { type: 'audio/wav' })
}
