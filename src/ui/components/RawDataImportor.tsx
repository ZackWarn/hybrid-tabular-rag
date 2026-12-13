"use client"
import { useState } from 'react'

const API_BASE = 'http://localhost:8002/api/ingest'

export default function RawDataImporter({ onImported }: { onImported?: () => void }) {
  const [rawText, setRawText] = useState('')
  const [sourceName, setSourceName] = useState('')
  const [status, setStatus] = useState<'idle' | 'loading' | 'success' | 'error'>('idle')
  const [message, setMessage] = useState('')

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!rawText.trim()) {
      setStatus('error')
      setMessage('Please paste some raw text to import.')
      return
    }

    setStatus('loading')
    setMessage('')

    const formData = new FormData()
    if (rawText.trim()) {
      formData.append('raw_text', rawText.trim())
    }
    if (sourceName.trim()) {
      formData.append('source_name', sourceName.trim())
    }

    try {
      const res = await fetch(`${API_BASE}/upload-raw`, {
        method: 'POST',
        body: formData,
      })
      const data = await res.json()
      if (!res.ok) {
        throw new Error(data.detail || 'Import failed')
      }
      setStatus('success')
      setMessage(data.message)
      // Reset form
      setRawText('')
      setSourceName('')
      onImported?.()
    } catch (err: any) {
      setStatus('error')
      setMessage(err.message || 'Unknown error occurred.')
    }
  }

  const statusColor: Record<string, string> = {
    idle: 'transparent',
    loading: '#fbbf24',
    success: '#4ade80',
    error: '#f87171',
  }

  return (
    <div className="glass-panel" style={{ marginTop: '2rem' }}>
      <h2>Raw Data Importer</h2>
      <p style={{ color: 'var(--text-muted)' }}>
        Paste raw structured JSON or XML data directly below.
      </p>

      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginTop: '1.5rem' }}>

        {/* Raw text textarea */}
        <div>
          <label style={{ display: 'block', marginBottom: '0.4rem', fontWeight: 600 }}>
            Paste Raw JSON / XML
          </label>
          <textarea
            value={rawText}
            onChange={e => setRawText(e.target.value)}
            placeholder={'[\n  { "id": 1, "name": "Alice" },\n  { "id": 2, "name": "Bob" }\n]'}
            rows={8}
            style={{
              width: '100%',
              background: 'var(--surface)',
              color: 'var(--text)',
              border: '1px solid var(--border)',
              borderRadius: '8px',
              padding: '0.75rem',
              fontFamily: 'monospace',
              fontSize: '0.85rem',
              resize: 'vertical',
              boxSizing: 'border-box',
            }}
          />
        </div>

        {/* Source name */}
        <div>
          <label style={{ display: 'block', marginBottom: '0.4rem', fontWeight: 600 }}>
            Source Name{' '}
            <span style={{ fontWeight: 400, color: 'var(--text-muted)' }}>
              (optional)
            </span>
          </label>
          <input
            type="text"
            value={sourceName}
            onChange={e => setSourceName(e.target.value)}
            placeholder="e.g. Employee_API_Export"
            style={{
              width: '100%',
              background: 'var(--surface)',
              color: 'var(--text)',
              border: '1px solid var(--border)',
              borderRadius: '8px',
              padding: '0.6rem 0.75rem',
              boxSizing: 'border-box',
            }}
          />
        </div>

        {/* Status message */}
        {status !== 'idle' && (
          <p style={{ color: statusColor[status], margin: 0, fontWeight: 600 }}>
            {status === 'loading'
              ? '⏳ Processing...'
              : status === 'success'
              ? `✅ ${message}`
              : `❌ ${message}`}
          </p>
        )}

        {/* Submit button */}
        <button
          type="submit"
          disabled={status === 'loading'}
          style={{
            background: status === 'loading' ? 'var(--border)' : 'var(--accent)',
            color: '#fff',
            border: 'none',
            borderRadius: '8px',
            padding: '0.75rem 1.5rem',
            fontWeight: 700,
            cursor: status === 'loading' ? 'not-allowed' : 'pointer',
            transition: 'background 0.2s',
            alignSelf: 'flex-start',
          }}
        >
          {status === 'loading' ? 'Importing...' : 'Import Data'}
        </button>
      </form>
    </div>
  )
}