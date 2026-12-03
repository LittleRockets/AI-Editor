import React, { useEffect, useRef, useState } from 'react'
import {
  Code2,
  Download,
  Eye,
  Loader2,
  Network,
  Pencil,
  Send,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { apiFetch, apiPost } from '../lib/api'
import { useAppStore } from '../store/useAppStore'

const DIAGRAM_TYPES = [
  { id: 'auto', label: '✦ AI 自动推荐图型' },
  { id: 'architecture', label: '系统分层架构图' },
  { id: 'flowchart', label: '业务 / 临床流程图' },
  { id: 'hardware', label: '硬件 / 电气系统框图' },
  { id: 'sequence', label: '接口调用时序图' },
  { id: 'class', label: '代码类 / 模块依赖图' },
  { id: 'erd', label: '数据库 ER 关系图' },
  { id: 'swimlane', label: '跨部门泳道协作图' },
]

const THEMES = [
  { id: 'navy', label: '深海科技蓝' },
  { id: 'medical', label: '医疗青绿' },
  { id: 'slate', label: '极简商务灰' },
  { id: 'warm', label: '暖橙金' },
]

const DRAWIO_ORIGIN = 'https://embed.diagrams.net'
const DRAWIO_URL = `${DRAWIO_ORIGIN}/?embed=1&proto=json&spin=1&ui=min&lang=zh&saveAndExit=0&noExitBtn=1`

interface DiagramRecord {
  id: string
  title: string
  diagram_type: string
  xml: string
  updated_at: string
}

interface CanvasSnapshot { xml: string; svg?: string }

function decodeSvg(data?: string) {
  if (!data?.startsWith('data:image/svg+xml') || data.length > 2_000_000) return undefined
  const comma = data.indexOf(',')
  if (comma < 0) return undefined
  try {
    const value = data.slice(comma + 1)
    const svg = data.slice(0, comma).includes(';base64')
      ? new TextDecoder().decode(Uint8Array.from(atob(value), (char) => char.charCodeAt(0)))
      : decodeURIComponent(value)
    return svg.length <= 500_000 ? svg : undefined
  } catch { return undefined }
}

export const DiagramStudioPage: React.FC = () => {
  const { activeDiagramId, setActiveDiagramId, activeEditorDocId, setDiagramRevision, setActiveTab, showToast } = useAppStore()
  const [list, setList] = useState<any[]>([])
  const [current, setCurrent] = useState<DiagramRecord | null>(null)
  const [inputMode, setInputMode] = useState<'prompt' | 'code'>('prompt')
  const [prompt, setPrompt] = useState('')
  const [code, setCode] = useState('')
  const [diagramType, setDiagramType] = useState('auto')
  const [theme, setTheme] = useState('navy')
  const [refineText, setRefineText] = useState('')
  const [busy, setBusy] = useState(false)
  const [canvasMode, setCanvasMode] = useState<'svg' | 'drawio'>('svg')
  const iframeRef = useRef<HTMLIFrameElement>(null)
  const currentRef = useRef<DiagramRecord | null>(null)
  const saves = useRef<Promise<boolean>>(Promise.resolve(true))
  const paused = useRef(false)
  const ready = useRef(false)
  const exportRequest = useRef<{ format: 'xml' | 'svg'; key: number; finish: (value?: CanvasSnapshot) => void } | null>(null)
  const exportSequence = useRef(0)
  const [syncStatus, setSyncStatus] = useState('')
  const [savingCanvas, setSavingCanvas] = useState(false)

  const useRecord = (record: DiagramRecord | null) => {
    currentRef.current = record
    setCurrent(record)
    if (record) setDiagramRevision(record.id, record.updated_at)
  }

  const postCanvas = (message: object) => iframeRef.current?.contentWindow?.postMessage(JSON.stringify(message), DRAWIO_ORIGIN)

  const captureCanvas = (format: 'xml' | 'svg') => new Promise<CanvasSnapshot | undefined>((resolve) => {
    if (!ready.current || exportRequest.current) { resolve(undefined); return }
    const finish = (value?: CanvasSnapshot) => {
      window.clearTimeout(timer)
      exportRequest.current = null
      resolve(value)
    }
    const timer = window.setTimeout(() => finish(), 5500)
    const key = ++exportSequence.current
    exportRequest.current = { format, key, finish }
    postCanvas({ action: 'resetEditor' })
    postCanvas({ action: 'export', format, editorExport: key, allPages: true, embedImages: true, embedFonts: false, border: 12, background: '#ffffff' })
  })

  const saveCanvas = (snapshot: CanvasSnapshot) => {
    const id = currentRef.current?.id
    if (!id) return Promise.resolve(false)
    setSavingCanvas(true)
    setSyncStatus('正在保存画布…')
    const task = saves.current.then(async () => {
      const record = currentRef.current
      if (record?.id !== id) return false
      try {
        if (snapshot.xml !== record.xml || snapshot.svg) {
          const saved = await apiPost<DiagramRecord>(`/api/diagrams/${id}`, {
            ...snapshot, expected_revision: record.updated_at,
          }, 'PUT')
          if (currentRef.current?.id === id) useRecord(saved)
        }
        setSyncStatus('画布已保存')
        return true
      } catch (error) {
        setSyncStatus('画布保存失败')
        showToast(error instanceof Error ? error.message : '无法保存 Draw.io 画布。', 'error')
        return false
      }
    })
    saves.current = task
    void task.finally(() => { if (saves.current === task) setSavingCanvas(false) })
    return task
  }

  const loadList = async (selectId?: string | null) => {
    const items = await apiFetch<any[]>('/api/diagrams')
    setList(items || [])
    const target = selectId || activeDiagramId || items?.[0]?.id || null
    if (target) {
      const rec = await apiFetch<any>(`/api/diagrams/${target}`)
      if (!useAppStore.getState().activeDiagramId || useAppStore.getState().activeDiagramId === target) useRecord(rec)
      setActiveDiagramId(rec.id)
    }
  }

  useEffect(() => {
    loadList(activeDiagramId).catch(() => {})
  }, [])

  useEffect(() => {
    if (canvasMode !== 'drawio' || !current?.id) return
    const onMessage = (evt: MessageEvent) => {
      if (evt.origin !== DRAWIO_ORIGIN || evt.source !== iframeRef.current?.contentWindow || typeof evt.data !== 'string') return
      try {
        const msg = JSON.parse(evt.data)
        if (msg.event === 'init' && currentRef.current) {
          ready.current = true
          postCanvas({ action: 'load', autosave: 1, xml: currentRef.current.xml })
        } else if (msg.event === 'export' && exportRequest.current?.format === msg.format) {
          if (msg.message?.editorExport != null && msg.message.editorExport !== exportRequest.current?.key) return
          const xml = typeof msg.xml === 'string' ? msg.xml : undefined
          exportRequest.current?.finish(xml ? { xml, svg: decodeSvg(msg.data) } : undefined)
        } else if (!paused.current && (msg.event === 'save' || msg.event === 'autosave') && typeof msg.xml === 'string') {
          void saveCanvas({ xml: msg.xml })
        }
      } catch {}
    }
    window.addEventListener('message', onMessage)
    return () => {
      window.removeEventListener('message', onMessage)
      ready.current = false
      exportRequest.current?.finish()
    }
  }, [canvasMode, current?.id])

  const synchronizeCanvas = async (format: 'xml' | 'svg' = 'xml') => {
    if (canvasMode !== 'drawio' || !ready.current) return saves.current
    const snapshot = await captureCanvas(format)
    if (!snapshot) throw new Error('无法读取当前 Draw.io 画布，请稍后重试。')
    return saveCanvas(snapshot)
  }

  const leaveCanvas = async (returnToDocument: boolean) => {
    if (busy) return
    setBusy(true)
    paused.current = true
    try {
      if (!await synchronizeCanvas('svg')) return
      if (returnToDocument) setActiveTab('editor')
      else setCanvasMode('svg')
    } catch (error) {
      showToast(error instanceof Error ? error.message : '无法同步图纸。', 'error')
    } finally {
      paused.current = false
      setBusy(false)
    }
  }

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (inputMode === 'prompt' && prompt.trim().length < 3) {
      showToast('请输入至少 3 个字的架构或流程描述', 'error')
      return
    }
    if (inputMode === 'code' && code.trim().length < 5) {
      showToast('请粘贴需要可视化的代码或 SQL', 'error')
      return
    }
    if (busy || savingCanvas) return
    setBusy(true)
    try {
      const rec = await apiPost<any>('/api/diagrams/generate', {
        prompt: inputMode === 'prompt' ? prompt.trim() : '',
        code: inputMode === 'code' ? code.trim() : '',
        diagram_type: diagramType,
        theme,
        source_module: 'studio',
      })
      useRecord(rec)
      setActiveDiagramId(rec.id)
      setCanvasMode('svg')
      const items = await apiFetch<any[]>('/api/diagrams')
      setList(items || [])
      showToast('已生成标准 Draw.io 架构图与矢量预览', 'success')
    } catch (err: any) {
      showToast(err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const handleRefine = async () => {
    if (!current || busy || refineText.trim().length < 2) return
    setBusy(true)
    paused.current = true
    try {
      if (!await synchronizeCanvas()) return
      const revision = currentRef.current?.updated_at
      const rec = await apiPost<any>(`/api/diagrams/${current.id}/refine`, {
        instruction: refineText.trim(),
        expected_revision: revision,
      })
      useRecord(rec)
      if (canvasMode === 'drawio' && ready.current) {
        postCanvas({ action: 'load', autosave: 1, xml: rec.xml })
      }
      setRefineText('')
      showToast('已根据指令迭代更新图纸', 'success')
    } catch (err: any) {
      showToast(err.message, 'error')
    } finally {
      paused.current = false
      setBusy(false)
    }
  }

  const handleDelete = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation()
    if (busy || savingCanvas) return
    if (!window.confirm('确认删除该图纸？')) return
    await apiFetch(`/api/diagrams/${id}`, { method: 'DELETE' })
    const next = list.filter((x) => x.id !== id)
    setList(next)
    if (current?.id === id) {
      if (next[0]) {
        const rec = await apiFetch<any>(`/api/diagrams/${next[0].id}`)
        useRecord(rec)
        setActiveDiagramId(rec.id)
      } else {
        useRecord(null)
        setActiveDiagramId(null)
      }
    }
    showToast('已删除图纸', 'info')
  }

  return (
    <div className="grid min-w-0 grid-cols-1 gap-4 xl:grid-cols-[340px_minmax(0,1fr)]">
      {/* Left Control & History Column */}
      <div className="space-y-4">
        <form onSubmit={handleGenerate} className="space-y-3 rounded-2xl border border-slate-800 bg-[#0e1524] p-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-bold text-white">
              <Network className="h-4 w-4 text-blue-400" />
              Draw.io 架构绘图
            </h2>
            <div className="flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setInputMode('prompt')}
                className={`rounded px-2 py-0.5 ${inputMode === 'prompt' ? 'bg-blue-600 text-white' : 'text-slate-400'}`}
              >
                自然语言
              </button>
              <button
                type="button"
                onClick={() => setInputMode('code')}
                className={`inline-flex items-center gap-1 rounded px-2 py-0.5 ${inputMode === 'code' ? 'bg-blue-600 text-white' : 'text-slate-400'}`}
              >
                <Code2 className="h-3 w-3" /> 代码/SQL
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 text-xs">
            <select
              value={diagramType}
              onChange={(e) => setDiagramType(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
            >
              {DIAGRAM_TYPES.map((t) => (
                <option key={t.id} value={t.id}>{t.label}</option>
              ))}
            </select>
            <select
              value={theme}
              onChange={(e) => setTheme(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
            >
              {THEMES.map((t) => (
                <option key={t.id} value={t.id}>{t.label}</option>
              ))}
            </select>
          </div>

          {inputMode === 'prompt' ? (
            <textarea
              rows={4}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="描述系统架构、业务流程或硬件框图，如：便携式高频皮肤超声仪硬件系统框图，包含24V供电模块、20-50MHz探头、FPGA波束合成、ARM主控与DICOM上传"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 p-2.5 text-xs text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none"
            />
          ) : (
            <textarea
              rows={5}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="粘贴 Python / TypeScript / SQL / Docker Compose 代码，AI 将自动解析模块与依赖关系生成架构图…"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 p-2.5 font-mono text-xs text-slate-200 placeholder-slate-500 focus:border-blue-500 focus:outline-none"
            />
          )}

          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-blue-600 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
          >
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
            {busy ? '正在生成 Draw.io 架构图…' : '✦ 生成专业架构图'}
          </button>
        </form>

        {/* Iterative AI Refine */}
        {current && (
          <div className="space-y-2 rounded-2xl border border-slate-800 bg-[#0e1524] p-4">
            <h3 className="text-xs font-bold text-slate-200">对话式迭代微调</h3>
            <div className="flex gap-1.5">
              <input
                value={refineText}
                onChange={(e) => setRefineText(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleRefine()}
                placeholder="如：把网关改为 API 网关 / 把风险节点标红"
                className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
              />
              <button
                onClick={handleRefine}
                disabled={busy || refineText.trim().length < 2}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                <Send className="h-3 w-3" /> 更新
              </button>
            </div>
          </div>
        )}

        {/* Diagram Library */}
        <div className="space-y-2 rounded-2xl border border-slate-800 bg-[#0e1524] p-4">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">历史图纸库（{list.length}）</h3>
          <div className="max-h-[300px] space-y-1.5 overflow-y-auto">
            {list.map((item) => (
              <div
                key={item.id}
                onClick={async () => {
                  if (busy || savingCanvas || current?.id === item.id) return
                  setBusy(true)
                  paused.current = true
                  try {
                    if (!await synchronizeCanvas()) return
                    const rec = await apiFetch<DiagramRecord>(`/api/diagrams/${item.id}`)
                    useRecord(rec)
                    setActiveDiagramId(rec.id)
                    setSyncStatus('')
                  } catch (error) {
                    showToast(error instanceof Error ? error.message : '无法打开图纸。', 'error')
                  } finally {
                    paused.current = false
                    setBusy(false)
                  }
                }}
                className={`group flex cursor-pointer items-center justify-between gap-2 rounded-xl border p-2.5 text-xs transition ${
                  current?.id === item.id
                    ? 'border-blue-500 bg-blue-500/10 text-white'
                    : 'border-slate-800 bg-slate-900/50 text-slate-300 hover:border-slate-700'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="truncate font-semibold">{item.title}</div>
                  <div className="mt-0.5 text-[10px] text-slate-400">
                    {item.diagram_type} · {item.node_count} 节点 · 来源：{item.source_module}
                  </div>
                </div>
                <button
                  onClick={(e) => handleDelete(item.id, e)}
                  className="rounded p-1 text-slate-500 opacity-0 hover:bg-rose-500/20 hover:text-rose-400 group-hover:opacity-100"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
            {!list.length && <p className="py-6 text-center text-xs text-slate-500">暂无图纸，左侧输入描述即可一键生成</p>}
          </div>
        </div>
      </div>

      {/* Right Interactive Canvas */}
      <div className="flex min-w-0 flex-col rounded-2xl border border-slate-800 bg-[#0e1524] p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
          <div>
            <h3 className="text-sm font-bold text-white">{current?.title || '架构绘图预览画布'}</h3>
            {current && (
              <p className="text-[11px] text-slate-400">
                类型：{current.diagram_type} ｜ 支持离线矢量预览或进入 Draw.io 画布自由拖拽编辑
              </p>
            )}
            {syncStatus && <p role="status" className="mt-1 text-xs text-slate-300">{syncStatus}</p>}
          </div>
          {current && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <button
                onClick={() => void leaveCanvas(false)}
                disabled={busy}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 font-semibold ${
                  canvasMode === 'svg' ? 'bg-blue-600 text-white' : 'border border-slate-700 text-slate-300'
                }`}
              >
                <Eye className="h-3.5 w-3.5" /> 极速矢量预览
              </button>
              <button
                onClick={() => { setCanvasMode('drawio'); setSyncStatus('') }}
                disabled={busy}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 font-semibold ${
                  canvasMode === 'drawio' ? 'bg-blue-600 text-white' : 'border border-slate-700 text-slate-300'
                }`}
              >
                <Pencil className="h-3.5 w-3.5" /> Draw.io 交互编辑
              </button>
              {activeEditorDocId && (
                <button type="button" onClick={() => void leaveCanvas(true)} disabled={busy} className="rounded-lg bg-emerald-600 px-2.5 py-1.5 font-semibold text-white disabled:opacity-50">
                  保存并返回文档
                </button>
              )}
              <a
                href={`/api/diagrams/${current.id}/export/drawio`}
                className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-emerald-300 hover:bg-emerald-500/20"
              >
                <Download className="h-3.5 w-3.5" /> .drawio
              </a>
              <a
                href={`/api/diagrams/${current.id}/export/svg`}
                download={`${current.title || current.id}.svg`}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-slate-200 hover:border-blue-500"
              >
                <Download className="h-3.5 w-3.5" /> .svg
              </a>
            </div>
          )}
        </div>

        {!current ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 py-28 text-center text-xs text-slate-500">
            <Network className="h-10 w-10 text-slate-700" />
            <div>输入自然语言、粘贴代码/SQL，或从「AI 编辑器」一键生成架构图</div>
          </div>
        ) : canvasMode === 'svg' ? (
          <div className="flex-1 overflow-auto rounded-xl border border-slate-800 bg-white p-4">
            <img className="mx-auto max-w-full" alt={current.title} src={`/api/diagrams/${current.id}/export/svg?v=${encodeURIComponent(current.updated_at)}`} />
          </div>
        ) : (
          <div className="flex-1 overflow-hidden rounded-xl border border-slate-800 bg-white">
            <iframe
              ref={iframeRef}
              key={current.id}
              title="Draw.io 交互编辑"
              src={DRAWIO_URL}
              className={`h-[640px] w-full border-0 ${busy ? 'pointer-events-none opacity-60' : ''}`}
            />
          </div>
        )}
      </div>
    </div>
  )
}
