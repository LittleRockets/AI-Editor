import React, { useEffect, useState } from 'react'
import { BookOpen, Network, PenTool, Settings } from 'lucide-react'
import { EditorPage } from './pages/EditorPage'
import { DiagramStudioPage } from './pages/DiagramStudioPage'
import { KnowledgePage } from './pages/KnowledgePage'
import { useAppStore } from './store/useAppStore'
import { apiFetch } from './lib/api'
import { ModelSettings, type ModelConfig } from './components/ModelSettings'

export const App: React.FC = () => {
  const { activeTab, setActiveTab, toast, clearToast, showToast } = useAppStore()
  const [config, setConfig] = useState<ModelConfig | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  useEffect(() => {
    apiFetch<ModelConfig>('/api/config').then(c => { setConfig(c); if (!c.configured) setSettingsOpen(true) }).catch(() => showToast('无法读取模型配置，请稍后重试', 'error'))
  }, [])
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
      <button onClick={() => setSettingsOpen(true)} className="ml-auto inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-700 px-3 text-sm text-slate-200 hover:bg-slate-800"><Settings size={16} aria-hidden="true" />模型设置</button>
    </header>
    {config?.configured === false && <div className="m-3 flex flex-wrap items-center gap-3 rounded-lg border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200"><span className="flex-1">尚未配置模型。可以先编辑文档，也可以填写自己的 API Key 启用 AI 功能。</span><button onClick={() => setSettingsOpen(true)} className="min-h-11 rounded-lg border border-amber-700 px-3 font-semibold">配置 API Key</button></div>}
    <ModelSettings open={settingsOpen} config={config} onClose={() => setSettingsOpen(false)} onSaved={saved => { setConfig(saved); showToast('模型配置已保存并生效', 'success') }} />
    <main className="min-w-0 p-3 md:p-5">
      {activeTab === 'editor' && <EditorPage />}
      {activeTab === 'knowledge' && <KnowledgePage />}
      {activeTab === 'diagrams' && <DiagramStudioPage />}
    </main>
    {toast && <div role="status" className="fixed bottom-5 right-5 z-50 max-w-sm rounded-xl border border-slate-600 bg-slate-900 p-4 shadow-xl">{toast.message}</div>}
  </div>
}
