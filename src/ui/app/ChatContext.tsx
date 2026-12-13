"use client"
import React, { createContext, useContext, useState, useEffect, useRef } from 'react'

export type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
  intent?: string
  mode?: string
}

export type ChatSession = {
  session_id: string
  title: string
  createdAt: number
  messages: Message[]
}

type ChatContextType = {
  sessions: ChatSession[]
  activeSessionId: string
  historyError: string | null
  loadingSessions: Record<string, boolean>
  activeMode: string
  isAnyLoading: boolean
  isCurrentLoading: boolean
  setActiveSessionId: (id: string) => void
  setActiveMode: (mode: 'semantic' | 'custom') => void
  handleNewChat: () => void
  handleSelectChat: (id: string) => void
  handleSend: (input: string, file: File | null) => Promise<void>
}

const ChatContext = createContext<ChatContextType | undefined>(undefined)
const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8002'

async function saveConversation(session: ChatSession) {
  const response = await fetch(
    `${API_BASE_URL}/api/conversations/${encodeURIComponent(session.session_id)}`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title: session.title,
        createdAt: session.createdAt,
        messages: session.messages,
      }),
    }
  )
  if (!response.ok) {
    throw new Error(`Conversation save failed (${response.status}).`)
  }
}

export function ChatProvider({ children }: { children: React.ReactNode }) {
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [activeSessionId, setActiveSessionId] = useState<string>('')
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [historyReady, setHistoryReady] = useState(false)
  const historySaveQueue = useRef<Promise<void>>(Promise.resolve())
  const [loadingSessions, setLoadingSessions] = useState<Record<string, boolean>>({})
  const [activeMode, setActiveModeState] = useState<string>('semantic')

  // Load MongoDB history and migrate browser-only sessions when history is empty.
  useEffect(() => {
    let cancelled = false
    const savedSessionsStr = localStorage.getItem('rag_chat_sessions')
    const savedActiveId = localStorage.getItem('rag_active_session_id')
    const savedMode = localStorage.getItem('rag-mode')
    let localSessions: ChatSession[] = []

    if (savedMode === 'semantic' || savedMode === 'custom') {
      setActiveModeState(savedMode)
    }

    if (savedSessionsStr) {
      try {
        const parsed: ChatSession[] = JSON.parse(savedSessionsStr)
        if (parsed && parsed.length > 0) {
          localSessions = parsed.map((s: any) => ({
            session_id: s.session_id || s.id || Date.now().toString(),
            title: s.title || 'Conversation',
            createdAt: s.createdAt || Date.now(),
            messages: s.messages || []
          }))
        }
      } catch (e) {
        console.error("Error parsing saved chat sessions:", e)
      }
    }

    if (localSessions.length === 0) {
      localSessions = [{
        session_id: Date.now().toString(),
        title: 'New Conversation',
        createdAt: Date.now(),
        messages: []
      }]
    }

    setSessions(localSessions)
    setActiveSessionId(
      savedActiveId && localSessions.some(s => s.session_id === savedActiveId)
        ? savedActiveId
        : localSessions[0].session_id
    )

    const initializeHistory = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/api/conversations`)
        if (!response.ok) {
          throw new Error(`Conversation history load failed (${response.status}).`)
        }
        const remoteSessions = await response.json() as ChatSession[]
        let mergedSessions = remoteSessions
        let sessionsToMigrate: ChatSession[] = []

        if (remoteSessions.length === 0) {
          mergedSessions = localSessions
          sessionsToMigrate = localSessions
        } else {
          const remoteIds = new Set(remoteSessions.map(session => session.session_id))
          sessionsToMigrate = localSessions.filter(
            session => !remoteIds.has(session.session_id)
          )
          mergedSessions = [...sessionsToMigrate, ...remoteSessions]
        }

        if (cancelled) return

        setSessions(mergedSessions)
        const nextActiveId = savedActiveId &&
          mergedSessions.some(session => session.session_id === savedActiveId)
          ? savedActiveId
          : mergedSessions[0].session_id
        setActiveSessionId(nextActiveId)
        localStorage.setItem('rag_active_session_id', nextActiveId)
        setHistoryError(null)
        await Promise.all(sessionsToMigrate.map(saveConversation))
      } catch (error) {
        if (!cancelled) {
          console.error('Could not load or migrate MongoDB chat history:', error)
          setHistoryError('MongoDB chat history is unavailable; using local browser storage.')
        }
      } finally {
        if (!cancelled) setHistoryReady(true)
      }
    }

    void initializeHistory()
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    if (!historyReady) return
    localStorage.setItem('rag_chat_sessions', JSON.stringify(sessions))
    const timeout = window.setTimeout(async () => {
      historySaveQueue.current = historySaveQueue.current
        .catch(() => undefined)
        .then(async () => {
          await Promise.all(sessions.map(saveConversation))
          setHistoryError(null)
        })
        .catch(error => {
          console.error('Could not persist MongoDB chat history:', error)
          setHistoryError('MongoDB chat history could not be saved; changes remain in this browser.')
        })
    }, 400)
    return () => window.clearTimeout(timeout)
  }, [sessions, historyReady])

  const setActiveMode = (mode: 'semantic' | 'custom') => {
    setActiveModeState(mode)
    localStorage.setItem('rag-mode', mode)
  }

  // Helper to update messages for a specific session by ID
  const updateSessionMessagesById = (targetSessionId: string, newMessages: Message[] | ((prev: Message[]) => Message[]), autoTitle?: string) => {
    setSessions(prevSessions => {
      const updatedSessions = prevSessions.map(session => {
        if (session.session_id === targetSessionId) {
          const nextMsgs = typeof newMessages === 'function' ? newMessages(session.messages) : newMessages
          let nextTitle = session.title
          if (session.title === 'New Conversation' && autoTitle) {
            nextTitle = autoTitle.length > 26 ? autoTitle.slice(0, 26) + '...' : autoTitle
          }
          return { ...session, title: nextTitle, messages: nextMsgs }
        }
        return session
      })
      localStorage.setItem('rag_chat_sessions', JSON.stringify(updatedSessions))
      return updatedSessions
    })
  }

  const handleNewChat = () => {
    const newSessionId = Date.now().toString()
    const newSession: ChatSession = {
      session_id: newSessionId,
      title: 'New Conversation',
      createdAt: Date.now(),
      messages: []
    }
    const nextSessions = [newSession, ...sessions]
    setSessions(nextSessions)
    setActiveSessionId(newSessionId)
    localStorage.setItem('rag_chat_sessions', JSON.stringify(nextSessions))
    localStorage.setItem('rag_active_session_id', newSessionId)
  }

  const handleSelectChat = (session_id: string) => {
    setActiveSessionId(session_id)
    localStorage.setItem('rag_active_session_id', session_id)
  }

  const handleSend = async (input: string, file: File | null) => {
    const text = input.trim()
    if (!text && !file) return

    const targetSessionId = activeSessionId
    const userMsg: Message = {
      id: Date.now().toString(), role: 'user',
      content: file ? `📎 ${file.name}${text ? '\n' + text : ''}` : text,
    }
    const autoTitle = text || (file ? `📎 ${file.name}` : 'Conversation')
    
    updateSessionMessagesById(targetSessionId, prev => [...prev, userMsg], autoTitle)
    setLoadingSessions(prev => ({ ...prev, [targetSessionId]: true }))

    // Capture the current mode at request start
    const requestMode = activeMode

    try {
      const formData = new FormData()
      if (text) formData.append('message', text)
      formData.append('mode', requestMode)
      formData.append('session_id', targetSessionId)
      if (file) formData.append('file', file)

      // Immediately fetch and log retrieved chunks (within ~50ms, while thinking...) so user sees document info right away!
      if (text) {
        fetch('http://localhost:8002/api/process/search', {
          method: 'POST', body: formData,
        })
          .then(res => res.json())
          .then(searchData => {
            if (searchData.chunks && searchData.chunks.length > 0) {
              console.group(`⏳ 📦 [RAG Chunks Log (While Thinking...) | Session: ${targetSessionId}] - Retrieved Top ${searchData.chunks.length} chunks`);
              console.log("Full Chunks Array (Top 10):", searchData.chunks);
              searchData.chunks.slice(0, 10).forEach((c: any, idx: number) => {
                console.log(`Chunk #${idx + 1} (${c.content_type}) | similarity: ${typeof c.similarity === 'number' ? c.similarity.toFixed(4) : c.similarity}`, c);
              });
              console.groupEnd();
            }
          })
          .catch(err => console.error("Could not fetch pre-generation chunks:", err));
      }

      const res = await fetch('http://localhost:8002/api/process', {
        method: 'POST', body: formData,
      })
      if (!res.ok) throw new Error(`Backend request failed (${res.status}).`)
      const data = await res.json()

      // Show chunk data in logs immediately when generation completes!
      if (data.chunks && data.chunks.length > 0) {
        console.group(`📦 [RAG Chunks Log (Completed) | Session: ${targetSessionId}] - Retrieved Top ${data.chunks.length} chunks`);
        console.log("Full Chunks Array (Top 10):", data.chunks);
        data.chunks.slice(0, 10).forEach((c: any, idx: number) => {
          console.log(`Chunk #${idx + 1} (${c.content_type}) | similarity: ${typeof c.similarity === 'number' ? c.similarity.toFixed(4) : c.similarity}`, c);
        });
        console.groupEnd();
      } else {
        console.log(`📦 [RAG Chunks Log | Session: ${targetSessionId}]: No chunks returned.`, data);
      }

      updateSessionMessagesById(targetSessionId, prev => [...prev, {
        id: (Date.now() + 1).toString(), role: 'assistant',
        content: data.response || 'No response.',
        intent: data.intent, mode: data.mode || requestMode,
      }])
    } catch {
      updateSessionMessagesById(targetSessionId, prev => [...prev, {
        id: (Date.now() + 1).toString(), role: 'assistant',
        content: '❌ Failed to connect to the backend.',
      }])
    }
    setLoadingSessions(prev => ({ ...prev, [targetSessionId]: false }))
  }

  const isCurrentLoading = !!loadingSessions[activeSessionId]
  const isAnyLoading = Object.values(loadingSessions).some(Boolean)

  return (
    <ChatContext.Provider value={{
      sessions,
      activeSessionId,
      historyError,
      loadingSessions,
      activeMode,
      isAnyLoading,
      isCurrentLoading,
      setActiveSessionId,
      setActiveMode: (m) => setActiveMode(m),
      handleNewChat,
      handleSelectChat,
      handleSend
    }}>
      {children}
    </ChatContext.Provider>
  )
}

export function useChat() {
  const context = useContext(ChatContext)
  if (!context) throw new Error('useChat must be used within a ChatProvider')
  return context
}
