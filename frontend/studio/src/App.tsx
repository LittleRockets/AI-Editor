import React, { useEffect, useState } from 'react'
import { BookOpen, Network, PenTool } from 'lucide-react'
import { EditorPage } from './pages/EditorPage'
import { DiagramStudioPage } from './pages/DiagramStudioPage'
import { KnowledgePage } from './pages/KnowledgePage'
import { useAppStore } from './store/useAppStore'
import { apiFetch } from './lib/api'

export const App: React.FC = () => {
  const { activeTab, setActiveTab, toast, clearToast } = useAppStore()
  const [configured, setConfigured] = useState<boolean | null>(null)
  useEffect(() => { apiFetch('/api/config').then(c => setConfigured(c.configured)).catch(() => {}) }, [])
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(clearToast, 5000)
    return () => clearTimeout(timer)
  }, [toast])
  return <div className="min-h-screen bg-[#080c14] text-slate-100">
    <header className="flex flex-wrap items-center gap-4 border-b border-slate-800 px-4 py-3">
      <a href="/" className="text-lg font-bold text-white">AI-Editor</a>
      <nav aria-label="主导航" className="flex flex-wrap gap-2">
        {([{id: 'editor', label: 'AI 编辑器', Icon: PenTool}, {id: 'knowledge', label: '知识库', Icon: BookOpen}, {id: 'diagrams', label: 'Draw.io 绘图', Icon: Network}] as const).map(({id, label, Icon}) =>
          <button key={id} aria-current={activeTab === id ? 'page' : undefined} onClick={() => setActiveTab(id)} className={`inline-flex min-h-11 items-center gap-2 rounded-lg px-3 ${activeTab === id ? 'bg-blue-600 text-white' : 'text-slate-300 hover:bg-slate-800'}`}><Icon size={16} aria-hidden="true" />{label}</button>)}
      </nav>
      <span className="ml-auto text-xs text-slate-400">本地文档 · 独立知识库 · 开源</span>
    </header>
    {configured === false && <p className="m-3 rounded-lg border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200">尚未配置模型。请在项目 .env 文件中填写自己的 API Key 后重启服务。当前可以编辑、导出、检索及使用本地规则绘图。</p>}
    <main className="min-w-0 p-3 md:p-5">
      {activeTab === 'editor' && <EditorPage />}
      {activeTab === 'knowledge' && <KnowledgePage />}
      {activeTab === 'diagrams' && <DiagramStudioPage />}
    </main>
    {toast && <div role="status" className="fixed bottom-5 right-5 z-50 max-w-sm rounded-xl border border-slate-600 bg-slate-900 p-4 shadow-xl">{toast.message}</div>}
  </div>
}
