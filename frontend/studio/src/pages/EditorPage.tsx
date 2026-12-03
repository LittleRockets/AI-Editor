import React, { useEffect, useRef, useState } from 'react'
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  BarChart3,
  Bold,
  CheckSquare,
  ClipboardPaste,
  Copy,
  Download,
  History,
  Italic,
  List,
  ListOrdered,
  Lock,
  Network,
  Palette,
  Plus,
  Quote,
  Redo2,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  Underline,
  Undo2,
  Unlock,
} from 'lucide-react'
import { apiFetch, apiPost } from '../lib/api'
import { useAppStore } from '../store/useAppStore'

const PAPER_THEMES = [
  { id: 'paper-white', label: '经典白纸', bg: '#ffffff', fg: '#0f172a', muted: '#475569' },
  { id: 'paper-warm', label: '暖色护眼', bg: '#faf6ee', fg: '#292524', muted: '#57534e' },
  { id: 'paper-sage', label: '淡绿护眼', bg: '#edf6ef', fg: '#143326', muted: '#3f6254' },
  { id: 'paper-slate', label: '浅灰商务', bg: '#f1f5f9', fg: '#0f172a', muted: '#475569' },
  { id: 'paper-dark', label: '深邃暗夜', bg: '#0f172a', fg: '#e2e8f0', muted: '#94a3b8' },
  { id: 'custom', label: '自定义颜色', bg: '#ffffff', fg: '#0f172a', muted: '#475569' },
]

function isDarkHex(hex: string) {
  const h = (hex || '').replace('#', '')
  if (h.length !== 6) return false
  const r = parseInt(h.slice(0, 2), 16)
  const g = parseInt(h.slice(2, 4), 16)
  const b = parseInt(h.slice(4, 6), 16)
  return (r * 299 + g * 587 + b * 114) / 1000 < 135
}

const PLACEHOLDER_RE = /(\[待补充[:：][^\]\n]+\])/g
const DIAGRAM_IMAGE_URL = /^\/api\/diagrams\/(diag_[\w-]+)\/export\/svg(?:\?|$)/

function renderHighlightedText(text: string, darkPaper: boolean) {
  if (!text) return null
  if (!text.includes('[待补充')) return text
  const parts = text.split(PLACEHOLDER_RE)
  return parts.map((part, idx) =>
    part.startsWith('[待补充') && part.endsWith(']') ? (
      <mark
        key={idx}
        className={`mx-0.5 inline rounded px-1.5 py-0.5 font-semibold ring-1 ${
          darkPaper
            ? 'bg-amber-500/25 text-amber-200 ring-amber-400/60'
            : 'bg-amber-200/90 text-amber-950 ring-amber-500/70'
        }`}
      >
        {part}
      </mark>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    )
  )
}

const makeBlock = (type: string, extra: Record<string, any> = {}) => ({
  id: 'blk_' + Math.random().toString(36).slice(2, 10),
  type,
  level: 2,
  content: '',
  html: '',
  list_style: 'bullet',
  callout_tone: 'info',
  table_data: null,
  chart_data: null,
  chart_style: null,
  chart_url: '',
  image_url: '',
  caption: '',
  width: 'wide',
  align: 'left',
  locked: false,
  ...extra,
})

export const EditorPage: React.FC = () => {
  const { kbs, setKbs, setActiveDiagramId, diagramRevisions, activeEditorDocId, setActiveEditorDocId, setActiveTab, showToast } = useAppStore()
  const [docs, setDocs] = useState<any[]>([])
  const [doc, setDoc] = useState<any>(null)
  const [dirty, setDirty] = useState(false)
  const [saveLabel, setSaveLabel] = useState('已同步')
  const [activeId, setActiveId] = useState<string | null>(null)
  const [editingBlockId, setEditingBlockId] = useState<string | null>(null)
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [selectedChartId, setSelectedChartId] = useState<string | null>(null)
  const [sideTab, setSideTab] = useState<'visual' | 'ai' | 'outline'>('visual')
  const [toolsOpen, setToolsOpen] = useState(false)

  // Document Undo / Redo history stacks
  const undoStackRef = useRef<any[][]>([])
  const redoStackRef = useRef<any[][]>([])
  const [, setHistoryTick] = useState(0)

  // Floating selection-to-chart / diagram popover
  const [selectionPop, setSelectionPop] = useState<{
    text: string
    hasDigits: boolean
    top: number
    left: number
    blockId: string | null
  } | null>(null)
  const [diagramBusy, setDiagramBusy] = useState(false)

  // Matplotlib Chart Studio
  const [chartInput, setChartInput] = useState('')
  const [preferredChartType, setPreferredChartType] = useState<'auto' | 'bar' | 'barh' | 'line' | 'scatter' | 'box' | 'pie'>('auto')
  const [chartBusy, setChartBusy] = useState(false)

  // AI & Ghost Text
  const [ghostEnabled, setGhostEnabled] = useState(true)
  const [ghostSuggestion, setGhostSuggestion] = useState<{ blockId: string; text: string } | null>(null)
  const ghostAbortRef = useRef<AbortController | null>(null)
  const ghostTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [aiInst, setAiInst] = useState('')
  const [rewriteBusy, setRewriteBusy] = useState(false)
  const [pendingDiff, setPendingDiff] = useState<{ blockId: string; after: string; action: string } | null>(null)
  const [saving, setSaving] = useState(false)

  const loadDoc = async (id: string) => {
    const d = await apiFetch<any>(`/api/editor/docs/${id}`)
    if (!d.editor_settings) d.editor_settings = { paper_theme: 'paper-white', custom_bg: '#ffffff' }
    setDoc(d)
    setDirty(false)
    setSaveLabel('已加载')
    setSelectedIds([])
    undoStackRef.current = []
    redoStackRef.current = []
    setHistoryTick((t) => t + 1)
    setActiveId(d.blocks?.[0]?.id || null)
    const firstChart = (d.blocks || []).find((b: any) => b.type === 'chart')
    setSelectedChartId(firstChart?.id || null)
  }

  const refreshDocs = async (selectId?: string) => {
    const list = await apiFetch<any[]>('/api/editor/docs')
    setDocs(list || [])
    const target = selectId || activeEditorDocId || doc?.id || list?.[0]?.id
    if (target) await loadDoc(target)
    if (activeEditorDocId && target === activeEditorDocId) {
      setActiveEditorDocId(null)
    }
  }

  useEffect(() => {
    apiFetch<any[]>('/api/knowledge-bases').then((list) => setKbs(list || [])).catch(() => {})
    refreshDocs().catch((e) => showToast(e.message, 'error'))
    return () => {
      ghostAbortRef.current?.abort()
      if (ghostTimerRef.current) clearTimeout(ghostTimerRef.current)
    }
  }, [])

  const settings = doc?.editor_settings || { paper_theme: 'paper-white', custom_bg: '#ffffff' }
  const themePreset = PAPER_THEMES.find((t) => t.id === settings.paper_theme) || PAPER_THEMES[0]
  const paperBg = settings.paper_theme === 'custom' ? settings.custom_bg || '#ffffff' : themePreset.bg
  const paperDark = isDarkHex(paperBg)
  const paperFg = paperDark ? '#e2e8f0' : themePreset.fg
  const paperMuted = paperDark ? '#94a3b8' : themePreset.muted

  const updateDoc = (updater: (prev: any) => any, recordHistory = true) => {
    setDirty(true)
    setSaveLabel('有未保存更改')
    setDoc((prev: any) => {
      if (!prev) return prev
      const next = updater(prev)
      if (recordHistory && prev.blocks && next?.blocks) {
        const prevJson = JSON.stringify(prev.blocks)
        const nextJson = JSON.stringify(next.blocks)
        if (prevJson !== nextJson) {
          undoStackRef.current.push(JSON.parse(prevJson))
          if (undoStackRef.current.length > 40) undoStackRef.current.shift()
          redoStackRef.current = []
          setHistoryTick((t) => t + 1)
        }
      }
      return next
    })
  }

  const handleUndo = () => {
    if (!undoStackRef.current.length) return
    const prevBlocks = undoStackRef.current.pop()!
    setDoc((cur: any) => {
      if (!cur) return cur
      redoStackRef.current.push(JSON.parse(JSON.stringify(cur.blocks || [])))
      return { ...cur, blocks: prevBlocks }
    })
    setDirty(true)
    setSaveLabel('已撤销 (Ctrl+Z)')
    setHistoryTick((t) => t + 1)
  }

  const handleRedo = () => {
    if (!redoStackRef.current.length) return
    const nextBlocks = redoStackRef.current.pop()!
    setDoc((cur: any) => {
      if (!cur) return cur
      undoStackRef.current.push(JSON.parse(JSON.stringify(cur.blocks || [])))
      return { ...cur, blocks: nextBlocks }
    })
    setDirty(true)
    setSaveLabel('已重做 (Ctrl+Y)')
    setHistoryTick((t) => t + 1)
  }

  const focusBlockAtEnd = (blkId: string) => {
    setTimeout(() => {
      const el = document.getElementById(`ed-edit-${blkId}`)
      if (!el) return
      el.focus()
      const range = document.createRange()
      range.selectNodeContents(el)
      range.collapse(false)
      const sel = window.getSelection()
      sel?.removeAllRanges()
      sel?.addRange(range)
    }, 25)
  }

  const deleteBlockAndFocusPrev = (blkId: string) => {
    const blocks = doc?.blocks || []
    const idx = blocks.findIndex((b: any) => b.id === blkId)
    if (idx < 0) return
    if (blocks.length <= 1) {
      updateDoc((prev) => ({
        ...prev,
        blocks: prev.blocks.map((b: any) => (b.id === blkId ? { ...b, content: '' } : b)),
      }))
      return
    }
    const prevBlk = blocks[Math.max(0, idx - 1)]
    updateDoc((prev) => ({
      ...prev,
      blocks: prev.blocks.filter((b: any) => b.id !== blkId),
    }))
    setSelectedIds((ids) => ids.filter((id) => id !== blkId))
    if (prevBlk) {
      setActiveId(prevBlk.id)
      focusBlockAtEnd(prevBlk.id)
    }
  }

  const toggleBlockSelect = (blkId: string, shiftKey: boolean) => {
    const blocks = doc?.blocks || []
    if (shiftKey && activeId) {
      const i1 = blocks.findIndex((b: any) => b.id === activeId)
      const i2 = blocks.findIndex((b: any) => b.id === blkId)
      if (i1 >= 0 && i2 >= 0) {
        const [s, e] = i1 <= i2 ? [i1, i2] : [i2, i1]
        const rangeIds = blocks.slice(s, e + 1).map((b: any) => b.id)
        setSelectedIds((prev) => Array.from(new Set([...prev, ...rangeIds])))
        return
      }
    }
    setSelectedIds((prev) =>
      prev.includes(blkId) ? prev.filter((id) => id !== blkId) : [...prev, blkId]
    )
  }

  const deleteSelectedBlocks = () => {
    if (!selectedIds.length) return
    const removeSet = new Set(selectedIds)
    updateDoc((prev) => {
      const next = prev.blocks.filter((b: any) => !removeSet.has(b.id))
      return { ...prev, blocks: next.length ? next : [makeBlock('paragraph')] }
    })
    setSelectedIds([])
    showToast(`已删除所选 ${removeSet.size} 个段落（可按 Ctrl+Z 撤销）`, 'info')
  }

  const copySelectedBlocks = async () => {
    const blocks = (doc?.blocks || []).filter((b: any) => selectedIds.includes(b.id))
    const text = blocks.map((b: any) => b.content || '').filter(Boolean).join('\n\n')
    if (!text) return
    try {
      await navigator.clipboard.writeText(text)
      showToast(`已复制所选 ${blocks.length} 段文字`, 'success')
    } catch {
      showToast('浏览器拒绝写入剪贴板，请使用 Ctrl+C 复制', 'error')
    }
  }

  const pasteTextAtBlock = (rawText: string, targetBlockId: string | null) => {
    const normalized = (rawText || '').replace(/\r\n/g, '\n').trim()
    if (!normalized) return
    const lines = normalized
      .split(/\n+/)
      .map((ln) => ln.trim())
      .filter(Boolean)
    if (!lines.length) return

    const newBlocks = lines.map((ln) => {
      const hm = ln.match(/^(#{1,4})\s+(.+)$/)
      if (hm) return makeBlock('heading', { level: hm[1].length, content: hm[2].trim() })
      const bm = ln.match(/^[-*•]\s+(.+)$/)
      if (bm) return makeBlock('list', { list_style: 'bullet', content: bm[1].trim() })
      return makeBlock('paragraph', { content: ln })
    })

    updateDoc((prev) => {
      const idx = prev.blocks.findIndex((b: any) => b.id === targetBlockId)
      const nextBlocks = [...prev.blocks]
      if (idx >= 0 && !String(nextBlocks[idx].content || '').trim() && nextBlocks[idx].type === 'paragraph') {
        nextBlocks.splice(idx, 1, ...newBlocks)
      } else {
        nextBlocks.splice(idx >= 0 ? idx + 1 : nextBlocks.length, 0, ...newBlocks)
      }
      return { ...prev, blocks: nextBlocks }
    })
    const lastId = newBlocks[newBlocks.length - 1].id
    setActiveId(lastId)
    focusBlockAtEnd(lastId)
    showToast(`已粘贴 ${newBlocks.length} 个段落（Ctrl+Z 可撤销）`, 'success')
  }

  const handleToolbarPaste = async () => {
    try {
      const clip = await navigator.clipboard.readText()
      if (clip && clip.trim()) {
        pasteTextAtBlock(clip, activeId)
        return
      }
    } catch {}
    const fallback = window.prompt('浏览器未授予自动读取剪贴板权限，请在此粘贴文本（支持多行）：', '')
    if (fallback && fallback.trim()) {
      pasteTextAtBlock(fallback, activeId)
    }
  }

  useEffect(() => {
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setSelectedIds([])
        setSelectionPop(null)
        return
      }
      const mod = e.ctrlKey || e.metaKey
      if (mod && e.key.toLowerCase() === 'z' && !e.shiftKey) {
        if (undoStackRef.current.length > 0) {
          e.preventDefault()
          handleUndo()
        }
      } else if (mod && (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey))) {
        if (redoStackRef.current.length > 0) {
          e.preventDefault()
          handleRedo()
        }
      }
    }
    window.addEventListener('keydown', onGlobalKeyDown)
    return () => window.removeEventListener('keydown', onGlobalKeyDown)
  }, [])

  const triggerGhostStream = async (targetDoc: any, blk: any, heading: string) => {
    if (!ghostEnabled || !targetDoc) return
    ghostAbortRef.current?.abort()
    const ctrl = new AbortController()
    ghostAbortRef.current = ctrl
    setGhostSuggestion({ blockId: blk.id, text: '' })
    try {
      const outline = (targetDoc.blocks || []).filter((b: any) => b.type === 'heading').map((b: any) => b.content).slice(0, 25)
      const resp = await fetch('/api/editor/ghost-stream', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        signal: ctrl.signal,
        body: JSON.stringify({
          doc_id: targetDoc.id,
          block_id: blk.id,
          heading,
          prefix: blk.content || '',
          outline,
          surrounding: '',
          kb_id: targetDoc.kb_id || null,
        }),
      })
      if (!resp.ok || !resp.body) return
      const reader = resp.body.getReader()
      const dec = new TextDecoder()
      let buf = '', acc = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const parts = buf.split('\n\n')
        buf = parts.pop() || ''
        for (const part of parts) {
          const m = part.match(/data:\s*(.*)/)
          if (!m) continue
          try {
            const obj = JSON.parse(m[1])
            if (obj.text) {
              acc += obj.text
              setGhostSuggestion({ blockId: blk.id, text: acc })
            }
          } catch {}
        }
      }
    } catch {}
  }

  const acceptGhost = (blkId: string) => {
    if (!ghostSuggestion || ghostSuggestion.blockId !== blkId || !ghostSuggestion.text) return
    const textToAdd = ghostSuggestion.text
    setGhostSuggestion(null)
    updateDoc((prev) => ({
      ...prev,
      blocks: prev.blocks.map((b: any) => (b.id === blkId ? { ...b, content: (b.content || '') + textToAdd } : b)),
    }))
  }

  const insertAfterBlock = (afterBlockId: string | null, blk: any, autoGhostHeading?: string) => {
    let nextDocSnap: any = null
    updateDoc((prev) => {
      const idx = prev.blocks.findIndex((b: any) => b.id === afterBlockId)
      const nextBlocks = [...prev.blocks]
      nextBlocks.splice(idx >= 0 ? idx + 1 : nextBlocks.length, 0, blk)
      nextDocSnap = { ...prev, blocks: nextBlocks }
      return nextDocSnap
    })
    setActiveId(blk.id)
    setTimeout(() => {
      const node = document.getElementById(`ed-edit-${blk.id}`)
      if (node) node.focus()
      if (autoGhostHeading && nextDocSnap) {
        triggerGhostStream(nextDocSnap, blk, autoGhostHeading)
      }
    }, 40)
  }

  const saveDoc = async (snapshotReason: string | null = null) => {
    if (!doc || saving) return false
    setSaving(true)
    try {
      const saved = await apiPost<any>(
        `/api/editor/docs/${doc.id}`,
        {
          title: doc.title?.trim() || '未命名文档',
          kb_id: doc.kb_id || null,
          blocks: doc.blocks,
          editor_settings: doc.editor_settings,
          snapshot_reason: snapshotReason,
        },
        'PUT'
      )
      setDoc(saved)
      setDirty(false)
      setSaveLabel(`已保存 ${(saved.updated_at || '').slice(11, 19)}`)
      apiFetch<any[]>('/api/editor/docs').then((list) => setDocs(list || [])).catch(() => {})
      showToast(snapshotReason ? '已保存并创建版本快照' : '文档已保存', 'success')
      return true
    } catch (e: any) {
      showToast(e.message, 'error')
      return false
    } finally {
      setSaving(false)
    }
  }

  const openDrawio = async (id: string) => {
    if (!doc || saving || (dirty && !(await saveDoc()))) return
    setActiveEditorDocId(doc.id)
    setActiveDiagramId(id)
    setActiveTab('diagrams')
  }

  const generateChartFromText = async (
    rawText: string,
    explicitType?: 'bar' | 'barh' | 'line' | 'scatter' | 'box' | 'pie',
    insertAfterId?: string | null
  ) => {
    if (!doc || rawText.trim().length < 2) {
      showToast('请框选或输入包含数字的文本，AI 将自动分析并绘制 Matplotlib 图表', 'error')
      return
    }
    setChartBusy(true)
    setSelectionPop(null)
    try {
      const payload: Record<string, any> = {
        doc_id: doc.id,
        selection_text: rawText.trim(),
      }
      if (explicitType) {
        payload.preferred_type = explicitType
      }
      const res = await apiPost<any>('/api/editor/charts/from-selection', payload)
      const blk = makeBlock('chart', {
        chart_data: res.chart_data,
        chart_style: res.chart_style,
        chart_url: res.chart_url,
        caption: res.chart_style?.title || '数据图表',
      })
      insertAfterBlock(insertAfterId ?? activeId, blk)
      setSelectedChartId(blk.id)
      setSideTab('visual')
      const typeLabels: Record<string, string> = {
        bar: '柱状图',
        barh: '水平条形图',
        line: '折线图',
        scatter: '散点图',
        box: '箱线图',
        pie: '饼图',
      }
      const chosen = typeLabels[res.chart_style?.chart_type] || res.chart_style?.chart_type || '图表'
      showToast(`AI 已自动分析数据并生成 Matplotlib ${chosen}，可在右侧实时编辑`, 'success')
    } catch (e: any) {
      showToast(e.message, 'error')
    } finally {
      setChartBusy(false)
    }
  }

  const generateDiagramFromText = async (rawText: string, insertAfterId?: string | null) => {
    if (!doc || rawText.trim().length < 4) return
    setDiagramBusy(true)
    setSelectionPop(null)
    try {
      const rec = await apiPost<any>('/api/diagrams/generate', {
        prompt: rawText.trim(),
        diagram_type: 'auto',
        theme: 'medical',
        source_module: 'editor',
      })
      const blk = makeBlock('image', {
        image_url: `/api/diagrams/${rec.id}/export/svg`,
        caption: `${rec.title}（Draw.io 矢量图）`,
        diagram_id: rec.id,
      })
      insertAfterBlock(insertAfterId ?? activeId, blk)
      setActiveDiagramId(rec.id)
      showToast('已生成 Draw.io 流程图/架构图并插入文档，可前往「架构绘图」工坊精修', 'success')
    } catch (e: any) {
      showToast(e.message, 'error')
    } finally {
      setDiagramBusy(false)
    }
  }

  const handlePaperSelection = () => {
    const sel = window.getSelection()
    const txt = sel?.toString().trim() || ''
    const hasDigits = /\d/.test(txt)
    if (!sel || sel.rangeCount === 0 || (!hasDigits && txt.length < 8) || txt.length < 4) {
      setSelectionPop(null)
      return
    }
    const range = sel.getRangeAt(0)
    const rect = range.getBoundingClientRect()
    if (rect.width === 0 && rect.height === 0) {
      setSelectionPop(null)
      return
    }
    setSelectionPop({
      text: txt,
      hasDigits,
      top: rect.top,
      left: rect.left + rect.width / 2,
      blockId: activeId,
    })
  }

  const selectedChartBlk =
    doc?.blocks?.find((b: any) => b.id === selectedChartId && b.type === 'chart') ||
    doc?.blocks?.find((b: any) => b.type === 'chart') ||
    null

  const rerenderSelectedChart = async (nextStyle: any) => {
    if (!doc || !selectedChartBlk) return
    setChartBusy(true)
    try {
      const res = await apiPost<any>('/api/editor/charts/render', {
        doc_id: doc.id,
        chart_data: selectedChartBlk.chart_data,
        chart_style: nextStyle,
      })
      updateDoc((prev) => ({
        ...prev,
        blocks: prev.blocks.map((b: any) =>
          b.id === selectedChartBlk.id
            ? { ...b, chart_style: res.chart_style, chart_url: res.chart_url, caption: nextStyle.title || b.caption }
            : b
        ),
      }))
      showToast('Matplotlib 图表已实时重绘', 'success')
    } catch (e: any) {
      showToast(e.message, 'error')
    } finally {
      setChartBusy(false)
    }
  }

  const runRewrite = async (action: string, label: string) => {
    if (rewriteBusy) return
    let blk = doc?.blocks?.find((b: any) => b.id === activeId)
    if (!blk || !String(blk.content || '').trim()) {
      blk = (doc?.blocks || []).find((b: any) => ['paragraph', 'heading', 'list', 'quote', 'callout'].includes(b.type) && String(b.content || '').trim())
      if (blk) setActiveId(blk.id)
    }
    if (!blk || !String(blk.content || '').trim()) {
      showToast('请先在左侧点击一段包含文字的正文', 'error')
      return
    }
    setRewriteBusy(true)
    try {
      const res = await apiPost<{ suggested?: string; rewritten?: string }>('/api/editor/rewrite', {
        content: blk.content,
        action,
        instruction: aiInst,
        context: doc?.title || '',
      })
      const rewrittenText = (res.suggested || res.rewritten || '').trim()
      if (!rewrittenText) {
        showToast('AI 未返回改写内容，请重试', 'error')
        return
      }
      setPendingDiff({ blockId: blk.id, after: rewrittenText, action: label })
      showToast(`已生成「${label}」改写建议，请在右侧预览确认`, 'success')
    } catch (e: any) {
      showToast(e.message, 'error')
    } finally {
      setRewriteBusy(false)
    }
  }

  return (
    <div className="min-w-0 w-full space-y-3 overflow-x-clip">
      {/* Top Bar */}
      <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-800 bg-[#0e1524] p-3">
        <select
          value={doc?.id || ''}
          onChange={(e) => e.target.value && loadDoc(e.target.value)}
          className="max-w-[180px] rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
        >
          {docs.map((d) => (
            <option key={d.id} value={d.id}>{d.title}</option>
          ))}
        </select>
        <button
          onClick={async () => {
            const title = window.prompt('输入新文档标题：', '未命名共创文档')
            if (!title?.trim()) return
            const created = await apiPost<any>('/api/editor/docs', { title: title.trim() })
            await refreshDocs(created.id)
          }}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 hover:border-blue-500"
        >
          <Plus className="h-3.5 w-3.5" /> 新建
        </button>
        <button
          onClick={async () => {
            try {
              const demo = await apiPost<any>('/api/editor/docs/seed-showcase', {})
              await refreshDocs(demo.id)
              showToast('已载入预置全功能演示文档', 'success')
            } catch (e: any) {
              showToast(e.message, 'error')
            }
          }}
          className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1.5 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/20"
          title="打开或重置预置的全功能交互演示文档"
        >
          <Sparkles className="h-3.5 w-3.5" /> 全功能演示文档
        </button>
        <input
          value={doc?.title || ''}
          onChange={(e) => updateDoc((prev) => ({ ...prev, title: e.target.value }))}
          placeholder="点击直接修改文档标题…"
          className="min-w-[160px] flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm font-bold text-white"
        />
        <select
          value={doc?.kb_id || ''}
          onChange={(e) => updateDoc((prev) => ({ ...prev, kb_id: e.target.value || null }))}
          className="max-w-[175px] rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-blue-300"
        >
          <option value="">不挂载知识库</option>
          {kbs.map((k) => (
            <option key={k.id} value={k.id}>知识库：{k.name}</option>
          ))}
        </select>
        <span className={`text-[11px] ${dirty ? 'text-amber-300' : 'text-slate-400'}`}>{saveLabel}</span>
        <button onClick={() => saveDoc(null)} disabled={saving} className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-500">
          <Save className="h-3.5 w-3.5" /> {saving ? '保存中…' : '保存'}
        </button>
        {doc && (
          <div className="flex gap-1">
            {(['md', 'docx', 'pdf'] as const).map((fmt) => (
              <a key={fmt} href={`/api/editor/docs/${doc.id}/export/${fmt}`} className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2 py-1.5 text-xs uppercase text-slate-300 hover:border-blue-500">
                <Download className="h-3 w-3" /> {fmt}
              </a>
            ))}
          </div>
        )}
      </div>

      {/* Fixed 2-Column Workspace */}
      <div className="grid min-w-0 w-full grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_390px]">
        {/* LEFT COLUMN */}
        <div className="min-w-0 space-y-2.5">
          <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-slate-800 bg-[#0e1524] p-2 text-xs">
            <button
              onClick={handleUndo}
              disabled={!undoStackRef.current.length}
              className="rounded p-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-35"
              title="撤销 (Ctrl+Z)"
            >
              <Undo2 className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={handleRedo}
              disabled={!redoStackRef.current.length}
              className="rounded p-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-35"
              title="重做 (Ctrl+Y)"
            >
              <Redo2 className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={handleToolbarPaste}
              className="inline-flex items-center gap-1 rounded px-2 py-1 text-emerald-300 hover:bg-slate-800"
              title="粘贴剪贴板文本（自动拆分多段落）"
            >
              <ClipboardPaste className="h-3.5 w-3.5" /> 粘贴
            </button>
            <span className="mx-1 h-4 w-px bg-slate-700" />
            {[1, 2, 3, 4].map((lv) => (
              <button key={lv} onClick={() => insertAfterBlock(activeId, makeBlock('heading', { level: lv }))} className="rounded px-2 py-1 font-bold text-slate-200 hover:bg-slate-800">
                H{lv}
              </button>
            ))}
            <span className="mx-1 h-4 w-px bg-slate-700" />
            <button onMouseDown={(e) => { e.preventDefault(); document.execCommand('bold') }} className="rounded p-1.5 text-slate-200 hover:bg-slate-800" title="加粗"><Bold className="h-3.5 w-3.5" /></button>
            <button onMouseDown={(e) => { e.preventDefault(); document.execCommand('italic') }} className="rounded p-1.5 text-slate-200 hover:bg-slate-800" title="斜体"><Italic className="h-3.5 w-3.5" /></button>
            <button onMouseDown={(e) => { e.preventDefault(); document.execCommand('underline') }} className="rounded p-1.5 text-slate-200 hover:bg-slate-800" title="下划线"><Underline className="h-3.5 w-3.5" /></button>
            <span className="mx-1 h-4 w-px bg-slate-700" />
            <button onClick={() => insertAfterBlock(activeId, makeBlock('list', { list_style: 'bullet', content: '要点一\n要点二' }))} className="rounded p-1.5 text-slate-200 hover:bg-slate-800" title="无序列表"><List className="h-3.5 w-3.5" /></button>
            <button onClick={() => insertAfterBlock(activeId, makeBlock('list', { list_style: 'ordered', content: '第一步\n第二步' }))} className="rounded p-1.5 text-slate-200 hover:bg-slate-800" title="有序列表"><ListOrdered className="h-3.5 w-3.5" /></button>
            <button onClick={() => insertAfterBlock(activeId, makeBlock('quote', { content: '关键引述内容…' }))} className="rounded p-1.5 text-slate-200 hover:bg-slate-800" title="引用"><Quote className="h-3.5 w-3.5" /></button>
            <button onClick={() => insertAfterBlock(activeId, makeBlock('callout', { callout_tone: 'info', content: '重点强调提示：…' }))} className="rounded px-2 py-1 text-blue-300 hover:bg-slate-800">💡 强调框</button>
            <button onClick={() => insertAfterBlock(activeId, makeBlock('table', { table_data: { headers: ['项目', '2025年', '2026年'], rows: [['样本 A', '82', '96'], ['样本 B', '74', '89']] } }))} className="rounded px-2 py-1 text-slate-200 hover:bg-slate-800">⊞ 表格</button>
            <span className="mx-1 h-4 w-px bg-slate-700" />
            {(['left', 'center', 'right'] as const).map((al) => (
              <button
                key={al}
                onClick={() => updateDoc((prev) => ({
                  ...prev,
                  blocks: prev.blocks.map((b: any) => (b.id === activeId ? { ...b, align: al } : b)),
                }))}
                className="rounded p-1.5 text-slate-300 hover:bg-slate-800"
              >
                {al === 'left' ? <AlignLeft className="h-3.5 w-3.5" /> : al === 'center' ? <AlignCenter className="h-3.5 w-3.5" /> : <AlignRight className="h-3.5 w-3.5" />}
              </button>
            ))}
            <div className="ml-auto flex items-center gap-1.5">
              <Palette className="h-3.5 w-3.5 text-slate-400" />
              <select
                value={settings.paper_theme}
                onChange={(e) => updateDoc((prev) => ({ ...prev, editor_settings: { ...settings, paper_theme: e.target.value } }))}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
              >
                {PAPER_THEMES.map((t) => (
                  <option key={t.id} value={t.id}>{t.label}</option>
                ))}
              </select>
              <input
                type="color"
                value={settings.custom_bg || '#ffffff'}
                onChange={(e) => updateDoc((prev) => ({ ...prev, editor_settings: { ...settings, paper_theme: 'custom', custom_bg: e.target.value } }))}
                className="h-6 w-6 cursor-pointer rounded border border-slate-700 bg-transparent"
              />
            </div>
          </div>

          {/* Multi-Block Selection Bar */}
          {selectedIds.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-blue-500/40 bg-blue-500/10 px-3.5 py-2 text-xs text-blue-200">
              <div className="flex items-center gap-2 font-semibold">
                <CheckSquare className="h-4 w-4 text-blue-400" />
                已多选 {selectedIds.length} 个段落（支持 Shift+点击 连续多选）
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  onClick={() => setSelectedIds((doc?.blocks || []).map((b: any) => b.id))}
                  className="rounded-lg border border-blue-400/40 px-2.5 py-1 hover:bg-blue-500/20"
                >
                  全选
                </button>
                <button
                  onClick={copySelectedBlocks}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 hover:border-blue-500"
                >
                  <Copy className="h-3 w-3" /> 复制所选
                </button>
                <button
                  onClick={deleteSelectedBlocks}
                  className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-2.5 py-1 font-semibold text-white hover:bg-rose-500"
                >
                  <Trash2 className="h-3 w-3" /> 批量删除
                </button>
                <button
                  onClick={() => setSelectedIds([])}
                  className="rounded-lg px-2 py-1 text-slate-400 hover:text-white"
                >
                  取消选择 (Esc)
                </button>
              </div>
            </div>
          )}

          {/* Continuous Word-like Paper */}
          <div className="min-w-0 w-full overflow-hidden rounded-2xl border border-slate-800 bg-slate-950/60 p-3 sm:p-4">
            <div
              onMouseUp={handlePaperSelection}
              onKeyUp={handlePaperSelection}
              className="min-h-[620px] min-w-0 w-full rounded-xl px-6 py-8 shadow-xl transition-colors sm:px-10"
              style={{
                backgroundColor: paperBg,
                color: paperFg,
                fontFamily: '"SimSun", "宋体", "STSong", "Noto Serif CJK SC", serif',
              }}
            >
                  {(doc?.blocks || []).map((blk: any) => {
                    const ghost = ghostSuggestion && ghostSuggestion.blockId === blk.id ? ghostSuggestion.text : ''
                    const isSelected = selectedIds.includes(blk.id)
                    const linkedDiagram = blk.diagram_id || DIAGRAM_IMAGE_URL.exec(blk.image_url || '')?.[1]
                    const revision = linkedDiagram && diagramRevisions[linkedDiagram]
                    const imageUrl = linkedDiagram && revision ? `/api/diagrams/${linkedDiagram}/export/svg?v=${encodeURIComponent(revision)}` : blk.image_url
                return (
                  <div
                    key={blk.id}
                    id={`ed-block-${blk.id}`}
                    onClick={(e) => {
                      if (e.ctrlKey || e.metaKey || e.shiftKey) {
                        toggleBlockSelect(blk.id, e.shiftKey)
                      }
                      setActiveId(blk.id)
                      if (blk.type === 'chart') {
                        setSelectedChartId(blk.id)
                        setSideTab('visual')
                      }
                    }}
                    style={{ textAlign: blk.align || 'left' }}
                    className={`group relative min-w-0 rounded-lg pl-9 pr-2 py-1 transition ${blk.locked ? 'border-l-2 border-amber-500/80' : ''} ${isSelected ? 'bg-blue-500/12 ring-1 ring-blue-500/50' : ''}`}
                  >
                    <div className={`absolute left-0 top-1.5 flex flex-col items-center gap-1 transition ${isSelected ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'}`}>
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => toggleBlockSelect(blk.id, (e.nativeEvent as MouseEvent).shiftKey)}
                        title="多选此段（Shift+点击可连选）"
                        className="h-3.5 w-3.5 cursor-pointer accent-blue-600"
                      />
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          updateDoc((prev) => ({
                            ...prev,
                            blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, locked: !b.locked } : b)),
                          }))
                        }}
                        className="rounded bg-slate-900/80 p-1 text-slate-200 hover:bg-blue-600"
                        title={blk.locked ? '解锁' : '锁定'}
                      >
                        {blk.locked ? <Lock className="h-3 w-3 text-amber-400" /> : <Unlock className="h-3 w-3" />}
                      </button>
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          deleteBlockAndFocusPrev(blk.id)
                        }}
                        className="rounded bg-slate-900/80 p-1 text-slate-300 hover:bg-rose-600 hover:text-white"
                        title="删除（空行直接按 Backspace 也可删除）"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>

                    {blk.type === 'heading' && (
                      <div
                        id={`ed-edit-${blk.id}`}
                        contentEditable
                        suppressContentEditableWarning
                        onFocus={() => setEditingBlockId(blk.id)}
                        onKeyDown={(e) => {
                          if (e.key === 'Backspace' && !e.nativeEvent.isComposing && e.currentTarget.innerText.replace(/\n/g, '').trim() === '') {
                            e.preventDefault()
                            deleteBlockAndFocusPrev(blk.id)
                            return
                          }
                          if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                            e.preventDefault()
                            const curTitle = e.currentTarget.innerText.trim()
                            updateDoc((prev) => ({
                              ...prev,
                              blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, content: curTitle } : b)),
                            }))
                            insertAfterBlock(blk.id, makeBlock('paragraph'), curTitle || '本节正文')
                          }
                        }}
                        onPaste={(e) => {
                          const plain = e.clipboardData?.getData('text/plain') || ''
                          if (!plain) return
                          e.preventDefault()
                          if (plain.includes('\n')) {
                            pasteTextAtBlock(plain, blk.id)
                          } else {
                            document.execCommand('insertText', false, plain)
                          }
                        }}
                        onBlur={(e) => {
                          setEditingBlockId((cur) => (cur === blk.id ? null : cur))
                          const txt = e.currentTarget.innerText
                          updateDoc((prev) => ({
                            ...prev,
                            blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, content: txt } : b)),
                          }))
                        }}
                        className={`outline-none font-extrabold break-words ${
                          blk.level === 1
                            ? 'mt-4 mb-2 border-b border-slate-400/30 pb-1.5 text-2xl'
                            : blk.level === 2
                              ? 'mt-4 mb-1.5 text-xl'
                              : blk.level === 3
                                ? 'mt-3 mb-1 text-lg'
                                : 'mt-2 mb-1 text-base opacity-85'
                        }`}
                      >
                        {editingBlockId === blk.id ? blk.content : renderHighlightedText(blk.content, paperDark)}
                      </div>
                    )}

                    {(blk.type === 'paragraph' || blk.type === 'quote' || blk.type === 'callout' || blk.type === 'list' || blk.type === 'code') && (
                      <div>
                        <div
                          id={`ed-edit-${blk.id}`}
                          contentEditable
                          suppressContentEditableWarning
                          onFocus={() => setEditingBlockId(blk.id)}
                          onInput={(e) => {
                            const txt = e.currentTarget.innerText
                            if (ghost) setGhostSuggestion(null)
                            if (ghostEnabled && blk.type === 'paragraph' && txt.trim().length >= 12) {
                              if (ghostTimerRef.current) clearTimeout(ghostTimerRef.current)
                              ghostTimerRef.current = setTimeout(() => {
                                triggerGhostStream(doc, { ...blk, content: txt }, '')
                              }, 900)
                            }
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Backspace' && !e.nativeEvent.isComposing && e.currentTarget.innerText.replace(/\n/g, '').trim() === '') {
                              e.preventDefault()
                              deleteBlockAndFocusPrev(blk.id)
                              return
                            }
                            if (ghost && e.key === 'Tab') {
                              e.preventDefault()
                              acceptGhost(blk.id)
                              return
                            }
                            if (ghost && e.key === 'Escape') {
                              e.preventDefault()
                              setGhostSuggestion(null)
                              return
                            }
                            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && blk.type === 'paragraph') {
                              e.preventDefault()
                              const txt = e.currentTarget.innerText
                              updateDoc((prev) => ({
                                ...prev,
                                blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, content: txt } : b)),
                              }))
                              insertAfterBlock(blk.id, makeBlock('paragraph'))
                            }
                          }}
                          onPaste={(e) => {
                            const plain = e.clipboardData?.getData('text/plain') || ''
                            if (!plain) return
                            e.preventDefault()
                            if (plain.includes('\n')) {
                              pasteTextAtBlock(plain, blk.id)
                            } else {
                              document.execCommand('insertText', false, plain)
                            }
                          }}
                          onBlur={(e) => {
                            setEditingBlockId((cur) => (cur === blk.id ? null : cur))
                            const txt = e.currentTarget.innerText
                            const h = e.currentTarget.innerHTML
                            updateDoc((prev) => ({
                              ...prev,
                              blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, content: txt, html: h } : b)),
                            }))
                          }}
                          className={`outline-none whitespace-pre-wrap break-words leading-relaxed ${
                            blk.type === 'quote'
                              ? 'my-2 border-l-4 border-blue-500 bg-blue-500/10 px-4 py-2 text-sm'
                              : blk.type === 'callout'
                                ? 'my-2 rounded-lg border border-blue-500/35 bg-blue-500/10 px-4 py-2.5 text-sm'
                                : blk.type === 'code'
                                  ? 'my-2 overflow-x-auto rounded-lg bg-slate-900 p-3 font-mono text-xs text-slate-100'
                                  : blk.type === 'list'
                                    ? 'my-1 border-l-2 border-dashed border-slate-400/40 pl-4 text-[15px]'
                                    : 'my-1 text-[15px]'
                          }`}
                        >
                          {editingBlockId === blk.id || blk.type === 'code'
                            ? blk.content
                            : renderHighlightedText(blk.content, paperDark)}
                        </div>
                        {ghost && (
                          <div className="mt-1 flex flex-wrap items-center gap-2 rounded-lg border border-dashed border-blue-400/50 bg-blue-500/10 px-3 py-1.5 text-xs italic" style={{ color: paperMuted }}>
                            <span className="flex-1 not-italic leading-relaxed">{renderHighlightedText(ghost, paperDark)}</span>
                            <button onClick={() => acceptGhost(blk.id)} className="rounded bg-blue-600 px-2 py-0.5 text-[11px] not-italic font-semibold text-white">Tab 采纳</button>
                            <button onClick={() => setGhostSuggestion(null)} className="text-[11px] not-italic opacity-70 hover:opacity-100">Esc 取消</button>
                          </div>
                        )}
                      </div>
                    )}

                    {blk.type === 'divider' && <hr className="my-4 border-slate-400/40" />}

                    {blk.type === 'table' && blk.table_data && (
                      <div className="my-3 max-w-full space-y-1.5 overflow-x-auto">
                        <div className="flex gap-1.5 text-[11px]">
                          <button
                            onClick={() => {
                              const td = blk.table_data
                              const nextTd = { ...td, rows: [...td.rows, td.headers.map(() => '')] }
                              updateDoc((prev) => ({ ...prev, blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, table_data: nextTd } : b)) }))
                            }}
                            className="rounded border border-slate-400/40 px-2 py-0.5 opacity-80 hover:opacity-100"
                          >
                            + 行
                          </button>
                          <button
                            onClick={() => {
                              const td = blk.table_data
                              const nextTd = { headers: [...td.headers, '新列'], rows: td.rows.map((r: string[]) => [...r, '']) }
                              updateDoc((prev) => ({ ...prev, blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, table_data: nextTd } : b)) }))
                            }}
                            className="rounded border border-slate-400/40 px-2 py-0.5 opacity-80 hover:opacity-100"
                          >
                            + 列
                          </button>
                          <button
                            onClick={() => {
                              const td = blk.table_data
                              const tsv = [td.headers.join('\t'), ...td.rows.map((r: string[]) => r.join('\t'))].join('\n')
                              generateChartFromText(tsv)
                            }}
                            className="rounded border border-blue-500/50 bg-blue-500/10 px-2 py-0.5 font-semibold text-blue-600"
                          >
                            📊 表格转 Matplotlib 图表
                          </button>
                        </div>
                        <table className="w-full border-collapse text-xs">
                          <thead>
                            <tr>
                              {(blk.table_data.headers || []).map((h: string, ci: number) => (
                                <th
                                  key={ci}
                                  contentEditable
                                  suppressContentEditableWarning
                                  onBlur={(e) => {
                                    const nextH = [...blk.table_data.headers]
                                    nextH[ci] = e.currentTarget.innerText
                                    updateDoc((prev) => ({ ...prev, blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, table_data: { ...b.table_data, headers: nextH } } : b)) }))
                                  }}
                                  className="border border-slate-400/40 bg-slate-500/10 px-3 py-1.5 font-bold outline-none"
                                >
                                  {h}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {(blk.table_data.rows || []).map((r: string[], ri: number) => (
                              <tr key={ri}>
                                {r.map((cell, ci) => (
                                  <td
                                    key={ci}
                                    contentEditable
                                    suppressContentEditableWarning
                                    onBlur={(e) => {
                                      const nextR = blk.table_data.rows.map((row: string[], idx: number) =>
                                        idx === ri ? row.map((c, j) => (j === ci ? e.currentTarget.innerText : c)) : row
                                      )
                                      updateDoc((prev) => ({ ...prev, blocks: prev.blocks.map((b: any) => (b.id === blk.id ? { ...b, table_data: { ...b.table_data, rows: nextR } } : b)) }))
                                    }}
                                    className="border border-slate-400/40 px-3 py-1.5 outline-none"
                                  >
                                    {cell}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}

                    {(blk.type === 'chart' || blk.type === 'image') && (
                      <figure className={`my-4 text-center rounded-xl p-2 transition ${selectedChartId === blk.id ? 'ring-2 ring-blue-500' : ''}`}>
                        <img
                          src={blk.type === 'chart' ? blk.chart_url : imageUrl}
                          alt={blk.caption || '插图'}
                          className="mx-auto max-w-full cursor-pointer rounded-lg border border-slate-400/30"
                        />
                        <figcaption className="mt-1.5 flex items-center justify-center gap-2 text-xs" style={{ color: paperMuted }}>
                          <span>{blk.caption || '点击图表可在右侧实时调整 Matplotlib 样式'}</span>
                          {linkedDiagram && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation()
                                void openDrawio(linkedDiagram)
                              }}
                              disabled={saving}
                              className="rounded border border-blue-500/40 bg-blue-500/10 px-1.5 py-0.5 text-[11px] font-semibold text-blue-600 hover:bg-blue-500/20 disabled:opacity-50"
                            >
                              在 Draw.io 工坊编辑
                            </button>
                          )}
                        </figcaption>
                      </figure>
                    )}
                  </div>
                )
              })}

              <button
                onClick={() => insertAfterBlock(doc?.blocks?.[doc.blocks.length - 1]?.id || null, makeBlock('paragraph'))}
                className="mt-6 w-full rounded-lg border border-dashed border-slate-400/40 py-2 text-xs opacity-70 hover:border-blue-500 hover:opacity-100"
              >
                ＋ 继续输入新段落（在标题按 Enter 可自动生成正文并触发 AI 续写）
              </button>
            </div>
          </div>
        </div>

        {/* RIGHT COLUMN: Matplotlib Visual Studio + AI Copilot + Outline/Snapshots */}
        <button type="button" aria-expanded={toolsOpen} aria-controls="editor-tools" onClick={() => setToolsOpen(!toolsOpen)} className="fixed bottom-4 right-4 z-50 rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow-lg xl:hidden">
          {toolsOpen ? '收起编辑工具' : '编辑工具'}
        </button>
        <aside id="editor-tools" className={`${toolsOpen ? 'fixed inset-x-4 bottom-16 z-40 block shadow-xl' : 'hidden'} min-w-0 overflow-hidden rounded-2xl border border-slate-800 bg-[#0e1524] xl:sticky xl:inset-x-auto xl:top-4 xl:bottom-auto xl:z-auto xl:block xl:w-full`}>
          <div className="grid grid-cols-3 border-b border-slate-800 bg-slate-900/70">
            {[
              ['visual', '📊 图表可视化'],
              ['ai', '✦ AI 助手'],
              ['outline', '📑 大纲快照'],
            ].map(([id, lbl]) => (
              <button
                key={id}
                onClick={() => setSideTab(id as any)}
                className={`border-b-2 py-2.5 text-xs font-semibold transition ${
                  sideTab === id ? 'border-blue-500 bg-blue-500/10 text-blue-300' : 'border-transparent text-slate-400 hover:text-white'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="max-h-[60dvh] space-y-3 overflow-y-auto overscroll-contain p-3.5 xl:max-h-[calc(100dvh-5rem)]">
            {sideTab === 'visual' && (
              <div className="space-y-3">
                <div className="rounded-xl border border-blue-500/25 bg-blue-500/5 px-3 py-2 text-[11px] leading-relaxed text-blue-200/90">
                  <span className="font-semibold text-blue-300">✦ 划词自动绘图：</span>
                  在左侧编辑区鼠标选中任意包含数字的文本，弹出「📊 绘制图表」按钮，AI 将自动分析数据并选择最合适的 Matplotlib 图表类型。
                </div>

                {selectedChartBlk && selectedChartBlk.chart_style ? (
                  <div key={selectedChartBlk.id} className="space-y-2.5 rounded-xl border border-blue-500/35 bg-slate-900/70 p-3">
                    <div className="flex items-center justify-between">
                      <h4 className="flex items-center gap-1.5 text-xs font-bold text-blue-300">
                        <BarChart3 className="h-3.5 w-3.5" /> 当前 Matplotlib 图表编辑
                      </h4>
                      <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                        <RefreshCw className={`h-3 w-3 text-blue-400 ${chartBusy ? 'animate-spin' : ''}`} />
                        {chartBusy ? '重绘中…' : '自动更新'}
                      </span>
                    </div>

                    {selectedChartBlk.chart_url && (
                      <img
                        src={selectedChartBlk.chart_url}
                        alt="Matplotlib 图表预览"
                        className="w-full rounded-lg border border-slate-700 bg-white"
                      />
                    )}

                    <div className="grid grid-cols-2 gap-2 text-xs">
                      <label className="space-y-1">
                        <span className="text-[11px] text-slate-400">图表类型</span>
                        <select
                          value={selectedChartBlk.chart_style.chart_type || 'bar'}
                          onChange={(e) =>
                            rerenderSelectedChart({ ...selectedChartBlk.chart_style, chart_type: e.target.value })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                        >
                          <option value="bar">柱状图 (Bar)</option>
                          <option value="barh">水平条形图 (BarH)</option>
                          <option value="line">折线图 (Line)</option>
                          <option value="pie">饼图 / 占比 (Pie)</option>
                          <option value="scatter">散点图 (Scatter)</option>
                          <option value="box">箱线图 (Box)</option>
                        </select>
                      </label>

                      <label className="space-y-1">
                        <span className="text-[11px] text-slate-400">配色方案</span>
                        <select
                          value={selectedChartBlk.chart_style.palette || 'medical'}
                          onChange={(e) =>
                            rerenderSelectedChart({ ...selectedChartBlk.chart_style, palette: e.target.value })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                        >
                          <option value="medical">医疗蓝紫</option>
                          <option value="ocean">深海青蓝</option>
                          <option value="emerald">翡翠生态</option>
                          <option value="warm">暖橙商务</option>
                          <option value="slate">极简灰蓝</option>
                          <option value="custom">自定义主色</option>
                        </select>
                      </label>
                    </div>

                    <div className="grid grid-cols-2 gap-2 text-xs">
                      <label className="space-y-1">
                        <span className="text-[11px] text-slate-400">自定义主色</span>
                        <div className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1">
                          <input
                            type="color"
                            value={selectedChartBlk.chart_style.primary_color || '#0ea5e9'}
                            onChange={(e) =>
                              rerenderSelectedChart({
                                ...selectedChartBlk.chart_style,
                                palette: 'custom',
                                primary_color: e.target.value,
                              })
                            }
                            className="h-5 w-7 cursor-pointer rounded border-0 bg-transparent"
                          />
                          <span className="font-mono text-[11px] text-slate-300">
                            {selectedChartBlk.chart_style.primary_color || '#0ea5e9'}
                          </span>
                        </div>
                      </label>

                      <label className="space-y-1">
                        <span className="text-[11px] text-slate-400">折线线型</span>
                        <select
                          value={selectedChartBlk.chart_style.line_style || 'solid'}
                          onChange={(e) =>
                            rerenderSelectedChart({
                              ...selectedChartBlk.chart_style,
                              chart_type:
                                selectedChartBlk.chart_style.chart_type === 'line'
                                  ? 'line'
                                  : selectedChartBlk.chart_style.chart_type,
                              line_style: e.target.value,
                            })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                        >
                          <option value="solid">实线 ───</option>
                          <option value="dashed">虚线 - - -</option>
                          <option value="dashdot">点划线 -·-·</option>
                          <option value="dotted">点线 ····</option>
                        </select>
                      </label>
                    </div>

                    <label className="block space-y-1">
                      <span className="text-[11px] text-slate-400">图表标题（失焦或回车更新）</span>
                      <input
                        defaultValue={selectedChartBlk.chart_style.title || ''}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.currentTarget.blur()
                          }
                        }}
                        onBlur={(e) =>
                          rerenderSelectedChart({ ...selectedChartBlk.chart_style, title: e.target.value })
                        }
                        placeholder="输入图表标题"
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
                      />
                    </label>

                    {selectedChartBlk.chart_style.chart_type !== 'pie' && (
                      <div className="grid grid-cols-2 gap-2">
                        <label className="space-y-1">
                          <span className="text-[11px] text-slate-400">X 轴标签</span>
                          <input
                            defaultValue={selectedChartBlk.chart_style.xlabel || ''}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') e.currentTarget.blur()
                            }}
                            onBlur={(e) =>
                              rerenderSelectedChart({ ...selectedChartBlk.chart_style, xlabel: e.target.value })
                            }
                            placeholder="X 轴名称"
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="text-[11px] text-slate-400">Y 轴标签</span>
                          <input
                            defaultValue={selectedChartBlk.chart_style.ylabel || ''}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') e.currentTarget.blur()
                            }}
                            onBlur={(e) =>
                              rerenderSelectedChart({ ...selectedChartBlk.chart_style, ylabel: e.target.value })
                            }
                            placeholder="Y 轴名称"
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                          />
                        </label>
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-3 pt-0.5 text-xs text-slate-300">
                      <label className="inline-flex items-center gap-1.5">
                        <input
                          type="checkbox"
                          checked={selectedChartBlk.chart_style.show_legend !== false}
                          onChange={(e) =>
                            rerenderSelectedChart({ ...selectedChartBlk.chart_style, show_legend: e.target.checked })
                          }
                        />
                        显示图例
                      </label>
                      {selectedChartBlk.chart_style.chart_type !== 'pie' && (
                        <label className="inline-flex items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={selectedChartBlk.chart_style.show_grid !== false}
                            onChange={(e) =>
                              rerenderSelectedChart({ ...selectedChartBlk.chart_style, show_grid: e.target.checked })
                            }
                          />
                          显示网格
                        </label>
                      )}
                      <label className="inline-flex items-center gap-1.5">
                        <input
                          type="checkbox"
                          checked={selectedChartBlk.chart_style.show_values !== false}
                          onChange={(e) =>
                            rerenderSelectedChart({ ...selectedChartBlk.chart_style, show_values: e.target.checked })
                          }
                        />
                        数值标签
                      </label>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-4 text-center text-xs text-slate-400">
                    暂未选中图表。在左侧框选含数字的文本点击「绘制图表」，或点击已有图表即可在此实时调整配色、线型、标题与图表类型。
                  </div>
                )}

                <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/50 p-3">
                  <h4 className="text-xs font-bold text-slate-200">手动粘贴数据生成图表</h4>
                  <select
                    value={preferredChartType}
                    onChange={(e) => setPreferredChartType(e.target.value as any)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
                  >
                    <option value="auto">✦ AI 自动分析推荐最佳图表</option>
                    <option value="bar">柱状图 (Bar)</option>
                    <option value="barh">水平条形图 (BarH)</option>
                    <option value="line">折线图 (Line)</option>
                    <option value="pie">饼图 (Pie)</option>
                    <option value="scatter">散点图 (Scatter)</option>
                    <option value="box">箱线图 (Box)</option>
                  </select>
                  <textarea
                    rows={3}
                    value={chartInput}
                    onChange={(e) => setChartInput(e.target.value)}
                    placeholder={'2023年: 120\n2024年: 168\n2025年: 235\n2026年: 310'}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 p-2 text-xs text-white"
                  />
                  <button
                    disabled={chartBusy}
                    onClick={() =>
                      generateChartFromText(
                        chartInput || window.getSelection()?.toString() || '',
                        preferredChartType === 'auto' ? undefined : preferredChartType
                      )
                    }
                    className="w-full rounded-lg bg-blue-600 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
                  >
                    {chartBusy ? '正在渲染 Matplotlib 图表…' : '✦ AI 解析数据并生成图表'}
                  </button>
                </div>
              </div>
            )}

            {sideTab === 'ai' && (
              <div className="space-y-3">
                <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/50 p-3">
                  <h4 className="text-xs font-bold text-slate-200">AI 续写与知识库挂载</h4>
                  <label className="flex items-center gap-2 text-xs text-slate-300">
                    <input type="checkbox" checked={ghostEnabled} onChange={(e) => setGhostEnabled(e.target.checked)} />
                    标题回车 / 停顿自动触发灰色 AI 续写（Tab 采纳）
                  </label>
                  <button
                    onClick={() => {
                      const blk = doc?.blocks?.find((b: any) => b.id === activeId) || doc?.blocks?.[doc.blocks.length - 1]
                      if (blk) triggerGhostStream(doc, blk, blk.type === 'heading' ? blk.content : '')
                    }}
                    className="w-full rounded-lg border border-blue-500/40 bg-blue-500/15 py-1.5 text-xs font-semibold text-blue-300 hover:bg-blue-500/25"
                  >
                    ✦ 立即结合知识库续写当前段
                  </button>
                </div>

                <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/50 p-3">
                  <div className="flex items-center justify-between">
                    <h4 className="flex items-center gap-1.5 text-xs font-bold text-slate-200">
                      <Sparkles className="h-3.5 w-3.5 text-blue-400" /> 局部段落 AI 改写
                    </h4>
                    {rewriteBusy && <span className="text-[11px] text-cyan-300 animate-pulse">正在改写…</span>}
                  </div>
                  <div className="truncate rounded-md bg-slate-950/70 px-2 py-1 text-[11px] text-slate-400">
                    当前目标段：{((doc?.blocks || []).find((b: any) => b.id === activeId)?.content || '点击左侧任意正文段落').slice(0, 32)}
                  </div>
                  <input value={aiInst} onChange={(e) => setAiInst(e.target.value)} placeholder="可选：补充改写要求…" className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white" />
                  <div className="flex flex-wrap gap-1.5">
                    {[['polish', '润色'], ['expand', '扩写'], ['shorten', '精简'], ['tone', '正式语气'], ['structure', '结构化']].map(([act, lbl]) => (
                      <button
                        key={act}
                        disabled={rewriteBusy}
                        onClick={() => runRewrite(act, lbl)}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 hover:border-blue-500 disabled:opacity-50"
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>
                </div>

                {pendingDiff && (
                  <div className="space-y-2 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3">
                    <div className="text-xs font-bold text-emerald-300">改写建议（{pendingDiff.action}）</div>
                    <div className="whitespace-pre-wrap text-xs leading-relaxed text-emerald-100">
                      {renderHighlightedText(pendingDiff.after, true)}
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={() => {
                          updateDoc((prev) => ({ ...prev, blocks: prev.blocks.map((b: any) => (b.id === pendingDiff.blockId ? { ...b, content: pendingDiff.after, html: '' } : b)) }))
                          setPendingDiff(null)
                        }}
                        className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white"
                      >
                        ✓ 替换左侧段落
                      </button>
                      <button onClick={() => setPendingDiff(null)} className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300">丢弃</button>
                    </div>
                  </div>
                )}

                <button
                  onClick={async () => {
                    if (!doc) return
                    await saveDoc('全局润色前备份')
                    const res = await apiPost<any>(`/api/editor/docs/${doc.id}/batch-polish`, { action: 'polish', instruction: aiInst })
                    setDoc(res.document)
                    showToast(`全文润色完成：润色 ${res.polished_count} 段，跳过锁定 ${res.skipped_locked} 段`, 'success')
                  }}
                  className="w-full rounded-xl bg-blue-600 py-2 text-xs font-semibold text-white hover:bg-blue-500"
                >
                  ✦ 全文一键润色（跳过锁定段）
                </button>
              </div>
            )}

            {sideTab === 'outline' && (
              <div className="space-y-3">
                <div className="space-y-1.5 rounded-xl border border-slate-800 bg-slate-900/50 p-3">
                  <h4 className="text-xs font-bold text-slate-200">文档目录大纲（点击跳转）</h4>
                  {(doc?.blocks || []).filter((b: any) => b.type === 'heading').map((h: any) => (
                    <button
                      key={h.id}
                      onClick={() => {
                        setActiveId(h.id)
                        document.getElementById(`ed-block-${h.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
                      }}
                      className="block w-full truncate rounded px-2 py-1 text-left text-xs text-slate-300 hover:bg-slate-800"
                      style={{ paddingLeft: `${(h.level || 1) * 10}px` }}
                    >
                      {h.content || '(未命名标题)'}
                    </button>
                  ))}
                </div>

                <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/50 p-3">
                  <div className="flex items-center justify-between">
                    <h4 className="flex items-center gap-1.5 text-xs font-bold text-slate-200">
                      <History className="h-3.5 w-3.5 text-blue-400" /> 版本快照（{(doc?.snapshots || []).length}）
                    </h4>
                    <button onClick={() => saveDoc('手动创建版本快照')} className="text-[11px] text-blue-400 hover:underline">＋ 新建快照</button>
                  </div>
                  {(doc?.snapshots || []).slice(0, 8).map((sn: any) => (
                    <div key={sn.id} className="flex items-center justify-between gap-2 rounded-lg bg-slate-950/70 px-2.5 py-1.5 text-[11px]">
                      <span className="truncate text-slate-300">{sn.reason} · {(sn.created_at || '').slice(5, 16)}</span>
                      <button
                        onClick={async () => {
                          const restored = await apiPost<any>(`/api/editor/docs/${doc.id}/snapshots/${sn.id}/restore`, {})
                          setDoc(restored)
                          showToast('已恢复到历史版本快照', 'success')
                        }}
                        className="shrink-0 text-blue-400 hover:underline"
                      >
                        恢复
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Floating Selection-to-Chart / Draw.io Popover */}
      {selectionPop && (
        <div
          style={{
            position: 'fixed',
            top: Math.max(12, selectionPop.top - 48),
            left: Math.max(12, Math.min(window.innerWidth - 280, selectionPop.left - 110)),
            zIndex: 60,
          }}
          className="flex items-center gap-1 rounded-xl border border-blue-400/60 bg-slate-950/95 px-2 py-1.5 shadow-2xl shadow-blue-950/60 backdrop-blur"
        >
          {selectionPop.hasDigits && (
            <button
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => generateChartFromText(selectionPop.text, undefined, selectionPop.blockId)}
              disabled={chartBusy || diagramBusy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
            >
              <BarChart3 className="h-3.5 w-3.5" />
              {chartBusy ? '绘图中…' : '数据图表'}
            </button>
          )}
          <button
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => generateDiagramFromText(selectionPop.text, selectionPop.blockId)}
            disabled={diagramBusy || chartBusy}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <Network className="h-3.5 w-3.5" />
            {diagramBusy ? '生成中…' : '绘制流程图'}
          </button>
          <button
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => setSelectionPop(null)}
            className="rounded px-1.5 py-1 text-[11px] text-slate-400 hover:text-white"
            title="关闭"
          >
            ✕
          </button>
        </div>
      )}
    </div>
  )
}
