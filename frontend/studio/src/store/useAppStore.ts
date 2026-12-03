import { create } from 'zustand'
export interface KnowledgeBase { id: string; name: string }
type Tab = 'editor' | 'knowledge' | 'diagrams'
interface State {
  activeTab: Tab; setActiveTab: (tab: Tab) => void
  kbs: KnowledgeBase[]; setKbs: (kbs: KnowledgeBase[]) => void
  activeDiagramId: string | null; setActiveDiagramId: (id: string | null) => void
  activeEditorDocId: string | null; setActiveEditorDocId: (id: string | null) => void
  diagramRevisions: Record<string, string>; setDiagramRevision: (id: string, revision: string) => void
  toast: {message: string; tone: string} | null
  showToast: (message: string, tone?: 'info' | 'success' | 'error') => void
  clearToast: () => void
}
export const useAppStore = create<State>((set) => ({
  activeTab: 'editor', setActiveTab: (activeTab) => set({activeTab}),
  kbs: [], setKbs: (kbs) => set({kbs}),
  activeDiagramId: null, setActiveDiagramId: (activeDiagramId) => set({activeDiagramId}),
  activeEditorDocId: null, setActiveEditorDocId: (activeEditorDocId) => set({activeEditorDocId}),
  diagramRevisions: {}, setDiagramRevision: (id, revision) => set(s => ({diagramRevisions: {...s.diagramRevisions, [id]: revision}})),
  toast: null, showToast: (message, tone = 'info') => set({toast: {message, tone}}), clearToast: () => set({toast: null}),
}))
