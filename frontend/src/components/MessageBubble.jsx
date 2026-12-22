import React, { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  Copy,
  ListChecks,
  Sparkles,
  User,
} from 'lucide-react'
import CitationCard from './CitationCard'

export default function MessageBubble({ message, onOpenPdf, onFollowUp }) {
  const [copied, setCopied] = useState(false)
  const isUser = message.role === 'user'

  const handleCopy = async () => {
    const parts = [message.content]
    if (message.keyPoints?.length) {
      parts.push('\nKey Conditions:\n' + message.keyPoints.map((p) => `- ${p}`).join('\n'))
    }
    if (message.citations?.length) {
      parts.push(
        '\nSources:\n' +
          message.citations
            .map(
              (c) =>
                `- ${c.section_name} (${c.document_name}, PDF p.${c.pdf_page}, Printed p.${c.printed_page})`
            )
            .join('\n')
      )
    }
    try {
      await navigator.clipboard.writeText(parts.join('\n'))
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      // ignore clipboard errors
    }
  }

  if (isUser) {
    return (
      <div className="flex justify-end animate-fade-in-up">
        <div className="flex max-w-[85%] sm:max-w-[75%] items-start gap-2.5">
          <div className="rounded-2xl rounded-tr-md bg-gradient-to-br from-navy-900 to-navy-800 px-4 py-3 text-sm leading-relaxed text-white shadow-sm">
            {message.content}
          </div>
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-indigo-100 text-indigo-700 border border-indigo-200/70">
            <User className="h-4 w-4" />
          </div>
        </div>
      </div>
    )
  }

  const isError = Boolean(message.isError)
  const isNotFound = Boolean(message.notFound)

  return (
    <div className="flex justify-start animate-fade-in-up">
      <div className="flex w-full max-w-[96%] sm:max-w-[90%] items-start gap-3">
        <div
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl text-white shadow-sm ${
            isError
              ? 'bg-rose-600'
              : isNotFound
              ? 'bg-amber-500'
              : 'bg-gradient-to-br from-blue-600 via-indigo-600 to-violet-600'
          }`}
        >
          {isError ? (
            <AlertCircle className="h-4 w-4" />
          ) : isNotFound ? (
            <AlertTriangle className="h-4 w-4" />
          ) : (
            <Bot className="h-4 w-4" />
          )}
        </div>

        <div className="min-w-0 flex-1 space-y-3">
          {/* Main answer card */}
          <div
            className={`rounded-2xl rounded-tl-md border bg-white p-4 sm:p-5 shadow-card ${
              isError
                ? 'border-rose-200 bg-rose-50/40'
                : isNotFound
                ? 'border-amber-200 bg-amber-50/40'
                : 'border-slate-200/90'
            }`}
          >
            {/* Card header */}
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold text-navy-900">KLH Academic AI</span>
                {!isError && !isNotFound && message.citations?.length > 0 && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 border border-emerald-200/80">
                    <CheckCircle2 className="h-2.5 w-2.5" />
                    Grounded
                  </span>
                )}
                {isNotFound && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                    Not in document
                  </span>
                )}
              </div>

              {!isError && (
                <button
                  type="button"
                  onClick={handleCopy}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-navy-900"
                  title="Copy answer and citations"
                >
                  {copied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                      <span className="text-emerald-700">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      <span>Copy</span>
                    </>
                  )}
                </button>
              )}
            </div>

            {/* Backend warning banner if any */}
            {message.warning && (
              <div className="mb-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-900">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                <span>{message.warning}</span>
              </div>
            )}

            {/* Answer Markdown */}
            <div className="answer-prose text-sm text-slate-700">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
            </div>

            {/* Key conditions bullet points */}
            {message.keyPoints?.length > 0 && (
              <div className="mt-4 rounded-xl border border-indigo-100 bg-gradient-to-br from-indigo-50/60 to-blue-50/40 p-3.5">
                <div className="mb-2 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-indigo-800">
                  <ListChecks className="h-3.5 w-3.5 text-indigo-600" />
                  <span>Key Conditions & Rules</span>
                </div>
                <ul className="space-y-1.5 text-[13px] leading-snug text-slate-700">
                  {message.keyPoints.map((pt, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-500" />
                      <span>{pt}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Footer metadata */}
            {message.retrievalMeta && (
              <div className="mt-3.5 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-slate-100 pt-2.5 text-[10.5px] text-slate-400">
                <span>
                  Retrieved {message.retrievalMeta.returned ?? 0} chunks ({message.retrievalMeta.dense_candidates ?? 0} semantic · {message.retrievalMeta.bm25_candidates ?? 0} BM25)
                </span>
                {message.retrievalMeta.llm_model && (
                  <span>Model: {message.retrievalMeta.llm_model}</span>
                )}
                {message.retrievalMeta.latency_ms != null && (
                  <span>{(message.retrievalMeta.latency_ms / 1000).toFixed(2)}s</span>
                )}
              </div>
            )}
          </div>

          {/* Citations Section */}
          {message.citations?.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between px-1">
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  Source Citations ({message.citations.length}) — Click page to open PDF
                </span>
              </div>
              <div className="grid grid-cols-1 gap-2">
                {message.citations.map((cit, idx) => (
                  <CitationCard
                    key={`${cit.chunk_id}-${idx}`}
                    citation={cit}
                    index={idx}
                    onOpenPdf={onOpenPdf}
                  />
                ))}
              </div>
            </div>
          )}

          {/* Follow-up suggestions */}
          {message.followUps?.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-slate-400 mr-1">
                <Sparkles className="h-3 w-3 text-indigo-400" />
                Follow up:
              </span>
              {message.followUps.map((q, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => onFollowUp(q)}
                  className="rounded-full border border-slate-200 bg-white px-3 py-1 text-[11.5px] font-medium text-slate-600 transition-all hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
                >
                  {q}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
