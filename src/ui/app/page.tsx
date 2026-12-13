"use client"
import { useState, useRef, useEffect } from 'react'
import Link from 'next/link'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useChat } from './ChatContext'

export default function Home() {
  const {
    sessions,
    activeSessionId,
    historyError,
    loadingSessions,
    activeMode,
    isAnyLoading,
    isCurrentLoading,
    setActiveSessionId,
    handleNewChat,
    handleSelectChat,
    handleSend: contextSend
  } = useChat()

  const [input, setInput] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const activeSession = sessions.find(s => s.session_id === activeSessionId) || sessions[0]
  const messages = activeSession ? activeSession.messages : []

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const handleSend = async () => {
    const text = input.trim()
    if (!text && !file) return
    const currentFile = file
    setInput('')
    setFile(null)
    await contextSend(text, currentFile)
  }

  const handleDownloadPDF = async (elementId: string, filename = 'custom_rag_report.pdf') => {
    const element = document.getElementById(elementId)
    if (element) {
      const originalMaxHeight = element.style.maxHeight
      const originalOverflow = element.style.overflowY
      const originalBackground = element.style.backgroundColor
      const originalPadding = element.style.padding

      element.style.maxHeight = 'none'
      element.style.overflowY = 'visible'
      element.style.backgroundColor = '#111827'
      element.style.padding = '20px'

      try {
        const html2pdfModule = (await import('html2pdf.js')) as any
        const html2pdf = html2pdfModule.default || html2pdfModule
        const opt = {
          margin:       0.5,
          filename:     filename,
          image:        { type: 'jpeg', quality: 0.98 },
          html2canvas:  { scale: 2, useCORS: true }, 
          jsPDF:        { unit: 'in', format: 'letter', orientation: 'landscape' }
        };
        await html2pdf().set(opt).from(element).save()
      } catch (err) {
        console.error("PDF generation failed:", err)
      } finally {
        element.style.maxHeight = originalMaxHeight
        element.style.overflowY = originalOverflow
        element.style.backgroundColor = originalBackground
        element.style.padding = originalPadding
      }
    }
  }

  const modeColors: Record<string, string> = { semantic: '#3b82f6', custom: '#7c3aed' }
  const intentColors: Record<string, string> = {
    QUERY: modeColors[activeMode], DATA: '#10b981', FILE: '#f59e0b', ERROR: '#ef4444',
  }

  const badge = (label: string, color: string) => (
    <span style={{
      display: 'inline-block', padding: '2px 8px', borderRadius: '12px',
      fontSize: '0.65rem', fontWeight: 700,
      background: `${color}22`, color, border: `1px solid ${color}44`,
      marginRight: '0.4rem', marginBottom: '0.4rem'
    }}>{label}</span>
  )

  return (
    <div style={{ display: 'flex', height: '100vh', width: '100vw', overflow: 'hidden' }}>
      {/* Sidebar for Chat History (Non-deletable sessions accessed by session_id) */}
      <aside className="chat-sidebar">
        <button className="new-chat-btn" onClick={handleNewChat}>
          <span>＋</span> New Chat
        </button>
        
        <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '0.5rem', paddingLeft: '0.4rem' }}>
          Recent Chats ({sessions.length})
        </div>

        <div className="sidebar-list">
          {sessions.map(session => (
            <div
              key={session.session_id}
              className={`sidebar-item ${session.session_id === activeSessionId ? 'active' : ''}`}
              onClick={() => handleSelectChat(session.session_id)}
            >
              <div className="sidebar-item-title">
                <span>💬</span>
                <span>{session.title}</span>
              </div>
              {/* Delete button removed as requested: chats cannot be deleted */}
            </div>
          ))}
        </div>
      </aside>

      {/* Main Chat Area (Full width container so vertical scrollbar sits flush on right window edge) */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', height: '100vh', overflow: 'hidden', width: '100%' }}>
        {/* Header */}
        <header style={{ padding: '1.25rem 2rem', display: 'flex', justifyContent: 'center', borderBottom: '1px solid var(--border)', width: '100%', boxSizing: 'border-box' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', maxWidth: '900px', width: '100%' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
              <h1 style={{ background: 'linear-gradient(to right, #60a5fa, #a78bfa)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent', fontSize: '1.5rem', margin: 0 }}>Tabular RAG</h1>
              <span style={{
                padding: '4px 12px', borderRadius: '16px', fontSize: '0.72rem', fontWeight: 700,
                background: activeMode === 'custom' ? 'rgba(124,58,237,0.15)' : 'rgba(59,130,246,0.15)',
                color: activeMode === 'custom' ? '#a78bfa' : '#60a5fa',
                border: `1px solid ${activeMode === 'custom' ? 'rgba(124,58,237,0.3)' : 'rgba(59,130,246,0.3)'}`,
              }}>
                {activeMode === 'custom' ? '🛡️ Custom RAG' : '⚡ Semantic'}
              </span>
            </div>
            {/* Settings link is ALWAYS unlocked! You can visit Settings anytime! */}
            <Link
              href="/settings"
              style={{
                color: 'var(--text-muted)',
                fontSize: '0.85rem', textDecoration: 'none', padding: '6px 14px', borderRadius: '8px', border: '1px solid var(--border)'
              }}
            >
              ⚙️ Settings
            </Link>
          </div>
        </header>

        {historyError && (
          <div
            role="alert"
            style={{
              padding: '0.65rem 2rem',
              background: 'rgba(245, 158, 11, 0.12)',
              color: '#fbbf24',
              borderBottom: '1px solid rgba(245, 158, 11, 0.3)',
              fontSize: '0.8rem',
            }}
          >
            {historyError}
          </div>
        )}

        {/* Messages Container (Full width so scrollbar is at the right edge of browser) */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '1.5rem 2rem', display: 'flex', flexDirection: 'column', width: '100%', boxSizing: 'border-box' }}>
          <div style={{ maxWidth: '900px', margin: '0 auto', width: '100%', display: 'flex', flexDirection: 'column', gap: '1rem', flex: 1 }}>
            {messages.length === 0 && (
              <div style={{ textAlign: 'center', color: 'var(--text-muted)', marginTop: '28vh' }}>
                <div style={{ fontSize: '3rem', marginBottom: '1rem' }}>💬</div>
                <div>Ask a question, paste raw data, or attach a file.</div>
                <div style={{ fontSize: '0.8rem', marginTop: '0.5rem', fontStyle: 'italic' }}>
                  {activeMode === 'custom' ? '🛡️ BM25 + dense RRF + two-stage redaction' : '⚡ pgvector + two-stage redaction'}
                  {' · '}<Link href="/settings" style={{ color: 'var(--primary)' }}>Change in Settings</Link>
                </div>
              </div>
            )}

            {messages.map(msg => (
              <div key={msg.id} style={{
                alignSelf: msg.role === 'user' ? 'flex-end' : 'flex-start', maxWidth: '80%',
                padding: '0.9rem 1.1rem',
                borderRadius: msg.role === 'user' ? '16px 16px 4px 16px' : '16px 16px 16px 4px',
                background: msg.role === 'user' ? 'linear-gradient(135deg, #3b82f6, #2563eb)' : 'var(--glass)',
                border: msg.role === 'user' ? 'none' : '1px solid var(--border)',
                fontSize: '0.9rem', lineHeight: '1.6', whiteSpace: 'pre-wrap',
              }}>
                {msg.role === 'assistant' && (
                  <div>
                    {msg.intent && badge(msg.intent, intentColors[msg.intent] || '#6b7280')}
                    {msg.mode && badge(msg.mode === 'custom' ? '🛡️ Hybrid BM25 + dense' : '⚡ pgvector', modeColors[msg.mode] || '#6b7280')}
                  </div>
                )}
                {msg.role === 'assistant' ? (
                  <div id={`pdf-content-${msg.id}`} className="markdown-body" style={{ padding: '0.25rem' }}>
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                  </div>
                ) : msg.content}
                {msg.role === 'assistant' && (msg.mode === 'custom' || (!msg.mode && activeMode === 'custom')) && (
                  <button
                    onClick={() => handleDownloadPDF(`pdf-content-${msg.id}`, `custom_rag_report_${msg.id}.pdf`)}
                    style={{
                      marginTop: '0.75rem',
                      background: 'rgba(124, 58, 237, 0.15)',
                      color: '#a78bfa',
                      border: '1px solid rgba(124, 58, 237, 0.4)',
                      borderRadius: '8px',
                      padding: '0.4rem 0.8rem',
                      fontSize: '0.75rem',
                      fontWeight: 600,
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '0.4rem',
                      transition: 'all 0.2s',
                      boxShadow: 'none'
                    }}
                  >
                    📥 Download Response as PDF
                  </button>
                )}
              </div>
            ))}

            {isCurrentLoading && (
              <div style={{ alignSelf: 'flex-start', padding: '0.9rem 1.1rem', background: 'var(--glass)', border: '1px solid var(--border)', borderRadius: '16px 16px 16px 4px', color: 'var(--text-muted)', animation: 'pulse 1.5s infinite' }}>Thinking...</div>
            )}
            <div ref={messagesEndRef} />
          </div>
        </div>

        {/* Input Bar */}
        <div style={{ padding: '1rem 2rem', borderTop: file ? 'none' : '1px solid var(--border)', width: '100%', boxSizing: 'border-box', background: 'var(--background)' }}>
          <div style={{ maxWidth: '900px', margin: '0 auto', width: '100%' }}>
            {/* File indicator */}
            {file && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', padding: '0.5rem 1rem', background: 'rgba(59,130,246,0.1)', borderRadius: '8px 8px 0 0', border: '1px solid var(--border)', borderBottom: 'none', fontSize: '0.8rem' }}>
                📎 {file.name}
                <button onClick={() => setFile(null)} style={{ background: 'transparent', border: 'none', color: '#f87171', cursor: 'pointer', padding: '2px 6px', boxShadow: 'none' }}>✕</button>
              </div>
            )}

            <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center', borderTop: file ? '1px solid var(--border)' : 'none', paddingTop: file ? '0.75rem' : 0 }}>
              <input type="file" ref={fileInputRef} style={{ display: 'none' }} onChange={e => { if (e.target.files?.[0]) setFile(e.target.files[0]) }} />
              <button onClick={() => fileInputRef.current?.click()} style={{ background: 'transparent', border: '1px solid var(--border)', borderRadius: '8px', padding: '10px 12px', cursor: 'pointer', fontSize: '1.1rem', boxShadow: 'none', color: 'var(--text-muted)', flexShrink: 0 }}>📎</button>
              <input type="text" placeholder="Ask a question, paste data, or attach a file..." value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => e.key === 'Enter' && !isCurrentLoading && handleSend()} style={{ flex: 1 }} />
              <button onClick={handleSend} disabled={isCurrentLoading} style={{
                whiteSpace: 'nowrap', flexShrink: 0,
                background: isCurrentLoading ? undefined : activeMode === 'custom' ? 'linear-gradient(135deg, #7c3aed, #4f46e5)' : 'linear-gradient(135deg, #3b82f6, #1d4ed8)',
                boxShadow: isCurrentLoading ? 'none' : activeMode === 'custom' ? '0 4px 14px rgba(124,58,237,0.35)' : '0 4px 14px rgba(59,130,246,0.35)',
              }}>{isCurrentLoading ? '...' : 'Send'}</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

