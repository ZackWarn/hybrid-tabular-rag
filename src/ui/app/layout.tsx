import React from 'react'
import './globals.css'
import { ChatProvider } from './ChatContext'

export const metadata = {
  title: 'Tabular RAG System',
  description: 'Premium UI for Tabular RAG',
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <ChatProvider>{children}</ChatProvider>
      </body>
    </html>
  )
}
