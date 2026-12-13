"use client"
import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

type SemanticResult = {
  response: string
  chunks: any[]
}

type CustomResult = {
  response: string
  chunks: any[]
  redacted_summary: string[]
}

export default function Playground() {
  const [mode, setMode]                 = useState<'semantic' | 'custom'>('semantic')
  const [query, setQuery]               = useState('')
  const [loading, setLoading]           = useState(false)
  const [semanticData, setSemanticData] = useState<SemanticResult | null>(null)
  const [customData, setCustomData]     = useState<CustomResult | null>(null)

  const handleChat = async () => {
    if (!query.trim()) return
    setLoading(true)
    try {
      if (mode === 'semantic') {
        const res = await fetch('http://localhost:8002/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: '123', message: query })
        })
        const data = await res.json()
        setSemanticData({ response: data.response || 'No response', chunks: data.chunks || [] })
      } else {
        const res = await fetch('http://localhost:8002/api/chat/custom', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: '123', message: query })
        })
        const data = await res.json()
        setCustomData({
          response: data.response || 'No response',
          chunks: data.chunks || [],
          redacted_summary: data.redacted_summary || []
        })
      }
    } catch {
      if (mode === 'semantic')
        setSemanticData({ response: 'Failed to connect to backend.', chunks: [] })
      else
        setCustomData({ response: 'Failed to connect to backend.', chunks: [], redacted_summary: [] })
    }
    setLoading(false)
  }

  // PDF Download Handler
  const handleDownloadPDF = async () => {
    const element = document.getElementById('pdf-content')
    if (element) {
      // Temporarily remove scroll constraints to capture the full table
      const originalMaxHeight = element.style.maxHeight
      const originalOverflow = element.style.overflowY
      const originalBackground = element.style.backgroundColor
      const originalPadding = element.style.padding

      element.style.maxHeight = 'none'
      element.style.overflowY = 'visible'
      element.style.backgroundColor = '#111827' // Force dark background directly on the DOM element!
      element.style.padding = '20px' // Add padding for the PDF edges

      // Dynamic import to prevent Next.js server-side rendering errors with window object
      const html2pdfModule = (await import('html2pdf.js')) as any
      const html2pdf = html2pdfModule.default || html2pdfModule
      const opt = {
        margin:       0.5,
        filename:     'custom_rag_report.pdf',
        image:        { type: 'jpeg', quality: 0.98 },
        html2canvas:  { scale: 2, useCORS: true }, 
        jsPDF:        { unit: 'in', format: 'letter', orientation: 'landscape' }
      };
      
      await html2pdf().set(opt).from(element).save()

      // Restore original styling
      element.style.maxHeight = originalMaxHeight
      element.style.overflowY = originalOverflow
      element.style.backgroundColor = originalBackground
      element.style.padding = originalPadding
    }
  }

  // ── Helper: render retrieved chunks as compact expandable cards ──
  const renderChunkTable = (chunks: any[], isSanitised = false) => {
    if (!chunks || chunks.length === 0) return (
      <p style={{ color: 'var(--text-muted)', fontStyle: 'italic', fontSize: '0.85rem' }}>
        No chunks retrieved.
      </p>
    )
    return (
      <div style={{ maxHeight: '220px', overflowY: 'auto', marginTop: '0.75rem' }}>
        {chunks.map((chunk: any, i: number) => {
          const json  = isSanitised ? chunk.sanitised_json : chunk.content_json
          const score = typeof chunk.similarity === 'number'
            ? chunk.similarity.toFixed(4)
            : '—'
          return (
            <div key={chunk.chunk_id || i} style={{
              marginBottom: '0.6rem',
              padding: '0.6rem 0.75rem',
              background: 'rgba(0,0,0,0.2)',
              borderRadius: '8px',
              fontSize: '0.78rem',
              lineHeight: '1.5'
            }}>
              {/* Chunk header */} 
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.3rem' }}>                                          
                    <span style={{ fontWeight: 700, color: isSanitised ? '#a78bfa' : '#60a5fa' }}>                                                    
                      Chunk {i + 1} · {chunk.content_type}                                                                                            
                      {chunk.source && <span style={{ color: '#fff', marginLeft: '0.5rem' }}>📄 {chunk.source}</span>}                                
                    </span>                                                                                                                           
                    <span style={{ color: 'var(--text-muted)' }}>sim: {score}</span>                                                                  
                  </div>  

              {/* JSON fields */}
              {json && typeof json === 'object'
                ? Object.entries(json).map(([k, v]) => (
                    <div key={k} style={{ display: 'flex', gap: '0.5rem' }}>
                      <span style={{ color: 'var(--text-muted)', minWidth: '100px', flexShrink: 0 }}>{k}:</span>
                      <span style={{
                        color: String(v) === '[REDACTED]' ? '#f87171' : 'var(--text)',
                        fontWeight: String(v) === '[REDACTED]' ? 700 : 400
                      }}>
                        {String(v)}
                      </span>
                    </div>
                  ))
                : <span>{String(json)}</span>
              }

              {/* Per-chunk redaction badges */}
              {isSanitised && chunk.redacted_fields && chunk.redacted_fields.length > 0 && (
                <div style={{ marginTop: '0.3rem' }}>
                  {chunk.redacted_fields.map((f: string) => (
                    <span key={f} className="redaction-badge">🔒 {f}</span>
                  ))}
                </div>
              )}
            </div>
          )
        })}
      </div>
    )
  }

  return (
    <div className="glass-panel" style={{ display: 'flex', flexDirection: 'column' }}>
      <h2 style={{ marginBottom: '0.25rem' }}>Chat Playground</h2>
      <p style={{ color: 'var(--text-muted)', marginBottom: '1.25rem' }}>
        Ask questions about your tabular data using two independent search pipelines.
      </p>

      {/* ── Mode Toggle Pill ── */}
      <div className="mode-toggle">
        <button
          id="btn-mode-semantic"
          className={`mode-btn-semantic${mode === 'semantic' ? ' active' : ''}`}
          onClick={() => setMode('semantic')}
        >
          ⚡ Semantic Search
        </button>
        <button
          id="btn-mode-custom"
          className={`mode-btn-custom${mode === 'custom' ? ' active' : ''}`}
          onClick={() => setMode('custom')}
        >
          🛡️ Custom RAG
        </button>
      </div>

      {/* ── Active mode description ── */}
      <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '1.25rem', fontStyle: 'italic' }}>
        {mode === 'semantic'
          ? 'pgvector cosine similarity → Llama-3.2-3B direct answer'
          : 'numpy hand-coded cosine → Qwen Guard LLM redacts PII → Llama-3.2-3B synthesises'}
      </p>

      {/* ── Dual Result Panels ── */}
      <div className="results-grid">

        {/* 🔵 Semantic Panel */}
        <div className="result-panel-semantic">
          <div className="panel-label">⚡ Semantic Results</div>
          {semanticData ? (
            <>
              <div style={{
                whiteSpace: 'pre-wrap', lineHeight: '1.7', fontSize: '0.9rem',
                maxHeight: '260px', overflowY: 'auto', marginBottom: '0.75rem'
              }}>
                {semanticData.response}
              </div>
              <div style={{ fontSize: '0.75rem', color: '#60a5fa', fontWeight: 600, marginBottom: '0.25rem' }}>
                Retrieved Chunks ({semanticData.chunks.length})
              </div>
              {renderChunkTable(semanticData.chunks, false)}
            </>
          ) : (
            <div style={{
              color: 'var(--text-muted)', fontStyle: 'italic',
              fontSize: '0.85rem', marginTop: '2rem', textAlign: 'center'
            }}>
              Run a Semantic Search query to see results here.
            </div>
          )}
        </div>

        {/* 🟣 Custom RAG Panel */}
        <div className="result-panel-custom">
          <div className="panel-label">🛡️ Custom RAG Results</div>
          {customData ? (
            <>
              {/* Global redaction summary */}
              {customData.redacted_summary.length > 0 && (
                <div style={{ marginBottom: '0.75rem' }}>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginRight: '0.5rem' }}>
                    Fields redacted:
                  </span>
                  {customData.redacted_summary.map((f: string) => (
                    <span key={f} className="redaction-badge">🔒 {f}</span>
                  ))}
                </div>
              )}
              
              {/* Markdown Response with PDF Wrapper */}
              <div 
                id="pdf-content" 
                className="markdown-body"
                style={{
                  lineHeight: '1.7', fontSize: '0.9rem',
                  maxHeight: '260px', overflowY: 'auto', marginBottom: '0.75rem',
                  backgroundColor: 'transparent', padding: '0.5rem'
                }}
              >
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {customData.response}
                </ReactMarkdown>
              </div>

              {/* PDF Download Button */}
              <button
                onClick={handleDownloadPDF}
                style={{
                  background: 'rgba(167, 139, 250, 0.2)',
                  color: '#a78bfa',
                  border: '1px solid rgba(167, 139, 250, 0.4)',
                  borderRadius: '6px',
                  padding: '0.4rem 0.8rem',
                  fontSize: '0.75rem',
                  fontWeight: 600,
                  cursor: 'pointer',
                  marginBottom: '1rem',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.4rem'
                }}
              >
                📥 Download Response as PDF
              </button>

              <div style={{ fontSize: '0.75rem', color: '#a78bfa', fontWeight: 600, marginBottom: '0.25rem' }}>
                Sanitised Chunks ({customData.chunks.length})
              </div>
              {renderChunkTable(customData.chunks, true)}
            </>
          ) : (
            <div style={{
              color: 'var(--text-muted)', fontStyle: 'italic',
              fontSize: '0.85rem', marginTop: '2rem', textAlign: 'center'
            }}>
              Run a Custom RAG query to see sanitised results here.
            </div>
          )}
        </div>

      </div>

      {/* ── Query Input Row ── */}
      <div style={{ display: 'flex', gap: '1rem', marginTop: 'auto', paddingTop: '1rem' }}>
        <input
          id="chat-query-input"
          type="text"
          placeholder={mode === 'semantic'
            ? 'Ask a question (Semantic Search)...'
            : 'Ask a question (Custom RAG — PII will be redacted)...'}
          value={query}
          onChange={e => setQuery(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && !loading && handleChat()}
        />
        <button
          id="chat-send-btn"
          onClick={handleChat}
          disabled={loading}
          style={{
            whiteSpace: 'nowrap',
            background: loading
              ? undefined
              : mode === 'semantic'
                ? 'linear-gradient(135deg, #3b82f6, #1d4ed8)'
                : 'linear-gradient(135deg, #7c3aed, #4f46e5)',
            boxShadow: loading
              ? 'none'
              : mode === 'semantic'
                ? '0 4px 14px rgba(59,130,246,0.45)'
                : '0 4px 14px rgba(124,58,237,0.45)',
          }}
        >
          {loading ? 'Thinking...' : 'Send'}
        </button>
      </div>
    </div>
  )
}