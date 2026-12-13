"use client"
import { useState, useEffect } from 'react'

export default function KnowledgeBase() {
  const [docs, setDocs] = useState([])
  const [uploading, setUploading] = useState(false)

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

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return
    setUploading(true)
    const formData = new FormData()
    formData.append('file', e.target.files[0])
    
    try {
      await fetch('http://localhost:8002/api/ingest/upload', {
        method: 'POST',
        body: formData
      })
      fetchDocs()
    } catch (err) {
      alert("Failed to upload. Ensure backend is running.")
    }
    setUploading(false)
  }

  return (
    <div className="glass-panel">
      <h2>Knowledge Base</h2>
      <p style={{ color: 'var(--text-muted)' }}>Upload and monitor your documents here.</p>
      
      <div style={{ marginBottom: '1.5rem', marginTop: '1.5rem' }}>
        <input type="file" accept=".pdf,.docx" onChange={handleUpload} disabled={uploading} style={{ display: 'none' }} id="file-upload"/>
        <label htmlFor="file-upload">
          <div style={{
            border: '2px dashed var(--border)', padding: '2rem', textAlign: 'center', 
            borderRadius: '8px', cursor: 'pointer', transition: 'all 0.2s'
          }} className="upload-box">
            {uploading ? 'Uploading and Parsing...' : 'Click to Upload PDF/Word Document'}
          </div>
        </label>
      </div>

      

      <table className="data-table">
        <thead>
          <tr>
            <th>Filename</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {docs.length === 0 ? (
            <tr><td colSpan={2} style={{textAlign:'center'}}>No documents found</td></tr>
          ) : docs.map((doc: any) => (
            <tr key={doc.id}>
              <td>{doc.filename}</td>
              <td style={{ color: doc.status === 'COMPLETED' ? '#4ade80' : '#fbbf24', fontWeight: 600 }}>
                {doc.status}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
