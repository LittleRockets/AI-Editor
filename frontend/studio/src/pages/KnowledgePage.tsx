import React, { useEffect, useState } from 'react'
import { apiFetch, apiPost } from '../lib/api'
import { useAppStore } from '../store/useAppStore'

export const KnowledgePage: React.FC = () => {
  const { kbs, setKbs, showToast } = useAppStore()
  const [kb, setKb] = useState('default')
  const [files, setFiles] = useState<any[]>([])
  const [busy, setBusy] = useState(false)
  const [question, setQuestion] = useState('')
  const [results, setResults] = useState<any[]>([])
  const [chunks, setChunks] = useState<any[] | null>(null)
  const [name, setName] = useState('')
  const base = `/api/knowledge-bases/${kb}`
  const refresh = async () => setFiles(await apiFetch(`${base}/files`))
  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    try { await fn() } catch (error) { showToast(error instanceof Error ? error.message : '操作失败', 'error') }
    finally { setBusy(false) }
  }
  useEffect(() => { apiFetch('/api/knowledge-bases').then(setKbs).catch(e => showToast(e.message, 'error')) }, [])
  useEffect(() => { setResults([]); setChunks(null); setFiles([]); void run(refresh) }, [kb])
  return <section className="mx-auto max-w-5xl space-y-5">
    <div><h1 className="text-2xl font-bold">知识库</h1><p className="mt-2 text-sm text-slate-400">导入 PDF、Word、Markdown 或文本，查看知识摘录并关联到文档续写。单文件上限 12 MB。</p></div>
    <div className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 p-4">
      <label className="grid gap-2 text-sm">当前知识库<select disabled={busy} className="min-h-11 rounded bg-slate-800 px-3" value={kb} onChange={e => setKb(e.target.value)}>{kbs.map(k => <option key={k.id} value={k.id}>{k.name}</option>)}</select></label>
      <label className="grid gap-2 text-sm">新知识库名称<input maxLength={100} className="min-h-11 rounded bg-slate-800 px-3" value={name} onChange={e => setName(e.target.value)} /></label>
      <button disabled={busy || !name.trim()} className="min-h-11 rounded bg-blue-600 px-4" onClick={() => void run(async () => { const created = await apiPost('/api/knowledge-bases', {name: name.trim()}); setKbs(await apiFetch('/api/knowledge-bases')); setKb(created.id); setName('') })}>新建知识库</button>
      <button disabled={busy || kb === 'default'} className="min-h-11 rounded border border-rose-800 px-4 text-rose-300" onClick={() => { if (confirm('删除该知识库及其全部文件？')) void run(async () => { await apiFetch(base, {method: 'DELETE'}); setKbs(await apiFetch('/api/knowledge-bases')); setKb('default') }) }}>删除知识库</button>
    </div>
    <label className="block rounded-xl border border-dashed border-slate-600 p-5">上传资料
      <input aria-label="上传知识资料" disabled={busy} className="mt-3 block w-full" type="file" accept=".pdf,.docx,.md,.txt" onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; if (file) void run(async () => { const data = new FormData(); data.append('file', file); await apiPost(`${base}/files`, data); await refresh(); showToast('资料已导入', 'success') }) }} />
    </label>
    {busy && <p role="status" className="text-blue-300">正在处理，请稍候…</p>}
    <ul className="space-y-2">{files.map(file => <li key={file.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-800 p-3"><span className="flex-1 break-all">{file.name}</span><span className="text-sm text-slate-400">{file.chunk_count} 个片段 · {file.mode === 'llm' ? '模型提炼' : '原文摘录'}</span><button disabled={busy} className="min-h-11 px-3 text-blue-300" onClick={() => void run(async () => setChunks(await apiFetch(`${base}/files/${file.id}/chunks`)))}>查看摘录</button><button disabled={busy} className="min-h-11 px-3 text-rose-300" onClick={() => { if (confirm(`删除文件 ${file.name}？`)) void run(async () => { await apiFetch(`${base}/files/${file.id}`, {method: 'DELETE'}); await refresh(); setChunks(null); setResults([]) }) }}>删除</button></li>)}</ul>
    {!files.length && !busy && <p className="text-slate-400">此知识库尚无资料。</p>}
    <form className="flex flex-wrap gap-3" onSubmit={e => { e.preventDefault(); void run(async () => setResults(await apiPost(`${base}/search`, {question}))) }}><label className="grid flex-1 gap-2">检索原文<input required maxLength={4000} className="min-h-11 rounded bg-slate-800 px-3" value={question} onChange={e => setQuestion(e.target.value)} /></label><button disabled={busy} className="min-h-11 self-end rounded bg-blue-600 px-5">检索</button></form>
    {results.map((hit, i) => <article key={hit.id} className="rounded-xl border border-slate-700 p-4"><h2 className="font-semibold">[{i + 1}] {hit.name}</h2><p className="mt-2 whitespace-pre-wrap text-sm text-slate-300">{hit.source_text}</p></article>)}
    {chunks && <section className="rounded-xl border border-slate-700 p-4"><div className="flex justify-between"><h2 className="font-semibold">知识摘录</h2><button className="min-h-11 px-3" onClick={() => setChunks(null)}>收起</button></div>{chunks.map((chunk, i) => <p key={i} className="mt-3 whitespace-pre-wrap border-t border-slate-800 pt-3 text-sm text-slate-300">{chunk.distilled_text}</p>)}</section>}
  </section>
}
