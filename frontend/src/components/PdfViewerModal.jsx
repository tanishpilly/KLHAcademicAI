import React, { useEffect, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Layers,
  Loader2,
  Table2,
  X,
} from 'lucide-react'
import { fetchPagePreview, getPdfUrl } from '../services/api'

export default function PdfViewerModal({
  isOpen,
  initialPage = 1,
  sectionLabel = '',
  totalPages = 28,
  onClose,
}) {
  const [page, setPage] = useState(initialPage)
  const [pageInput, setPageInput] = useState(String(initialPage))
  const [tab, setTab] = useState('pdf')
  const [preview, setPreview] = useState(null)
  const [loadingPreview, setLoadingPreview] = useState(false)
  const [previewError, setPreviewError] = useState('')

  useEffect(() => {
    if (isOpen) {
      const clamped = Math.max(1, Math.min(totalPages, Number(initialPage) || 1))
      setPage(clamped)
      setPageInput(String(clamped))
      setTab('pdf')
    }
  }, [isOpen, initialPage, totalPages])

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    setLoadingPreview(true)
    setPreviewError('')
    fetchPagePreview(page)
      .then((data) => {
        if (!cancelled) setPreview(data)
      })
      .catch((err) => {
        if (!cancelled) setPreviewError(err.message)
      })
      .finally(() => {
        if (!cancelled) setLoadingPreview(false)
      })
    return () => {
      cancelled = true
    }
  }, [isOpen, page])

  useEffect(() => {
    if (!isOpen) return
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const goTo = (nextPage) => {
    const clamped = Math.max(1, Math.min(totalPages, Number(nextPage) || 1))
    setPage(clamped)
    setPageInput(String(clamped))
  }

  const pdfUrl = getPdfUrl(page)
  const printedPage = preview?.printed_page ?? page + 1

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/75 p-3 sm:p-6 backdrop-blur-sm animate-fade-in-up"
      onClick={onClose}
    >
      <div
        className="flex h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl border border-slate-200"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 bg-navy-900 px-4 py-3 text-white sm:px-5">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-500/20 text-indigo-300 border border-indigo-400/25">
              <FileText className="h-4.5 w-4.5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h3 className="truncate text-sm font-semibold">KLH_Document.pdf</h3>
                <span className="hidden sm:inline-flex items-center rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-medium text-indigo-200">
                  PDF Page {page} · Printed Page {printedPage}
                </span>
              </div>
              {sectionLabel && (
                <p className="truncate text-[11px] text-slate-300">{sectionLabel}</p>
              )}
            </div>
          </div>

          {/* Controls */}
          <div className="flex items-center gap-2">
            <div className="flex items-center rounded-lg bg-white/10 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setTab('pdf')}
                className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                  tab === 'pdf' ? 'bg-white text-navy-900 shadow-sm' : 'text-slate-200 hover:text-white'
                }`}
              >
                Original PDF
              </button>
              <button
                type="button"
                onClick={() => setTab('extracted')}
                className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                  tab === 'extracted' ? 'bg-white text-navy-900 shadow-sm' : 'text-slate-200 hover:text-white'
                }`}
              >
                Extracted Text & Tables
              </button>
            </div>

            <a
              href={pdfUrl}
              target="_blank"
              rel="noreferrer"
              className="hidden sm:inline-flex items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-2.5 py-1.5 text-[11px] font-medium text-white hover:bg-white/15 transition-colors"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              New Tab
            </a>

            <button
              type="button"
              onClick={onClose}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-300 hover:bg-white/10 hover:text-white transition-colors"
              aria-label="Close PDF viewer"
            >
              <X className="h-4.5 w-4.5" />
            </button>
          </div>
        </div>

        {/* Sub-toolbar pagination */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2 text-xs">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => goTo(page - 1)}
              disabled={page <= 1}
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-100 disabled:opacity-40"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                goTo(parseInt(pageInput, 10))
              }}
              className="flex items-center gap-1.5"
            >
              <span className="text-slate-500">PDF Page</span>
              <input
                type="number"
                min={1}
                max={totalPages}
                value={pageInput}
                onChange={(e) => setPageInput(e.target.value)}
                onBlur={() => goTo(parseInt(pageInput, 10))}
                className="w-12 rounded-md border border-slate-300 bg-white px-2 py-0.5 text-center font-semibold text-navy-900 focus:border-indigo-500 focus:outline-none"
              />
              <span className="text-slate-500">of {totalPages}</span>
            </form>
            <button
              type="button"
              onClick={() => goTo(page + 1)}
              disabled={page >= totalPages}
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-100 disabled:opacity-40"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
          <div className="flex items-center gap-1.5 text-[11px] text-slate-500">
            <Layers className="h-3.5 w-3.5 text-indigo-500" />
            <span>
              Printed Document Header Page: <strong className="text-navy-900">{printedPage}</strong>
            </span>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-hidden bg-slate-100">
          {tab === 'pdf' ? (
            <iframe
              key={`pdf-frame-${page}`}
              src={pdfUrl}
              title={`KLH_Document.pdf page ${page}`}
              className="h-full w-full border-0 bg-slate-200"
            />
          ) : (
            <div className="h-full overflow-y-auto p-5 space-y-4">
              {loadingPreview && (
                <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-500">
                  <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
                  Loading extracted content...
                </div>
              )}
              {previewError && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
                  {previewError}
                </div>
              )}
              {!loadingPreview && preview && (
                <>
                  <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                    <h4 className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-400">
                      Extracted Page Text (PDF p.{preview.pdf_page} / Printed p.{preview.printed_page})
                    </h4>
                    <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-slate-700">
                      {preview.text || 'No text extracted on this page.'}
                    </pre>
                  </div>

                  {preview.tables?.length > 0 && (
                    <div className="rounded-xl border border-indigo-200 bg-white p-4 shadow-sm">
                      <h4 className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-indigo-600">
                        <Table2 className="h-3.5 w-3.5" />
                        Extracted Tables (pdfplumber)
                      </h4>
                      {preview.tables.map((t, i) => (
                        <pre
                          key={i}
                          className="mb-2 overflow-x-auto rounded-lg bg-slate-50 p-3 font-mono text-[11px] text-slate-800 border border-slate-200"
                        >
                          {t}
                        </pre>
                      ))}
                    </div>
                  )}

                  {preview.image_tables?.length > 0 && (
                    <div className="rounded-xl border border-amber-200 bg-white p-4 shadow-sm">
                      <h4 className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-amber-700">
                        <Table2 className="h-3.5 w-3.5" />
                        OCR-Extracted Embedded Image Tables (RapidOCR)
                      </h4>
                      {preview.image_tables.map((t, i) => (
                        <pre
                          key={i}
                          className="mb-2 overflow-x-auto rounded-lg bg-amber-50/50 p-3 font-mono text-[11px] text-slate-800 border border-amber-200"
                        >
                          {t}
                        </pre>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
