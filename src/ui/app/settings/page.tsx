"use client"
import Link from 'next/link'
import Inspector from '../../components/Inspector'
import { useChat } from '../ChatContext'

export default function SettingsPage() {
  const { activeMode: mode, setActiveMode: setMode, isAnyLoading: isThinking } = useChat()

  const handleModeChange = (newMode: 'semantic' | 'custom') => {
    if (isThinking) {
      alert("Cannot change search pipeline mode while a chat query is actively computing. Please wait a moment!")
      return
    }
    setMode(newMode)
  }

  return (
    <main style={{ padding: '2rem 3rem', maxWidth: '1400px', margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem' }}>
        <h1 style={{ background: 'linear-gradient(to right, #60a5fa, #a78bfa)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent', fontSize: '2rem', margin: 0 }}>Settings</h1>
        <Link href="/" style={{ color: 'var(--text-muted)', fontSize: '0.85rem', textDecoration: 'none', padding: '6px 14px', borderRadius: '8px', border: '1px solid var(--border)' }}>← Back to Chat</Link>
      </div>

      {/* Mode Selector */}
      <div className="glass-panel" style={{ marginBottom: '2rem', position: 'relative' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <h2 style={{ marginBottom: '0.5rem' }}>Search Pipeline Mode</h2>
            <p style={{ color: 'var(--text-muted)', marginBottom: '1.25rem', fontSize: '0.9rem' }}>Choose which RAG pipeline the chat uses for answering questions.</p>
          </div>
          {isThinking && (
            <span style={{ padding: '4px 12px', borderRadius: '20px', background: 'rgba(245,158,11,0.15)', border: '1px solid rgba(245,158,11,0.4)', color: '#fbbf24', fontSize: '0.75rem', fontWeight: 700 }}>
              ⏳ Mode Locked (Query in progress)
            </span>
          )}
        </div>

        <div style={{ display: 'flex', gap: '1rem', opacity: isThinking ? 0.6 : 1, transition: 'opacity 0.2s' }}>
          <div onClick={() => handleModeChange('semantic')} style={{
            flex: 1, padding: '1.25rem', borderRadius: '12px', cursor: isThinking ? 'not-allowed' : 'pointer',
            border: mode === 'semantic' ? '2px solid #3b82f6' : '1px solid var(--border)',
            background: mode === 'semantic' ? 'rgba(59,130,246,0.08)' : 'transparent', transition: 'all 0.2s'
          }}>
            <div style={{ fontSize: '1.3rem', marginBottom: '0.5rem' }}>⚡</div>
            <div style={{ fontWeight: 700, fontSize: '1rem', marginBottom: '0.3rem', color: mode === 'semantic' ? '#60a5fa' : 'var(--text)' }}>Semantic Search</div>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: 0, lineHeight: '1.5' }}>
              <strong>Search:</strong> pgvector <code>&lt;=&gt;</code> operator (DB-level cosine)
              <br /><strong>LLM:</strong> 2× Llama 3.2 3B (redaction, then answer)
              <br /><strong>PII:</strong> Sensitive fields and email/GPA values redacted
              <br /><em>Database handles vector ranking; answer uses redacted records</em>
            </p>
            {mode === 'semantic' && <div style={{ marginTop: '0.75rem', fontSize: '0.72rem', fontWeight: 700, color: '#3b82f6' }}>✓ ACTIVE</div>}
          </div>

          <div onClick={() => handleModeChange('custom')} style={{
            flex: 1, padding: '1.25rem', borderRadius: '12px', cursor: isThinking ? 'not-allowed' : 'pointer',
            border: mode === 'custom' ? '2px solid #7c3aed' : '1px solid var(--border)',
            background: mode === 'custom' ? 'rgba(124,58,237,0.08)' : 'transparent', transition: 'all 0.2s'
          }}>
            <div style={{ fontSize: '1.3rem', marginBottom: '0.5rem' }}>🛡️</div>
            <div style={{ fontWeight: 700, fontSize: '1rem', marginBottom: '0.3rem', color: mode === 'custom' ? '#a78bfa' : 'var(--text)' }}>Custom RAG</div>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: 0, lineHeight: '1.5' }}>
              <strong>Search:</strong> BM25 + dense cosine, fused by RRF (fetches all embeddings)
              <br /><strong>LLM:</strong> 2× Llama 3.2 3B — redaction, then answer
              <br /><strong>PII:</strong> Sensitive fields and email/GPA values redacted
              <br /><em>Application-side hybrid ranking; no pgvector operator used</em>
            </p>
            {mode === 'custom' && <div style={{ marginTop: '0.75rem', fontSize: '0.72rem', fontWeight: 700, color: '#7c3aed' }}>✓ ACTIVE</div>}
          </div>
        </div>
      </div>

      <Inspector />
    </main>
  )
}
