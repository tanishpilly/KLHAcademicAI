# KLH Academic Rules AI Assistant
### GENesis AI 1.0 Hackathon — Problem 1

An end-to-end, production-quality **Retrieval-Augmented Generation (RAG)** web application built to answer student questions strictly from the official **KL Deemed to be University Y25 B.Tech. Artificial Intelligence and Data Science Regulations (`data/KLH_Document.pdf`, 28 pages)** — with exact, clickable PDF page citations and printed page mapping.

---

## Key Features

- **100% Source-Grounded Answers**: Answers strictly from retrieved passages of `KLH_Document.pdf`. Rejects out-of-scope questions (e.g., bus timings, current Vice Chancellor, weather) with an explicit refusal message.
- **Image-Table OCR Support**: Automatically detects and OCRs embedded PNG tables using **RapidOCR**, capturing the **Absolute Grading table**, **Relative Grading table** (PDF page 15 / printed page 16), and **Degree Combinations matrix** (PDF page 4 / printed page 5) that standard PDF text extractors miss.
- **Vector Table Preservation**: Uses **pdfplumber** to preserve row/column relationships in bordered tables (e.g., College of Engineering 60/40 evaluation split and pass thresholds) as Markdown tables.
- **Dual Page Citation Integrity**: Tracks and displays **both** the physical PDF page (`1–28`) used by viewers and the printed document header page (`2–29`), avoiding off-by-one citation errors.
- **Hybrid Retrieval + RRF**: Combines **ChromaDB** semantic similarity (`all-MiniLM-L6-v2`) with **BM25Okapi** exact keyword retrieval using weighted **Reciprocal Rank Fusion (RRF)** and near-duplicate removal.
- **Interactive Built-in PDF Viewer**: Clicking any citation opens `KLH_Document.pdf` directly at the cited page (`#page=N`), with a toggle to inspect the extracted text & tables for that exact page.
- **Conversation Context**: Supports multi-turn follow-up questions with query rewriting and persistent chat history in `localStorage`.
- **Premium University UI**: Responsive dark navy & white portal with subtle blue/indigo/violet accents, rule section browser, expandable citation cards, copy-answer action, and live Document Information panel.

---

## Architecture

```text
React + Vite + Tailwind Frontend
        │
        ▼  REST API (/api/*)
FastAPI Backend (Uvicorn)
   ├── Automatic Idempotent Ingestion (SHA-256 check on startup)
   │     ├── PyMuPDF (text + font/heading detection + image extraction)
   │     ├── pdfplumber (bordered vector tables -> Markdown)
   │     ├── RapidOCR (embedded image tables -> Markdown)
   │     ├── Section-aware Chunking (~560–780 tokens, ~100 overlap, atomic tables)
   │     ├── sentence-transformers (all-MiniLM-L6-v2) -> ChromaDB (persistent)
   │     └── rank-bm25 (BM25Okapi) -> pickled keyword index
   ├── Hybrid Retriever
   │     ├── Dense Top-K (ChromaDB cosine similarity)
   │     ├── Keyword Top-K (domain-aware BM25 preserving A+, 72%, 7.75, etc.)
   │     ├── Weighted Reciprocal Rank Fusion (0.55 semantic / 0.45 keyword)
   │     └── Deduplication + low-confidence out-of-scope guard
   └── RAG Generator (Google Gemini via official google-genai SDK)
         ├── Strict grounding system prompt (JSON structured output)
         ├── Mandatory vs. discretionary distinction
         └── Verified citation filtering (only real retrieved chunk_ids allowed)
```

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, Vite 6, Tailwind CSS 3, Lucide React, react-markdown + remark-gfm |
| Backend | Python, FastAPI, Uvicorn, Pydantic, python-dotenv |
| PDF & Tables | PyMuPDF (`pymupdf`), pdfplumber, RapidOCR (`rapidocr-onnxruntime`), pypdf (fallback) |
| Embeddings | `sentence-transformers` (`all-MiniLM-L6-v2`) |
| Vector Store | ChromaDB (persistent local storage, with NumPy cosine fallback) |
| Keyword Search | `rank-bm25` (`BM25Okapi`) |
| LLM | Google Gemini API via official `google-genai` SDK (`gemini-2.5-flash` with fallback) |

---

## Project Structure

```text
klh-academic-rules-assistant/
├── backend/
│   ├── __init__.py
│   ├── config.py        # Env settings, paths, RAG parameters
│   ├── ingestion.py     # PyMuPDF + pdfplumber + RapidOCR + ChromaDB + BM25 pipeline
│   ├── retrieval.py     # Hybrid Dense + BM25 + RRF retriever
│   ├── prompts.py       # Strict grounding & JSON-output prompts
│   ├── rag.py           # Follow-up rewrite, Gemini synthesis, citation verification
│   └── main.py          # FastAPI endpoints & auto-ingestion lifespan
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js   # Proxies /api -> http://127.0.0.1:8000
│   ├── tailwind.config.js
│   ├── postcss.config.js
│   └── src/
│       ├── main.jsx
│       ├── index.css
│       ├── App.jsx
│       ├── services/api.js
│       └── components/
│           ├── Sidebar.jsx
│           ├── MessageBubble.jsx
│           ├── CitationCard.jsx
│           ├── PdfViewerModal.jsx
│           └── DocumentInfoPanel.jsx
├── data/
│   ├── KLH_Document.pdf
│   └── Problem_Statement.pdf
├── vectorstore/         # Auto-created persistent ChromaDB, BM25, chunks & OCR cache
├── .env.example
├── requirements.txt
├── HACKATHON_EXPLANATION.md
└── README.md
```

---

## Installation & Setup

### 1. Install Backend Dependencies

```bash
cd klh-academic-rules-assistant
pip install -r requirements.txt
```

### 2. Configure Gemini API Key

Copy `.env.example` to `.env` and add your Google Gemini API key (get one from Google AI Studio):

```bash
copy .env.example .env
```

Edit `.env`:

```env
GEMINI_API_KEY=your_actual_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

> **Security**: `GEMINI_API_KEY` is read strictly on the backend from environment variables and is never exposed to frontend code or API responses.

### 3. Install Frontend Dependencies

```bash
cd frontend
npm install
```

---

## Running the Application

Start the **backend** from the project root (auto-ingests `KLH_Document.pdf` on first startup and skips duplicate ingestion on later restarts):

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Start the **frontend** in a second terminal:

```bash
cd frontend
npm run dev
```

Open the portal:
- **Frontend UI**: `http://localhost:5173`
- **Backend API Docs (Swagger)**: `http://127.0.0.1:8000/docs`
- **Health Endpoint**: `http://127.0.0.1:8000/api/health`

*(Optional)* Manually run or force re-ingestion:

```bash
python -m backend.ingestion
```

---

## RAG Workflow Summary

1. **Chunking Strategy**: Section-aware splitting (~560–780 tokens target, ~100-token overlap) guided by PyMuPDF font metadata and heading detection. Tables (both vector and OCR-extracted image tables) are kept **atomic** so headers, grade ranges, and percentages are never split from their explanations.
2. **Hybrid Retrieval Strategy**: Query embedding via `all-MiniLM-L6-v2` retrieves top-8 semantic chunks from ChromaDB, while a domain-aware BM25Okapi tokenizer (preserving `A+`, `B+`, `72%`, `7.75`, `DT`, `Rs. 1000`, etc.) retrieves top-8 keyword matches. Results are fused via weighted **Reciprocal Rank Fusion** (`0.55` semantic + `0.45` keyword, with a `1.12x` agreement boost when a chunk appears in both lists), deduplicated, and filtered to the top 6 passages.
3. **Prompt Design & Citation Mechanism**: Gemini receives only the retrieved passages labeled with immutable `chunk_id`, `section_name`, `pdf_page`, and `printed_page`, plus strict instructions to respond in structured JSON with `answer`, `key_points`, `cited_chunk_ids`, `not_found`, and `follow_ups`. The backend verifies every returned `chunk_id` against the actual retrieved set before sending clickable citations to the UI.

---

## Known Limitations

- **API Key Required for Synthesis**: If `GEMINI_API_KEY` is missing or invalid, the backend gracefully returns the retrieved official passages with a clear configuration warning instead of fabricating an answer.
- **OCR Minor Artifacts**: Embedded image tables are extracted automatically via RapidOCR; while normalized conservatively for common symbol confusions (e.g., letter grade `O` vs digit `0`), mathematical glyphs (`μ`, `σ`) in the Relative Grading image may render slightly differently in raw OCR previews.
- **Single-Document Scope**: Designed exclusively around `KLH_Document.pdf` (Y25 B.Tech. AI & DS regulations); it intentionally refuses questions about bus timings, faculty names, current Vice Chancellor, weather, or other programs not covered in this PDF.
- **Browser PDF Fragment Navigation**: `#page=N` deep-linking works natively in Chrome, Edge, and Firefox built-in PDF viewers; users can also use the **Extracted Text & Tables** tab inside the modal on any browser.
