import React, { useState } from 'react'
import {
  BookOpen,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  Table2,
  Sparkles,
} from 'lucide-react'

const MATCH_STYLES = {
  hybrid: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  semantic: 'bg-blue-50 text-blue-700 border-blue-200',
  keyword: 'bg-purple-50 text-purple-700 border-purple-200',
}

export default function CitationCard({ citation, index, onOpenPdf }) {
  const [expanded, setExpanded] = useState(false)
  const pdfPage = citation.pdf_page || 1
  const printedPage = citation.printed_page || String(pdfPage)
  const pageRange = citation.pdf_page_range && citation.pdf_page_range !== String(pdfPage)
    ? `PDF pp. ${citation.pdf_page_range}`
    : `PDF p. ${pdfPage}`
  const printedLabel = citation.printed_page_range && citation.printed_page_range !== printedPage
    ? `Doc pp. ${citation.printed_page_range}`
    : `Doc p. ${printedPage}`

  const matchClass = MATCH_STYLES[citation.match_type] || MATCH_STYLES.hybrid
  const isOcrTable = citation.content_type === 'image_table'

  return (
    <div className="rounded-xl border border-slate-200/90 bg-white transition-all hover:border-indigo-300/80 hover:shadow-sm overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="flex min-w-0 flex-1 items-center gap-2.5 text-left group"
        >
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-[11px] font-bold text-white">
            {index + 1}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="truncate text-xs font-semibold text-navy-900 group-hover:text-indigo-700 transition-colors">
                {citation.section_name}
              </span>
              {citation.has_table && (
                <span className="inline-flex items-center gap-1 rounded-md border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
                  <Table2 className="h-2.5 w-2.5" />
                  {isOcrTable ? 'Image Table' : 'Table'}
                </span>
              )}
              <span className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-medium capitalize ${matchClass}`}>
                <Sparkles className="h-2.5 w-2.5" />
                {citation.match_type || 'hybrid'}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
              <span className="inline-flex items-center gap-1">
                <FileText className="h-3 w-3 text-slate-400" />
                {citation.document_name || 'KLH_Document.pdf'}
              </span>
              <span>•</span>
              <span className="font-medium text-slate-700">{pageRange}</span>
              <span className="text-slate-400">({printedLabel})</span>
            </div>
          </div>
          {expanded ? (
            <ChevronUp className="h-4 w-4 shrink-0 text-slate-400" />
          ) : (
            <ChevronDown className="h-4 w-4 shrink-0 text-slate-400" />
          )}
        </button>

        <button
          type="button"
          onClick={() => onOpenPdf(pdfPage, citation.section_name)}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-indigo-50 px-2.5 py-1.5 text-[11px] font-semibold text-indigo-700 transition-colors hover:bg-indigo-600 hover:text-white"
          title={`Open KLH_Document.pdf at physical page ${pdfPage} (printed page ${printedPage})`}
        >
          <BookOpen className="h-3.5 w-3.5" />
          <span>Open p.{pdfPage}</span>
          <ExternalLink className="h-3 w-3 opacity-75" />
        </button>
      </div>

      {expanded && (
        <div className="border-t border-slate-100 bg-slate-50/90 px-3.5 py-3 text-xs text-slate-600">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <span>Retrieved Passage • {citation.chunk_id}</span>
            <span>
              Dense: {Number(citation.dense_score || 0).toFixed(3)} · BM25: {Number(citation.bm25_score || 0).toFixed(2)}
            </span>
          </div>
          <pre className="whitespace-pre-wrap break-words font-sans text-[11.5px] leading-relaxed text-slate-700 max-h-56 overflow-y-auto pr-1">
            {citation.snippet}
          </pre>
        </div>
      )}
    </div>
  )
}
