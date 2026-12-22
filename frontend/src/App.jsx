import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Award,
  BookOpen,
  Calculator,
  CalendarCheck,
  GitBranch,
  Info,
  Layers,
  Menu,
  Send,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Trash2,
} from 'lucide-react'
import Sidebar from './components/Sidebar'
import MessageBubble from './components/MessageBubble'
import PdfViewerModal from './components/PdfViewerModal'
import DocumentInfoPanel from './components/DocumentInfoPanel'
import {
  fetchDocumentInfo,
  fetchRuleSections,
  sendChatQuestion,
  triggerReindex,
} from './services/api'

const STORAGE_KEY = 'klh_academic_ai_conversations_v1'

const SUGGESTED_QUESTIONS = [
  {
    icon: CalendarCheck,
    title: 'Minimum attendance requirement',
    question: 'What is the minimum attendance requirement?',
    color: 'text-blue-600 bg-blue-50 border-blue-100',
  },
  {
    icon: Stethoscope,
    title: 'Medical attendance condonation',
    question: 'How does medical attendance condonation work?',
    color: 'text-emerald-600 bg-emerald-50 border-emerald-100',
  },
  {
    icon: Calculator,
    title: 'Semester marks calculation',
    question: 'How are semester marks calculated?',
    color: 'text-indigo-600 bg-indigo-50 border-indigo-100',
  },
  {
    icon: Award,
    title: 'Betterment exam eligibility',
    question: 'What is the eligibility for betterment?',
    color: 'text-violet-600 bg-violet-50 border-violet-100',
  },
  {
    icon: GitBranch,
    title: 'Branch transfer rules',
    question: 'Can I change my branch?',
    color: 'text-purple-600 bg-purple-50 border-purple-100',
  },
  {
    icon: Layers,
    title: 'Credit registration limits',
    question: 'How many credits can I register for?',
    color: 'text-sky-600 bg-sky-50 border-sky-100',
  },
]

function loadSavedConversations() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export default function App() {
  const [conversations, setConversations] = useState(loadSavedConversations)
  const [activeConvId, setActiveConvId] = useState(null)
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [docPanelOpen, setDocPanelOpen] = useState(false)
  const [docInfo, setDocInfo] = useState(null)
  const [sections, setSections] = useState([])
  const [apiBannerDismissed, setApiBannerDismissed] = useState(false)
  const [backendError, setBackendError] = useState('')
  const [pdfModal, setPdfModal] = useState({ open: false, page: 1, section: '' })

  const messagesEndRef = useRef(null)
  const textareaRef = useRef(null)

  const activeConversation = conversations.find((c) => c.id === activeConvId) || null
  const messages = activeConversation?.messages || []

  // Save conversations to localStorage
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations.slice(0, 20)))
    } catch {
      // ignore storage quota errors
    }
  }, [conversations])

  // Load doc info and indexed section list
  const refreshMetadata = async () => {
    try {
      const [info, secData] = await Promise.all([fetchDocumentInfo(), fetchRuleSections()])
      setDocInfo(info)
      setSections(secData.sections || [])
      setBackendError('')
    } catch (err) {
      setBackendError(err.message || 'Unable to connect to the backend API.')
    }
  }

  useEffect(() => {
    refreshMetadata()
  }, [])

  // Auto-scroll to bottom on new messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, loading])

  const openPdfAt = (pdfPage = 1, sectionLabel = '') => {
    setPdfModal({ open: true, page: Number(pdfPage) || 1, section: sectionLabel || 'KLH_Document.pdf' })
  }

  const handleNewChat = () => {
    setActiveConvId(null)
    setInput('')
    textareaRef.current?.focus()
  }

  const handleClearConversation = () => {
    if (!activeConvId) {
      setInput('')
      return
    }
    setConversations((prev) => prev.filter((c) => c.id !== activeConvId))
    setActiveConvId(null)
    setInput('')
  }

  const handleDeleteConversation = (id) => {
    setConversations((prev) => prev.filter((c) => c.id !== id))
    if (activeConvId === id) setActiveConvId(null)
  }

  const handleReindex = async () => {
    await triggerReindex(true)
    await refreshMetadata()
  }

  const submitQuestion = async (rawQuestion) => {
    const q = (rawQuestion ?? input).trim()
    if (!q || loading) return

    setInput('')
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto'
    }

    const userMsg = {
      id: `u_${Date.now()}`,
      role: 'user',
      content: q,
    }

    let convId = activeConvId
    let historyForApi = []

    if (!convId) {
      convId = `conv_${Date.now()}`
      const title = q.length > 44 ? q.slice(0, 44).trim() + '…' : q
      const newConv = {
        id: convId,
        title,
        updatedAt: Date.now(),
        messages: [userMsg],
      }
      setConversations((prev) => [newConv, ...prev])
      setActiveConvId(convId)
    } else {
      const existing = conversations.find((c) => c.id === convId)
      historyForApi = (existing?.messages || [])
        .filter((m) => !m.isError)
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.content }))

      setConversations((prev) =>
        prev.map((c) =>
          c.id === convId
            ? { ...c, updatedAt: Date.now(), messages: [...c.messages, userMsg] }
            : c
        )
      )
    }

    setLoading(true)
    try {
      const data = await sendChatQuestion(q, historyForApi, 6)
      const assistantMsg = {
        id: `a_${Date.now()}`,
        role: 'assistant',
        content: data.answer,
        keyPoints: data.key_points || [],
        citations: data.citations || [],
        notFound: Boolean(data.not_found),
        followUps: data.follow_ups || [],
        retrievalMeta: data.retrieval_meta || null,
        warning: data.warning || null,
      }
      setConversations((prev) =>
        prev.map((c) =>
          c.id === convId
            ? { ...c, updatedAt: Date.now(), messages: [...c.messages, assistantMsg] }
            : c
        )
      )
    } catch (err) {
      const errorMsg = {
        id: `e_${Date.now()}`,
        role: 'assistant',
        isError: true,
        content: `Sorry, I couldn't complete that request: **${err.message || 'Unknown error'}**.\n\nPlease make sure the FastAPI backend is running on port 8000 and try again.`,
        citations: [],
        keyPoints: [],
      }
      setConversations((prev) =>
        prev.map((c) =>
          c.id === convId
            ? { ...c, updatedAt: Date.now(), messages: [...c.messages, errorMsg] }
            : c
        )
      )
    } finally {
      setLoading(false)
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submitQuestion(input)
    }
  }

  const autoResizeTextarea = (e) => {
    setInput(e.target.value)
    e.target.style.height = 'auto'
    e.target.style.height = Math.min(e.target.scrollHeight, 140) + 'px'
  }

  const showMissingKeyBanner = docInfo && !docInfo.llm_configured && !apiBannerDismissed

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-50">
      {/* Left Sidebar */}
      <Sidebar
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        conversations={conversations}
        activeConversationId={activeConvId}
        onNewChat={handleNewChat}
        onSelectConversation={setActiveConvId}
        onDeleteConversation={handleDeleteConversation}
        sections={sections}
        docInfo={docInfo}
        onOpenPdf={openPdfAt}
        onAskQuestion={(q) => submitQuestion(q)}
      />

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col bg-slate-50">
        {/* Top Bar */}
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200/90 bg-white/90 px-4 backdrop-blur-md">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white p-0.5 shadow-sm ring-1 ring-slate-200/80 lg:hidden">
              <img
                src="/klh-logo.png"
                alt="KLH University logo"
                className="h-full w-full object-contain"
              />
            </div>
            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate font-display text-sm font-bold text-navy-900">
                {activeConversation ? activeConversation.title : 'Your Academic Rules, Simplified.'}
              </span>
              <span className="hidden md:inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10.5px] font-semibold text-indigo-700 border border-indigo-200/70">
                <ShieldCheck className="h-3 w-3" />
                KLH Y25 Official Source
              </span>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2">
            <button
              type="button"
              onClick={() => openPdfAt(1, 'KLH_Document.pdf')}
              className="hidden sm:inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
            >
              <BookOpen className="h-3.5 w-3.5" />
              <span>View PDF</span>
            </button>

            {messages.length > 0 && (
              <button
                type="button"
                onClick={handleClearConversation}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
                title="Clear conversation"
              >
                <Trash2 className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Clear</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => setDocPanelOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                docPanelOpen
                  ? 'border-navy-900 bg-navy-900 text-white'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
              }`}
              title="Toggle Document Information Panel"
            >
              <Info className="h-3.5 w-3.5" />
              <span className="hidden md:inline">Doc Info</span>
            </button>
          </div>
        </header>

        {/* Status / Warning Banners */}
        {backendError && (
          <div className="flex items-center justify-between gap-2 border-b border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-800">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" />
              <span>Backend connection issue: {backendError}</span>
            </div>
            <button
              type="button"
              onClick={refreshMetadata}
              className="rounded-md bg-rose-100 px-2 py-0.5 font-semibold hover:bg-rose-200"
            >
              Retry
            </button>
          </div>
        )}

        {showMissingKeyBanner && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
              <span>
                <strong>GEMINI_API_KEY</strong> is not configured on the backend. Retrieval &
                citations work, but add your key to <code className="rounded bg-amber-100 px-1">.env</code>{' '}
                to enable full Gemini AI answers.
              </span>
            </div>
            <button
              type="button"
              onClick={() => setApiBannerDismissed(true)}
              className="text-[11px] font-semibold text-amber-800 underline"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Main Chat Scroll Container */}
        <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
          <div className="mx-auto max-w-4xl">
            {messages.length === 0 ? (
              <div className="flex min-h-[65vh] flex-col items-center justify-center py-4 animate-fade-in-up">
                {/* Official KLH University Logo */}
                <div className="relative mb-5">
                  <div className="absolute -inset-2 rounded-3xl bg-gradient-to-tr from-blue-500/20 via-indigo-500/20 to-violet-500/20 blur-xl" />
                  <div className="relative flex h-24 w-24 sm:h-28 sm:w-28 items-center justify-center rounded-2xl bg-white p-1.5 shadow-xl border border-slate-200/80">
                    <img
                      src="/klh-logo.png"
                      alt="KLH University logo"
                      className="h-full w-full object-contain"
                    />
                  </div>
                </div>

                <h2 className="text-center font-display text-2xl sm:text-4xl font-extrabold tracking-tight text-navy-900">
                  Your Academic Rules,{' '}
                  <span className="bg-gradient-to-r from-blue-600 via-indigo-600 to-violet-600 bg-clip-text text-transparent">
                    Simplified.
                  </span>
                </h2>
                <p className="mt-3 max-w-xl text-center text-sm sm:text-[15px] leading-relaxed text-slate-600">
                  Ask anything about KLH academic regulations. Get accurate answers backed by
                  official document citations.
                </p>

                {/* Trust pills */}
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2 text-[11px] font-medium text-slate-500">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 shadow-sm">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                    28 Pages Indexed (Incl. Image Tables)
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 shadow-sm">
                    {docInfo?.vector_backend === 'numpy_cosine'
                      ? 'Hybrid Vector + BM25 Retrieval'
                      : 'Hybrid ChromaDB + BM25 Retrieval'}
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 shadow-sm">
                    Clickable PDF Page Citations
                  </span>
                </div>

                {/* Suggested Question Cards */}
                <div className="mt-9 w-full">
                  <p className="mb-3 text-center text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Popular Student Questions
                  </p>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {SUGGESTED_QUESTIONS.map((item) => {
                      const Icon = item.icon
                      return (
                        <button
                          key={item.question}
                          type="button"
                          onClick={() => submitQuestion(item.question)}
                          className="group flex flex-col justify-between rounded-2xl border border-slate-200/90 bg-white p-4 text-left shadow-sm transition-all hover:-translate-y-0.5 hover:border-indigo-300 hover:shadow-soft"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span
                              className={`inline-flex h-9 w-9 items-center justify-center rounded-xl border ${item.color}`}
                            >
                              <Icon className="h-4.5 w-4.5" />
                            </span>
                            <ArrowRight className="h-4 w-4 text-slate-300 transition-transform group-hover:translate-x-0.5 group-hover:text-indigo-600" />
                          </div>
                          <div className="mt-3">
                            <p className="text-xs font-bold text-navy-900">{item.title}</p>
                            <p className="mt-1 text-[11.5px] leading-snug text-slate-500">
                              {item.question}
                            </p>
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-6 pb-4">
                {messages.map((msg) => (
                  <MessageBubble
                    key={msg.id}
                    message={msg}
                    onOpenPdf={openPdfAt}
                    onFollowUp={(q) => submitQuestion(q)}
                  />
                ))}

                {loading && (
                  <div className="flex justify-start animate-fade-in-up">
                    <div className="flex items-start gap-3">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 to-violet-600 text-white shadow-sm">
                        <Sparkles className="h-4 w-4 animate-pulse" />
                      </div>
                      <div className="rounded-2xl rounded-tl-md border border-slate-200 bg-white px-4 py-3.5 shadow-card">
                        <div className="flex items-center gap-3">
                          <div className="flex items-center gap-1">
                            <span className="typing-dot h-2 w-2 rounded-full bg-indigo-500" />
                            <span className="typing-dot h-2 w-2 rounded-full bg-blue-500" />
                            <span className="typing-dot h-2 w-2 rounded-full bg-violet-500" />
                          </div>
                          <span className="text-xs font-medium text-slate-500">
                            Searching KLH_Document.pdf & verifying citations...
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>
            )}
          </div>
        </div>

        {/* Bottom Input Bar */}
        <div className="shrink-0 border-t border-slate-200/90 bg-white/95 px-4 py-3 sm:px-6 backdrop-blur-md">
          <div className="mx-auto max-w-4xl">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                submitQuestion(input)
              }}
              className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-slate-50/70 p-2 shadow-inner transition-all focus-within:border-indigo-400 focus-within:bg-white focus-within:ring-4 focus-within:ring-indigo-100"
            >
              <textarea
                ref={textareaRef}
                rows={1}
                value={input}
                onChange={autoResizeTextarea}
                onKeyDown={handleKeyDown}
                placeholder="Ask about attendance, grading, credits, betterment, branch transfer, malpractice..."
                className="max-h-36 flex-1 resize-none bg-transparent px-2.5 py-2 text-sm text-navy-900 placeholder-slate-400 focus:outline-none"
                disabled={loading}
              />
              <button
                type="submit"
                disabled={loading || !input.trim()}
                className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-navy-900 via-indigo-700 to-violet-600 text-white shadow-sm transition-all hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-40 active:scale-95"
                aria-label="Send question"
              >
                <Send className="h-4 w-4" />
              </button>
            </form>
            <p className="mt-2 text-center text-[10.5px] text-slate-400">
              Grounded exclusively in <strong className="text-slate-500">KLH_Document.pdf</strong>{' '}
              (Y25 B.Tech. AI & Data Science Regulations). Press <kbd className="rounded border border-slate-200 bg-white px-1 font-sans text-[10px]">Enter</kbd> to send · <kbd className="rounded border border-slate-200 bg-white px-1 font-sans text-[10px]">Shift + Enter</kbd> for new line.
            </p>
          </div>
        </div>
      </div>

      {/* Right Document Info Panel */}
      {docPanelOpen && (
        <div className="fixed inset-y-0 right-0 z-30 flex sm:static">
          <DocumentInfoPanel
            isOpen={docPanelOpen}
            docInfo={docInfo}
            onClose={() => setDocPanelOpen(false)}
            onOpenPdf={openPdfAt}
            onReindex={handleReindex}
          />
        </div>
      )}

      {/* Interactive PDF Citation Modal */}
      <PdfViewerModal
        isOpen={pdfModal.open}
        initialPage={pdfModal.page}
        sectionLabel={pdfModal.section}
        totalPages={docInfo?.total_pages ?? 28}
        onClose={() => setPdfModal((prev) => ({ ...prev, open: false }))}
      />
    </div>
  )
}
