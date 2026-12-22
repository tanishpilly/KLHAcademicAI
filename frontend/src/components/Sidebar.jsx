import React, { useState } from 'react'
import {
  BookMarked,
  CheckCircle2,
  Clock,
  FileText,
  Info,
  MessageSquare,
  MessageSquarePlus,
  Search,
  ShieldCheck,
  Table2,
  Trash2,
  X,
} from 'lucide-react'

export default function Sidebar({
  isOpen,
  onClose,
  conversations,
  activeConversationId,
  onNewChat,
  onSelectConversation,
  onDeleteConversation,
  sections,
  docInfo,
  onOpenPdf,
  onAskQuestion,
}) {
  const [activeTab, setActiveTab] = useState('chats')
  const [ruleSearch, setRuleSearch] = useState('')

  const filteredSections = (sections || []).filter((sec) =>
    sec.section_name.toLowerCase().includes(ruleSearch.trim().toLowerCase())
  )

  return (
    <>
      {/* Mobile backdrop */}
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-navy-950/60 backdrop-blur-[2px] lg:hidden"
          onClick={onClose}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 shrink-0 flex-col bg-navy-900 text-slate-200 transition-transform duration-200 ease-out lg:static lg:translate-x-0 border-r border-white/5 ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Logo */}
        <div className="flex items-center justify-between px-4 py-4 border-b border-white/10">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white p-0.5 shadow-sm ring-1 ring-white/15">
              <img
                src="/klh-logo.png"
                alt="KLH University logo"
                className="h-full w-full object-contain"
              />
            </div>
            <div className="min-w-0">
              <h1 className="truncate font-display text-sm font-extrabold tracking-tight text-white leading-tight">
                KLH ACADEMIC AI
              </h1>
              <p className="truncate text-[10px] font-medium text-indigo-300/90 tracking-wide">
                Y25 B.Tech. Regulations
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-white/10 hover:text-white lg:hidden"
            aria-label="Close sidebar"
          >
            <X className="h-4.5 w-4.5" />
          </button>
        </div>

        {/* New Chat Button */}
        <div className="px-3.5 pt-3.5 pb-2">
          <button
            type="button"
            onClick={() => {
              onNewChat()
              onClose?.()
            }}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-3.5 py-2.5 text-xs font-semibold text-white shadow-md shadow-indigo-950/40 transition-all hover:from-blue-500 hover:to-indigo-500 active:scale-[0.98]"
          >
            <MessageSquarePlus className="h-4 w-4" />
            <span>New Chat</span>
          </button>
        </div>

        {/* Navigation Tabs */}
        <div className="px-3.5 py-2">
          <div className="grid grid-cols-3 gap-1 rounded-xl bg-navy-950/60 p-1 text-[11px] font-medium border border-white/5">
            <button
              type="button"
              onClick={() => setActiveTab('chats')}
              className={`flex items-center justify-center gap-1 rounded-lg py-1.5 transition-colors ${
                activeTab === 'chats'
                  ? 'bg-navy-700 text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Clock className="h-3 w-3" />
              <span>Recent</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('rules')}
              className={`flex items-center justify-center gap-1 rounded-lg py-1.5 transition-colors ${
                activeTab === 'rules'
                  ? 'bg-navy-700 text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <BookMarked className="h-3 w-3" />
              <span>Rules</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('about')}
              className={`flex items-center justify-center gap-1 rounded-lg py-1.5 transition-colors ${
                activeTab === 'about'
                  ? 'bg-navy-700 text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Info className="h-3 w-3" />
              <span>About</span>
            </button>
          </div>
        </div>

        {/* Tab Body */}
        <div className="flex-1 overflow-y-auto px-3 py-2 dark-scroll">
          {activeTab === 'chats' && (
            <div className="space-y-1">
              <p className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Recent Conversations
              </p>
              {conversations.length === 0 ? (
                <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.02] p-4 text-center">
                  <MessageSquare className="mx-auto h-5 w-5 text-slate-500" />
                  <p className="mt-1.5 text-xs text-slate-400">No conversations yet.</p>
                  <p className="mt-0.5 text-[10px] text-slate-500">
                    Ask a question about KLH rules to get started.
                  </p>
                </div>
              ) : (
                conversations.map((conv) => {
                  const isActive = conv.id === activeConversationId
                  return (
                    <div
                      key={conv.id}
                      className={`group flex items-center gap-1.5 rounded-xl px-2.5 py-2 transition-colors ${
                        isActive
                          ? 'bg-indigo-600/25 text-white border border-indigo-400/25'
                          : 'text-slate-300 hover:bg-white/5 border border-transparent'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          onSelectConversation(conv.id)
                          onClose?.()
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        <MessageSquare className={`h-3.5 w-3.5 shrink-0 ${isActive ? 'text-indigo-300' : 'text-slate-500'}`} />
                        <span className="truncate text-xs font-medium">{conv.title}</span>
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          onDeleteConversation(conv.id)
                        }}
                        className="rounded p-1 text-slate-500 opacity-0 transition-opacity hover:bg-white/10 hover:text-rose-300 group-hover:opacity-100"
                        title="Delete conversation"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  )
                })
              )}
            </div>
          )}

          {activeTab === 'rules' && (
            <div className="space-y-2">
              <div className="relative">
                <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={ruleSearch}
                  onChange={(e) => setRuleSearch(e.target.value)}
                  placeholder="Filter regulation sections..."
                  className="w-full rounded-lg border border-white/10 bg-navy-950/60 py-1.5 pl-8 pr-2.5 text-xs text-white placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
                />
              </div>
              <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Academic Rules Index ({filteredSections.length})
              </p>
              <div className="space-y-1">
                {filteredSections.map((sec, idx) => (
                  <button
                    key={`${sec.section_name}-${idx}`}
                    type="button"
                    onClick={() => {
                      onOpenPdf(sec.pdf_page, sec.section_name)
                      onClose?.()
                    }}
                    className="flex w-full items-start justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs text-slate-300 transition-colors hover:bg-white/8 hover:text-white"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium leading-snug">{sec.section_name}</p>
                      <div className="mt-0.5 flex items-center gap-1.5 text-[10px] text-slate-400">
                        <span>PDF p.{sec.pdf_page} (Doc p.{sec.printed_page})</span>
                        {sec.has_table && (
                          <span className="inline-flex items-center gap-0.5 text-amber-300">
                            <Table2 className="h-2.5 w-2.5" />
                            Table
                          </span>
                        )}
                      </div>
                    </div>
                  </button>
                ))}
                {filteredSections.length === 0 && (
                  <p className="px-2 py-4 text-center text-xs text-slate-500">
                    No matching sections found.
                  </p>
                )}
              </div>
            </div>
          )}

          {activeTab === 'about' && (
            <div className="space-y-3 px-1 text-xs leading-relaxed text-slate-300">
              <div className="rounded-xl border border-white/10 bg-white/[0.04] p-3">
                <div className="flex items-center gap-2 font-semibold text-white">
                  <ShieldCheck className="h-4 w-4 text-emerald-400" />
                  <span>About the Assistant</span>
                </div>
                <p className="mt-1.5 text-[11px] text-slate-300">
                  KLH Academic AI answers student questions strictly from the official Y25
                  B.Tech. AI & Data Science regulations PDF using Retrieval-Augmented Generation
                  (RAG).
                </p>
              </div>
              <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3 space-y-1.5 text-[11px]">
                <p className="font-semibold text-indigo-200">How Answers Stay Accurate</p>
                <ul className="list-disc pl-4 space-y-1 text-slate-300">
                  <li>Zero outside knowledge — only retrieved passages from KLH_Document.pdf.</li>
                  <li>Hybrid search combines semantic embeddings and BM25 keyword matching.</li>
                  <li>Embedded image tables (grading scales) are OCR-indexed for searchability.</li>
                  <li>Every answer links directly to the verified PDF page and printed page.</li>
                </ul>
              </div>
              <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3 text-[11px]">
                <p className="font-semibold text-indigo-200">Quick Demo Prompts</p>
                <div className="mt-2 flex flex-col gap-1.5">
                  {[
                    'Under absolute grading, what letter grade and grade point does 72% get?',
                    'What are the penalties for copying and impersonation?',
                    'What is the university bus timing?',
                  ].map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => {
                        onAskQuestion(q)
                        onClose?.()
                      }}
                      className="rounded-lg bg-white/5 px-2.5 py-1.5 text-left text-[10.5px] text-slate-200 hover:bg-indigo-500/25 hover:text-white transition-colors"
                    >
                      “{q}”
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Document Status Footer */}
        <div className="border-t border-white/10 p-3.5">
          <div className="rounded-xl border border-white/10 bg-navy-950/70 p-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <span
                  className={`h-2 w-2 shrink-0 rounded-full ${
                    docInfo?.status === 'Indexed'
                      ? 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.7)]'
                      : 'bg-amber-400'
                  }`}
                />
                <span className="truncate text-[11px] font-semibold text-white">
                  {docInfo?.status === 'Indexed' ? 'Document Indexed' : 'Connecting...'}
                </span>
              </div>
              <span className="rounded-md bg-white/10 px-1.5 py-0.5 text-[10px] font-medium text-indigo-200">
                {docInfo?.total_pages ?? 28} pp
              </span>
            </div>

            <div className="mt-2 flex items-center gap-1.5 text-[11px] text-slate-300">
              <FileText className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
              <span className="truncate font-medium">
                {docInfo?.document_name || 'KLH_Document.pdf'}
              </span>
            </div>
            <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400">
              <span>{docInfo?.chunk_count ?? '—'} chunks ready</span>
              <span className="inline-flex items-center gap-0.5 text-emerald-300">
                <CheckCircle2 className="h-2.5 w-2.5" />
                Hybrid RAG
              </span>
            </div>
          </div>
        </div>
      </aside>
    </>
  )
}
