import React, { useEffect, useRef, useState } from 'react'
import { apiPost } from '../lib/api'

export interface ModelConfig { configured: boolean; base_url: string; model: string }
interface Props {
  open: boolean; config: ModelConfig | null
  onClose: () => void; onSaved: (config: ModelConfig) => void
}

export const ModelSettings: React.FC<Props> = ({ open, config, onClose, onSaved }) => {
  const dialog = useRef<HTMLDialogElement>(null)
  const [key, setKey] = useState('')
  const [url, setUrl] = useState('https://api.deepseek.com')
  const [model, setModel] = useState('deepseek-chat')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    if (open) {
      setKey(''); setError('')
      setUrl(config?.base_url || 'https://api.deepseek.com')
      setModel(config?.model || 'deepseek-chat')
      if (!dialog.current?.open) dialog.current?.showModal()
    } else { dialog.current?.close(); setKey('') }
  }, [open, config])
  const save = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true); setError('')
    try {
      const result = await apiPost<ModelConfig>('/api/config', {api_key: key.trim() || null, base_url: url.trim(), model: model.trim()}, 'PUT')
      setKey(''); onSaved(result); onClose()
    } catch (error) { setError(error instanceof Error ? error.message : '保存失败，请重试') }
    finally { setBusy(false) }
  }
  const field = 'min-h-11 w-full rounded-lg border border-slate-600 bg-slate-950 px-3 text-base text-white'
  return <dialog ref={dialog} aria-labelledby="model-settings-title" onCancel={event => { if (busy) event.preventDefault(); else onClose() }} className="m-auto max-h-[90vh] w-[calc(100%-2rem)] max-w-lg overflow-y-auto rounded-2xl border border-slate-700 bg-slate-900 p-6 text-slate-100 shadow-2xl backdrop:bg-black/70">
    <h2 id="model-settings-title" className="text-xl font-bold">模型设置</h2>
    <p className="mt-2 text-sm leading-6 text-slate-400">填写自己的模型配置。保存后立即生效，下次启动自动读取。</p>
    <form onSubmit={save} className="mt-5 space-y-4">
      <label className="grid gap-2 text-sm font-medium">API 地址<input type="url" required disabled={busy} value={url} onChange={e => setUrl(e.target.value)} className={field} placeholder="https://api.deepseek.com" /></label>
      <p className="text-xs leading-5 text-slate-400">支持兼容 OpenAI 的接口，例如 https://api.openai.com/v1。地址中不要包含密钥。</p>
      <label className="grid gap-2 text-sm font-medium">模型名称<input required maxLength={120} disabled={busy} value={model} onChange={e => setModel(e.target.value)} className={field} placeholder="deepseek-chat" /></label>
      <label className="grid gap-2 text-sm font-medium">API Key<input type="password" autoComplete="off" spellCheck={false} required={!config?.configured} maxLength={4096} disabled={busy} value={key} onChange={e => setKey(e.target.value)} className={field} placeholder={config?.configured ? '已保存密钥；留空保留，输入新值替换' : '输入你自己的 API Key'} aria-describedby="model-key-help" /></label>
      <p id="model-key-help" className="text-xs leading-5 text-slate-400">密钥只保存在本机配置文件中，不会回显。页面刷新后无需重新填写。</p>
      <p className="text-xs leading-5 text-slate-400">保存配置不会调用供应商；使用 AI 功能时才发送文本。请确保账户有权限使用所填模型。</p>
      {error && <p role="alert" className="rounded-lg border border-rose-800 bg-rose-950/40 p-3 text-sm text-rose-200">{error}</p>}
      <div className="flex flex-wrap justify-end gap-3 pt-2">
        <button type="button" disabled={busy} onClick={onClose} className="min-h-11 rounded-lg border border-slate-600 px-4">{config?.configured ? '取消' : '稍后配置'}</button>
        <button type="submit" disabled={busy} className="min-h-11 rounded-lg bg-blue-600 px-5 font-semibold text-white hover:bg-blue-500">{busy ? '正在保存…' : '保存并应用'}</button>
      </div>
    </form>
  </dialog>
}
