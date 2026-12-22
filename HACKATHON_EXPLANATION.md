# KLH Academic Rules AI Assistant — Technical Note
### GENesis AI 1.0 Hackathon (Problem 1) · Chunking, Retrieval & Prompt Design

**Source Corpus**: `KLH_Document.pdf` — KL Deemed to be University, Y25 B.Tech. Artificial Intelligence and Data Science Regulations (**28 physical PDF pages**, **printed header pages 2–29**).

---

## 1. Document Extraction & Chunking Strategy

A core challenge in university regulation PDFs is that **critical rules live inside tables and embedded images**, not just plain paragraphs. In `KLH_Document.pdf`, the **Absolute Grading table**, **Relative Grading table** (PDF p. 15 / printed p. 16), and **Degree Combinations matrix** (PDF p. 4 / printed p. 5) are stored as **raster PNG images** — standard text extractors (`pypdf`, `PyMuPDF` text mode, `pdfplumber`) return blank space for them.

Our automated ingestion pipeline (`backend/ingestion.py`) addresses this with three extraction layers:
1. **PyMuPDF (`pymupdf`)** reads page text with font size and bold flags to identify real section headings (`Branch Transfer`, `Betterment`, `Malpractice penalty policy`, etc.) and parses each page's top-right printed page number (`printed_page`) separately from the viewer's physical page index (`pdf_page`).
2. **pdfplumber** extracts bordered vector tables (e.g., College of Engineering `60 / 40` weightage and `40%` pass thresholds on PDF p. 12 / printed p. 13) as clean Markdown tables preserving row/column relationships.
3. **RapidOCR (`rapidocr-onnxruntime`)** automatically detects large embedded images (skipping tiny inline `μ`/`σ` glyphs), reconstructs rows/columns from bounding boxes into Markdown tables, applies conservative symbol normalization (`O` vs `0`), and caches the output in `vectorstore/image_ocr_cache.json`.

**Chunking rules**:
- **Section-aware narrative chunks**: Grouped by detected heading so related clauses stay together (e.g., Attendance Requirements + Condonation + Attendance-based Marks; Malpractice Clauses 1–8). Long sections split along paragraph/sentence boundaries targeting **~560–780 tokens** with **~100-token overlap**.
- **Atomic table chunks**: Every vector table and OCR-extracted image table is stored as an intact chunk alongside brief context from its parent section so numbers are never detached from their column headers.
- **Metadata attached to every chunk**: `chunk_id`, `document_name`, `section_name`, `pdf_page` (1–28), `pdf_page_range`, `printed_page` (2–29), `printed_page_range`, `content_type`, `token_count`, `has_table`. A contextual header prefix is also prepended before embedding so both dense vectors and BM25 know the section and page.
- **Idempotency**: A SHA-256 hash of `KLH_Document.pdf` stored in `vectorstore/ingestion_meta.json` prevents duplicate ingestion across restarts.

---

## 2. Hybrid Retrieval Strategy

Academic policy questions combine **paraphrased intent** ("can I switch streams?") with **exact identifiers** (`72%`, `A+`, `CGPA 7.75`, `Rs. 1000`, `Clause 6`, `DT`). Pure vector search can miss exact numbers; pure keyword search misses synonyms.

Our retriever (`backend/retrieval.py`) runs **both** in parallel and fuses them:
- **Dense Semantic Retrieval**: `sentence-transformers` (`all-MiniLM-L6-v2`, normalized embeddings) queried against persistent **ChromaDB** (`hnsw:space: cosine`), returning top-8 candidates.
- **BM25 Keyword Retrieval**: `rank-bm25` (`BM25Okapi`) with a custom domain-aware tokenizer that preserves letter grades (`A+`, `B+`), percentages (`72%` and `72`), and decimals (`7.75`, `6.75`, `5.25`), returning top-8 candidates.
- **Light Synonym Expansion**: Bridges everyday student phrasing (e.g., "marks split", "cheat", "switch branch", "minimum cgpa") to official regulation terms while merging raw-query hits to prevent query drift.
- **Weighted Reciprocal Rank Fusion (RRF)**: Combines rankings using `score = 0.55 / (60 + rank_dense) + 0.45 / (60 + rank_bm25)`, with a **1.12× agreement boost** for passages retrieved by *both* engines. Near-duplicate overlapping chunks (>85% token overlap) are removed while atomic tables are always preserved.
- **Out-of-Scope Pre-filter**: When *both* max dense similarity (`< 0.24`) and max BM25 score (`< 1.5`) are very weak, the pipeline returns the polite refusal immediately without risking hallucination.

---

## 3. Prompt Design & Citation Verification

The Gemini generation stage (`backend/prompts.py` + `backend/rag.py`, official `google-genai` SDK, `temperature=0.0`) enforces grounding both **in the prompt** and **in code**:
1. **Strict Grounding Rules**: The system prompt forbids outside knowledge, invented policies, and fabricated citations. When evidence is missing, it mandates the exact fallback message: *"I couldn't find this information in the provided KLH academic regulations document. Please contact the academic office for clarification."*
2. **Completeness & Nuance**: Explicitly instructs the model to preserve exact numbers, explain *all* conditions/exceptions (e.g., 0 attendance marks even with condonation; Honors ineligibility after betterment; First Class with Distinction loss after supplementary), distinguish **mandatory** rules from **discretionary** approvals, and surface minor document variations (e.g., 22–24 vs. 20–24 recommended credits).
3. **Structured JSON Output**: Gemini outputs `{ answer, key_points, cited_chunk_ids, not_found, follow_ups }`, enabling clean UI cards with direct answers, bullet conditions, and follow-up chips.
4. **Code-Level Citation Verification**: The backend **never trusts LLM-generated page numbers or section names**. It accepts only `chunk_id` strings that exist in the actual retrieved passage set and hydrates each citation's `section_name`, `pdf_page`, `printed_page`, and snippet directly from verified index metadata. Clicking a citation in the React UI opens `KLH_Document.pdf` at `#page=<pdf_page>` while displaying both PDF and printed page numbers.
