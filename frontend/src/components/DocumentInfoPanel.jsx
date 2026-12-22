import React, { useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Database,
  FileText,
  Layers,
  RefreshCw,
  Search,
  Table2,
  X,
} from 'lucide-react'

export default function DocumentInfoPanel({
  isOpen,
  docInfo,
  onClose,
  onOpenPdf,
  onReindex,
}) {
  const [reindexing, setReindexing] = useState(false)
  const [statusMsg, setStatusMsg] = useState('')

  if (!isOpen) return null

  const handleReindex = async () => {
    setReindexing(true)
    setStatusMsg('')
    try {
      await onReindex()
      setStatusMsg('Document re-indexed successfully.')
    } catch (err) {
      setStatusMsg(`Re-index failed: ${err.message}`)
    } finally {
      setReindexing(false)
    }
  }

  return (
    <aside className="flex h-full w-full sm:w-80 shrink-0 flex-col border-l border-slate-200 bg-white shadow-xl sm:shadow-none z-30">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3.5">
        <div className="flex items-center gap-2">
          <FileText className="h-4.5 w-4.5 text-indigo-600" />
          <h2 className="text-sm font-bold text-navy-900">Document Information</h2>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {/* Source file card */}
        <div className="rounded-xl border border-slate-200 bg-gradient-to-br from-navy-900 to-navy-800 p-4 text-white">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
                Official Knowledge Source
              </p>
              <p className="mt-1 text-sm font-bold">{docInfo?.document_name || 'KLH_Document.pdf'}</p>
              <p className="mt-0.5 text-[11px] text-slate-300">
                Y25 B.Tech. AI & Data Science Regulations
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300 border border-emerald-400/25">
              <CheckCircle2 className="h-3 w-3" />
              {docInfo?.status || 'Indexed'}
            </span>
          </div>

          <button
            type="button"
            onClick={() => onOpenPdf(1, 'KLH_Document.pdf')}
            className="mt-3.5 w-full rounded-lg bg-white/10 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-white/20"
          >
            Inspect Full PDF (28 Pages)
          </button>
        </div>

        {/* Metrics Grid */}
        <div className="grid grid-cols-2 gap-2.5">
          <MetricCard
            icon={<Layers className="h-3.5 w-3.5 text-blue-600" />}
            label="Total PDF Pages"
            value={docInfo?.total_pages ?? 28}
            sub={`Printed pp. ${docInfo?.printed_page_range || '2-29'}`}
          />
          <MetricCard
            icon={<Database className="h-3.5 w-3.5 text-indigo-600" />}
            label="Chunks Indexed"
            value={docInfo?.chunk_count ?? '—'}
            sub={`${docInfo?.section_count ?? 0} sections`}
          />
          <MetricCard
            icon={<Table2 className="h-3.5 w-3.5 text-amber-600" />}
            label="Table Chunks"
            value={docInfo?.table_chunk_count ?? '—'}
            sub={`${docInfo?.image_table_ocr_count ?? 0} OCR image tables`}
          />
          <MetricCard
            icon={<Search className="h-3.5 w-3.5 text-violet-600" />}
            label="Vector Store"
            value={
              docInfo?.vector_backend === 'chromadb'
                ? 'ChromaDB'
                : docInfo?.vector_backend === 'numpy_cosine'
                ? 'NumPy Cosine'
                : docInfo?.vector_backend || 'ChromaDB'
            }
            sub={
              docInfo?.vector_backend === 'numpy_cosine'
                ? 'Persistent cosine (fallback)'
                : 'Persistent cosine'
            }
          />
        </div>

        {/* Technical specs */}
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-2.5 text-xs">
          <div className="flex items-start gap-2.5">
            <Cpu className="mt-0.5 h-3.5 w-3.5 shrink-0 text-indigo-600" />
            <div>
              <p className="font-semibold text-slate-800">Embedding Model</p>
              <p className="text-[11px] text-slate-600">{docInfo?.embedding_model || 'all-MiniLM-L6-v2'}</p>
            </div>
          </div>
          <div className="flex items-start gap-2.5">
            <Search className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-600" />
            <div>
              <p className="font-semibold text-slate-800">Retrieval Method</p>
              <p className="text-[11px] text-slate-600">
                {docInfo?.retrieval_method || 'Hybrid (ChromaDB Dense + BM25Okapi + RRF)'}
              </p>
            </div>
          </div>
          <div className="flex items-start gap-2.5">
            <Layers className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-600" />
            <div>
              <p className="font-semibold text-slate-800">Chunking Strategy</p>
              <p className="text-[11px] text-slate-600">
                {docInfo?.chunking_strategy || 'Section-aware + Atomic Tables (~560-780 tokens, 100 overlap)'}
              </p>
            </div>
          </div>
        </div>

        {/* LLM status */}
        <div
          className={`rounded-xl border p-3 text-xs ${
            docInfo?.llm_configured
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : 'border-amber-200 bg-amber-50 text-amber-800'
          }`}
        >
          <div className="flex items-center gap-2 font-semibold">
            {docInfo?.llm_configured ? (
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            ) : (
              <AlertTriangle className="h-4 w-4 text-amber-600" />
            )}
            <span>
              {docInfo?.llm_configured
                ? `Gemini API Ready (${docInfo?.llm_model || 'gemini-2.5-flash'})`
                : 'GEMINI_API_KEY Not Set'}
            </span>
          </div>
          {!docInfo?.llm_configured && (
            <p className="mt-1 text-[11px] leading-relaxed text-amber-700">
              Copy <code className="rounded bg-amber-100 px-1">.env.example</code> to{' '}
              <code className="rounded bg-amber-100 px-1">.env</code>, add your Gemini API key, and
              restart the backend to enable grounded AI synthesis.
            </p>
          )}
        </div>

        {/* Re-index button */}
        <div className="pt-1">
          <button
            type="button"
            onClick={handleReindex}
            disabled={reindexing}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white py-2 text-xs font-semibold text-navy-900 shadow-sm transition-colors hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${reindexing ? 'animate-spin' : ''}`} />
            {reindexing ? 'Re-indexing Document...' : 'Rebuild Vector & BM25 Index'}
          </button>
          {statusMsg && (
            <p className="mt-2 text-center text-[11px] text-slate-600">{statusMsg}</p>
          )}
        </div>
      </div>
    </aside>
  )
}

function MetricCard({ icon, label, value, sub }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3">
      <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
        {icon}
        <span className="truncate">{label}</span>
      </div>
      <p className="mt-1 text-lg font-extrabold text-navy-900">{value}</p>
      <p className="text-[10px] text-slate-500 truncate">{sub}</p>
    </div>
  )
}
