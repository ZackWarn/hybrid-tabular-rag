"use client"
import { useState, useEffect } from 'react'

export default function Inspector() {
  const [docs, setDocs] = useState([])

  const fetchDocs = async () => {
    try {
      const res = await fetch('http://localhost:8002/api/documents')
      if (res.ok) setDocs(await res.json())
    } catch (e) {
      console.error("Backend not reachable yet")
    }
  }

  useEffect(() => {
    fetchDocs()
    const interval = setInterval(fetchDocs, 5000)
    return () => clearInterval(interval)
  }, [])

  return (
    <>
      {docs.length > 0 ? (
        (() => {
          // Deduplicate by filename and chunk_count
          const uniqueDocs: any[] = [];
          const seen = new Set();
          docs.forEach((doc: any) => {
            const key = `${doc.filename}-${doc.chunk_count}`;
            if (!seen.has(key)) {
              seen.add(key);
              uniqueDocs.push(doc);
            }
          });

          const maxChunks = Math.max(...uniqueDocs.map((d: any) => d.chunk_count || 0), 1);

          return (
            <div style={{ display: 'flex', gap: '2rem', marginBottom: '2rem' }}>
              <div style={{ flex: '1', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                <div style={{ background: 'rgba(255,255,255,0.05)', padding: '1.5rem', borderRadius: '12px', border: '1px solid var(--border)' }}>
                  <h3 style={{ margin: 0, color: 'var(--text-muted)', fontSize: '0.9rem' }}>Unique Documents</h3>
                  <p style={{ margin: 0, fontSize: '2.5rem', fontWeight: 'bold', color: 'var(--accent)' }}>{uniqueDocs.length}</p>
                </div>
                <div style={{ background: 'rgba(255,255,255,0.05)', padding: '1.5rem', borderRadius: '12px', border: '1px solid var(--border)' }}>
                  <h3 style={{ margin: 0, color: 'var(--text-muted)', fontSize: '0.9rem' }}>Unique Chunks</h3>
                  <p style={{ margin: 0, fontSize: '2.5rem', fontWeight: 'bold', color: 'var(--accent)' }}>
                    {uniqueDocs.reduce((acc, doc: any) => acc + (doc.chunk_count || 0), 0)}
                  </p>
                </div>
              </div>

              <div style={{ flex: '2', background: 'rgba(255,255,255,0.05)', padding: '1.5rem', borderRadius: '12px', border: '1px solid var(--border)' }}>
                <h3 style={{ margin: '0 0 1rem 0', fontSize: '1.1rem' }}>Chunk Distribution (Deduplicated)</h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', maxHeight: '200px', overflowY: 'auto', paddingRight: '0.5rem' }}>
                  {uniqueDocs.map((doc: any) => (
                    <div key={`chart-${doc.id}`}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.85rem', marginBottom: '0.25rem' }}>
                        <span style={{ textOverflow: 'ellipsis', overflow: 'hidden', whiteSpace: 'nowrap', maxWidth: '200px' }}>{doc.filename}</span>
                        <span>{doc.chunk_count || 0} chunks</span>
                      </div>
                      <div style={{ width: '100%', background: 'rgba(0,0,0,0.2)', height: '8px', borderRadius: '4px', overflow: 'hidden' }}>
                        <div style={{ 
                          width: `${((doc.chunk_count || 0) / maxChunks) * 100}%`, 
                          background: 'var(--accent)', 
                          height: '100%', 
                          borderRadius: '4px',
                          transition: 'width 0.5s ease-out'
                        }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          );
        })()
      ) : (
        <p>Loading document metrics...</p>
      )}
    </>
  )
}
