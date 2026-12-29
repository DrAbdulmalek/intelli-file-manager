"""خادم API لـ IntelliFile Manager — FastAPI + WebSocket

REST API + WebSocket endpoints for the IntelliFile Manager:
  - File management: classify, organize, search
  - Hybrid search: BM25 + Semantic + RRF
  - Smart tagging: auto-tag, manual tags, tag search
  - File Copilot: RAG chat with files (WebSocket for streaming)
  - Multimodal processing: images, audio, video, documents
  - Health check: engine availability

All endpoints support Arabic RTL content natively.
Privacy-first: all processing is local, no data leaves the device.

الأمان:
  - مصادقة X-API-Key على جميع endpoints المحتوى (تشمل endpoints كانت
    بلا مصادقة سابقًا: /api/tags/search، /api/tags/all،
    /api/copilot/conversations، /api/file/serve).
  - WebSocket /api/copilot/ws يتطلب المفتاح قبل accept() — Origin ليس
    مصادقة.
  - توكن HuggingFace يُمرَّر في رأس X-HF-Token فقط (لا Query params —
    منع التسرب إلى access logs).
  - الحاجز الحساسي (sensitive_barrier) مُطبَّق على كل قارئ ملفات؛ الملفات
    الحساسة تعيد 403 عبر HTTP ولا تُخدم.
"""

from __future__ import annotations

import csv
import hmac
import io
import logging
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Header, Query, Request, Security, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from src.core.exceptions import IFMException
from src.core.safety_guards import (
    guard_batch_size,
    guard_protected_planned,
    load_safety_settings,
    protected_hits,
)
from src.core.sensitive_barrier import SensitiveFileBlockedError, is_sensitive_path

# Safe category pattern (Arabic + alphanumeric + dash/underscore)
_SAFE_CATEGORY_RE = re.compile(r"^[\w\-\u0600-\u06FF]+$")


logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Path sandboxing — security: only allow paths under configured directories
# ---------------------------------------------------------------------------

_ALLOWED_DIRS: list[Path] | None = None
_MAX_UPLOAD_SIZE = 100 * 1024 * 1024  # 100 MB
_MAX_WS_MESSAGE_SIZE = 10 * 1024  # 10 KB

# ---------------------------------------------------------------------------
# Optional API key authentication
# Set INTELLIFILE_API_KEY env var to enable. When not set, auth is skipped
# (safe for localhost-only use). When set, all endpoints require the header
# X-API-Key: <value>.
# ---------------------------------------------------------------------------
_API_KEY = os.environ.get("INTELLIFILE_API_KEY", "")
_api_key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


async def _verify_api_key(api_key: str = Security(_api_key_scheme)) -> str:
    """Dependency that enforces API key when INTELLIFILE_API_KEY is configured.

    المقارنة بزمن ثابت (compare_digest) لمنع قياس توقيت المقارنة.
    """
    if not _API_KEY:
        # No API key configured — skip auth (localhost-only is the default)
        return "anonymous"
    if api_key and hmac.compare_digest(api_key.encode(), _API_KEY.encode()):
        return api_key[:4] + "..."
    raise HTTPException(
        status_code=401,
        detail="مفتاح API غير صالح — اضبط X-API-Key في رأس الطلب",
    )


def _get_allowed_dirs() -> list[Path]:
    """Get and cache the list of allowed directories.

    الأمان: Path.cwd() يُضاف فقط في الوضع الافتراضي (بلا INTELLIFILE_ALLOWED_DIRS)
    للحفاظ على سلوك localhost؛ عند ضبط قائمة صريحة تُحترم حرفياً ولا يُضاف
    مجلد العمل تلقائياً — كان ذلك يسمح بتجاوز الصندوق عبر أي مسار تحت cwd.
    """
    global _ALLOWED_DIRS
    if _ALLOWED_DIRS is not None:
        return _ALLOWED_DIRS
    if os.environ.get("INTELLIFILE_ALLOWED_DIRS", "").strip():
        dirs_str = os.environ["INTELLIFILE_ALLOWED_DIRS"]
        _ALLOWED_DIRS = [
            Path(d.strip()).resolve()
            for d in dirs_str.split(",")
            if d.strip()
        ]
        return _ALLOWED_DIRS
    # الوضع الافتراضي: مجلد data تحت مجلد العمل + مجلد العمل نفسه (سلوك قديم)
    dirs_str = os.path.join(os.getcwd(), "data")
    _ALLOWED_DIRS = [Path(dirs_str).resolve(), Path.cwd().resolve()]
    return _ALLOWED_DIRS


def reset_allowed_dirs_cache() -> None:
    """تصفير كاش المجلدات المسموحة — للاختبارات وبعد تغيير الإعدادات."""
    global _ALLOWED_DIRS
    _ALLOWED_DIRS = None


def _validate_path(path_str: str, must_exist: bool = True) -> Path:
    """Validate that a path is within allowed directories (sandboxing).

    Raises HTTPException(403) if the path escapes the sandbox.
    """
    resolved = Path(path_str).resolve()
    allowed = _get_allowed_dirs()
    if not any(resolved.is_relative_to(allowed_dir) for allowed_dir in allowed):
        raise HTTPException(
            status_code=403,
            detail="المسار خارج المجلدات المسموح بها",
        )
    if must_exist and not resolved.exists():
        raise HTTPException(status_code=400, detail=f"المسار غير موجود: {resolved}")
    return resolved


def _sanitize_filename(filename: str) -> str:
    """Sanitize an uploaded filename to prevent path traversal.

    Strips directory components and rejects suspicious names.
    """
    # Strip directory components
    safe_name = Path(filename).name
    # Replace non-alphanumeric (except dots, dashes, underscores, Arabic chars)
    safe_name = re.sub(r'[^\w\.\-\u0600-\u06FF]', '_', safe_name)
    if not safe_name or safe_name.startswith('.'):
        raise HTTPException(400, "اسم الملف غير صالح")
    return safe_name


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class ClassifyRequest(BaseModel):
    path: str = Field(..., description="مسار الملف أو المجلد")
    recursive: bool = Field(True, description="تصنيف متكرر")

class ClassifyResponse(BaseModel):
    results: list[dict[str, Any]] = Field(default_factory=list)
    total: int = 0

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="نص البحث")
    top_k: int = Field(10, ge=1, le=100)
    engine: str = Field("hybrid", description="hybrid | bm25 | semantic")

class TagRequest(BaseModel):
    filepath: str = Field(..., description="مسار الملف")
    tag: str = Field(..., description="اسم الوسم")
    category: str = Field("manual", description="فئة الوسم")

class BatchTagRequest(BaseModel):
    filepaths: list[str] = Field(..., description="قائمة مسارات الملفات")
    tag: str = Field(..., description="اسم الوسم")
    category: str = Field("manual", description="فئة الوسم")

class CopilotMessage(BaseModel):
    message: str = Field(..., min_length=1, description="رسالة المستخدم")
    conversation_id: Optional[str] = Field(None, description="معرف المحادثة")

# --- Rule Engine (شروط المحتوى + dry-run/apply/undo) ---------------------

class RulesDryRunRequest(BaseModel):
    folder_path: str = Field(..., description="المجلد المطلوب مسحه")
    rules: list[dict] = Field(..., description="قواعد بصيغة dict (تُمرَّر إلى Rule.from_dict)")
    ruleset_name: str = Field("api-ruleset", description="اسم مجموعة القواعد")
    recursive: bool = Field(True, description="مسح المجلدات الفرعية أيضًا")

class RulesApplyRequest(RulesDryRunRequest):
    approved_files: list[str] = Field(
        ...,
        description="المسارات الموافق عليها صراحة من خطة المعاينة؛ يجب أن تحتوي ملفًا واحدًا على الأقل",
    )
    undo_log_path: Optional[str] = Field(
        None, description="مسار سجل التراجع JSON (يجب أن يكون داخل المجلدات المسموحة)"
    )
    confirm_destructive: bool = Field(
        False, description="الإجراءات التدميرية (delete_flag) تحتاج تأكيدًا صريحًا"
    )

class RulesUndoRequest(BaseModel):
    batch_id: str = Field(..., description="معرّف الدفعة المُعاد من استجابة apply")
    undo_log_path: str = Field(..., description="نفس مسار سجل التراجع المستخدم عند apply")

# --- Duplicates (كشف التكرارات — الجزء 5.2) ----------------------------

class DuplicatesScanRequest(BaseModel):
    folder_path: str = Field(..., description="المجلد المراد فحصه")
    recursive: bool = Field(True, description="فحص المجلدات الفرعية")
    similarity_threshold: float = Field(
        0.92, ge=0.0, le=1.0,
        description="عتبة تشابه الـ embedding لاعتبار ملفين متشابهين")

class DuplicatesPreviewRequest(DuplicatesScanRequest):
    flag_redundant: bool = Field(
        False,
        description="True = أضف delete_flag للنسخ الزائدة في الخطة (الحذف يظل يحتاج confirm_destructive عند apply)")

# --- Training snippets (قصاصات قابلة للتدريب) --------------------------

class BBoxModel(BaseModel):
    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(ge=0)
    y2: int = Field(ge=0)

class SnippetCreate(BaseModel):
    source_image: str = Field(..., description="مسار الصورة الأصلية")
    bbox: BBoxModel
    level: str = Field("word", description="word | line | block | character")
    text: str = Field("", description="النص الصحيح")
    ocr_text: str = Field("", description="نص OCR الخام")
    confidence: float = Field(0.0, ge=0.0, le=1.0, description="0.0 = غير معروفة")
    language: str = Field("ar")
    category: str = Field("general", description="medical | general | formula | table")

class SnippetUpdate(BaseModel):
    bbox: Optional[BBoxModel] = None
    text: Optional[str] = None
    category: Optional[str] = None

class SnippetReview(BaseModel):
    verified_by: str = Field("", description="من راجع القصاصة")
    reason: str = Field("", description="سبب الرفض (للرفض فقط)")

class OrganizeRequest(BaseModel):
    source_dir: str = Field(..., description="مجلد المصدر")
    target_dir: str = Field("", description="مجلد الهدف")
    dry_run: bool = Field(True, description="عرض فقط بدون نقل")
    move_files: bool = Field(False, description="نقل بدلاً من نسخ")

class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "2.2.0.dev0"
    engines: dict[str, bool] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    """Create the IntelliFile Manager FastAPI application."""
    from src import __version__

    _app = FastAPI(
        title="IntelliFile Manager API",
        description="إدارة ملفات ذكية — بحث هجين، وسوم ذكية، مساعد ملفات",
        version=__version__,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
    )

    _app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://localhost:3001",
            "http://localhost:8420",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["X-API-Key", "Content-Type"],
    )

    # -----------------------------------------------------------------
    # Lightweight mode (وضع خفيف بلا LLM) — INTELLIFILE_LIGHTWEIGHT=1
    # يمنع تهيئة محركات الـLLM/التضمين؛ البحث يعمل BM25 فقط والتصنيف
    # بالقواعد. مفيد للأجهزة الضعيفة أو أول تشغيل قبل تنزيل Ollama.
    # -----------------------------------------------------------------
    lightweight = os.environ.get("INTELLIFILE_LIGHTWEIGHT", "").strip() in ("1", "true", "yes")

    # -----------------------------------------------------------------
    # Simple in-process rate limiting (slowapi-free, per-client sliding window)
    # -----------------------------------------------------------------
    _rate_buckets: dict[str, list[float]] = {}
    _RATE_LIMIT = int(os.environ.get("INTELLIFILE_RATE_LIMIT", "120"))  # requests
    _RATE_WINDOW = float(os.environ.get("INTELLIFILE_RATE_WINDOW", "60.0"))  # seconds

    @ _app.middleware("http")
    async def _rate_limit_middleware(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            client = request.client.host if request.client else "unknown"
            now = time.time()
            bucket = _rate_buckets.setdefault(client, [])
            # drop stale entries
            bucket[:] = [t for t in bucket if now - t < _RATE_WINDOW]
            if len(bucket) >= _RATE_LIMIT:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "تم تجاوز حد الطلبات — حاول لاحقًا (rate limit)"},
                )
            bucket.append(now)
        return await call_next(request)

    # Lazy-loaded engines
    _engines: dict[str, Any] = {}

    def _get_engine(name: str):
        if name in _engines:
            return _engines[name]

        if name == "classifier":
            from src.core.classifier import SmartFileClassifier
            _engines[name] = SmartFileClassifier()

        elif name == "hybrid_search":
            from src.core.hybrid_search import HybridSearchEngine
            _engines[name] = HybridSearchEngine()

        elif name == "tagger":
            from src.core.smart_tagger import SmartTagger
            _engines[name] = SmartTagger()

        elif name == "copilot":
            if lightweight:
                _engines[name] = None  # وضع خفيف — بلا LLM
            else:
                from src.core.file_copilot import FileCopilot
                _engines[name] = FileCopilot()

        elif name == "multimodal":
            from src.core.enhanced_multimodal import EnhancedMultimodalProcessor
            _engines[name] = EnhancedMultimodalProcessor()

        elif name == "file_handler":
            from src.core.file_handler import FileHandler
            _engines[name] = FileHandler()

        elif name == "embeddings":
            if lightweight:
                _engines[name] = None  # وضع خفيف — بلا تضمينات دلالية
            else:
                from src.ai.embeddings import EmbeddingEngine
                _engines[name] = EmbeddingEngine(model_name="paraphrase-multilingual-MiniLM-L12-v2")

        return _engines.get(name)

    # -------------------------------------------------------------------
    # Health
    # -------------------------------------------------------------------

    @_app.get("/api/health", response_model=HealthResponse)
    async def health():
        # ملاحظة: لا يوجد محرك "ner" — وحدة الكيانات الطبية غير موجودة في المستودع
        # وPRODUCT_IDENTITY.md يستبعد NER من هذا المشروع (أسلاك ميتة أُزيلت).
        engines = {}
        for name in ["classifier", "hybrid_search", "tagger", "copilot", "multimodal"]:
            try:
                eng = _get_engine(name)
                engines[name] = eng is not None
            except Exception:
                engines[name] = False

        # Check EmbeddingEngine (sentence-transformers)
        try:
            emb = _get_engine("embeddings")
            if emb:
                emb.load()
                engines["embeddings"] = emb.is_loaded
                engines["embedding_model"] = emb.model_name
                engines["embedding_dimension"] = emb.dimension
            else:
                engines["embeddings"] = False
        except Exception:
            engines["embeddings"] = False

        # Check Ollama (async) — skipped entirely in lightweight mode
        engines["ollama"] = False
        if not lightweight:
            try:
                import httpx
                async with httpx.AsyncClient() as client:
                    r = await client.get("http://localhost:11434/api/tags", timeout=3.0)
                    engines["ollama"] = r.status_code == 200
            except Exception:
                engines["ollama"] = False
        engines["lightweight_mode"] = lightweight

        return HealthResponse(status="ok", version=__version__, engines=engines)

    # -------------------------------------------------------------------
    # Lightweight-mode flag is exposed via /api/health engines dict
    # (checked by the web app to hide LLM-only features).
    # -------------------------------------------------------------------
    @_app.get("/api/health/mode")
    async def health_mode():
        return {"lightweight": lightweight}

    # -------------------------------------------------------------------
    # Embeddings (sentence-transformers)
    # -------------------------------------------------------------------

    @_app.post("/api/embed")
    async def embed_texts(texts: list[str], _auth: str = Depends(_verify_api_key)):
        """توليد التمثيلات المتجهية للنصوص باستخدام sentence-transformers.

        يدعم العربية والإنجليزية مع نموذج paraphrase-multilingual-MiniLM-L12-v2.
        """
        emb = _get_engine("embeddings")
        if not emb:
            raise HTTPException(503, "محرك التمثيل المتجهي غير متاح. ثبّت sentence-transformers.")
        try:
            emb.load()
            vectors = emb.encode_batch(texts)
            return {
                "embeddings": vectors,
                "count": len(vectors),
                "model": emb.model_name,
                "dimension": emb.dimension,
            }
        except Exception as exc:
            raise HTTPException(500, f"فشل التمثيل المتجهي: {exc}")

    @_app.post("/api/embed/similarity")
    async def compute_similarity(text1: str = Query(...), text2: str = Query(...), _auth: str = Depends(_verify_api_key)):
        """حساب التشابه الدلالي بين نصين."""
        emb = _get_engine("embeddings")
        if not emb:
            raise HTTPException(503, "محرك التمثيل المتجهي غير متاح")
        try:
            emb.load()
            sim = emb.similarity(text1, text2)
            return {"similarity": sim, "text1": text1[:50], "text2": text2[:50]}
        except Exception as exc:
            raise HTTPException(500, f"فشل حساب التشابه: {exc}")

    # -------------------------------------------------------------------
    # Classify
    # -------------------------------------------------------------------

    @_app.post("/api/classify", response_model=ClassifyResponse)
    async def classify(req: ClassifyRequest, _auth: str = Depends(_verify_api_key)):
        clf = _get_engine("classifier")
        if not clf:
            raise HTTPException(500, "Classifier engine unavailable")

        # Security: validate path is within allowed directories
        path = _validate_path(req.path)

        if path.is_file():
            result = clf.classify_file(str(path))
            return ClassifyResponse(results=[result], total=1)
        elif path.is_dir():
            results = clf.batch_classify(str(path)) if req.recursive else []
            return ClassifyResponse(results=results, total=len(results))
        else:
            raise HTTPException(400, "المسار ليس ملفاً أو مجلداً")

    # -------------------------------------------------------------------
    # Hybrid Search
    # -------------------------------------------------------------------

    @_app.post("/api/search")
    async def search(req: SearchRequest, _auth: str = Depends(_verify_api_key)):
        search_eng = _get_engine("hybrid_search")
        if not search_eng:
            raise HTTPException(500, "Search engine unavailable")

        # Auto-wire sentence-transformers for semantic search
        if req.engine in ("semantic", "hybrid"):
            try:
                emb = _get_engine("embeddings")
                if emb and emb.is_loaded and hasattr(search_eng, 'wire_embeddings'):
                    search_eng.wire_embeddings(emb.encode, emb.dimension)
            except Exception:
                pass

        if req.engine == "bm25":
            results = search_eng.bm25.search(req.query, top_k=req.top_k)
            doc_ids = search_eng._doc_ids
            doc_texts = search_eng._doc_texts
            formatted = []
            for idx, score in results:
                if idx < len(doc_ids):
                    doc_id = doc_ids[idx]
                    formatted.append({
                        "id": doc_id,
                        "text": doc_texts.get(doc_id, "")[:500],
                        "score": round(score, 4),
                        "engine": "bm25",
                    })
            return {"query": req.query, "results": formatted, "engine": "bm25", "total": len(formatted)}

        elif req.engine == "semantic":
            results = search_eng.semantic.search(req.query, top_k=req.top_k)
            formatted = []
            for doc_id, score in results:
                formatted.append({
                    "id": doc_id,
                    "text": search_eng._doc_texts.get(doc_id, "")[:500],
                    "score": round(score, 4),
                    "engine": "semantic",
                })
            return {"query": req.query, "results": formatted, "engine": "semantic", "total": len(formatted)}

        else:  # hybrid (default)
            results = search_eng.search(req.query, top_k=req.top_k)
            return {"query": req.query, "results": results, "engine": "hybrid", "total": len(results)}

    @_app.post("/api/search/index")
    async def index_directory(directory: str = Query(...), extensions: str = Query(""), _auth: str = Depends(_verify_api_key)):
        search_eng = _get_engine("hybrid_search")
        if not search_eng:
            raise HTTPException(500, "Search engine unavailable")
        # Security: validate directory path
        _validate_path(directory)
        exts = tuple(extensions.split(",")) if extensions else None
        count = search_eng.index_files(directory, extensions=exts)
        return {"indexed": count, "directory": directory}

    # -------------------------------------------------------------------
    # Smart Tags
    # -------------------------------------------------------------------

    @_app.post("/api/tags/auto")
    async def auto_tag(filepath: str = Query(...), _auth: str = Depends(_verify_api_key)):
        tagger = _get_engine("tagger")
        if not tagger:
            raise HTTPException(500, "Tagger engine unavailable")
        # Security: validate path
        _validate_path(filepath)
        ft = tagger.auto_tag(filepath)
        return ft.to_dict()

    @_app.post("/api/tags/add")
    async def add_tag(req: TagRequest, _auth: str = Depends(_verify_api_key)):
        tagger = _get_engine("tagger")
        if not tagger:
            raise HTTPException(500, "Tagger engine unavailable")
        # Security: validate path
        _validate_path(req.filepath)
        tagger.add_manual_tag(req.filepath, req.tag, req.category)
        ft = tagger.get_tags(req.filepath)
        return ft.to_dict()

    @_app.post("/api/tags/batch")
    async def batch_tag(req: BatchTagRequest, _auth: str = Depends(_verify_api_key)):
        tagger = _get_engine("tagger")
        if not tagger:
            raise HTTPException(500, "Tagger engine unavailable")
        # Security: validate all paths
        for fp in req.filepaths:
            _validate_path(fp)
        count = tagger.batch_tag(req.filepaths, req.tag, req.category)
        return {"tagged": count, "tag": req.tag}

    @_app.delete("/api/tags/remove")
    async def remove_tag(filepath: str = Query(...), tag: str = Query(...), _auth: str = Depends(_verify_api_key)):
        tagger = _get_engine("tagger")
        if not tagger:
            raise HTTPException(500, "Tagger engine unavailable")
        # Security: validate path
        _validate_path(filepath)
        removed = tagger.remove_tag(filepath, tag)
        return {"removed": removed}

    @_app.get("/api/tags/search")
    async def search_tags(directory: str = Query(...), tag: str = Query(...), _auth: str = Depends(_verify_api_key)):
        tagger = _get_engine("tagger")
        if not tagger:
            raise HTTPException(500, "Tagger engine unavailable")
        # Security: validate directory
        _validate_path(directory)
        files = tagger.search_by_tag(directory, tag)
        return {"tag": tag, "files": files, "count": len(files)}

    @_app.get("/api/tags/all")
    async def get_all_tags(directory: str = Query(...), _auth: str = Depends(_verify_api_key)):
        tagger = _get_engine("tagger")
        if not tagger:
            raise HTTPException(500, "Tagger engine unavailable")
        # Security: validate directory
        _validate_path(directory)
        return tagger.get_all_tags(directory)

    # -------------------------------------------------------------------
    # Rule Engine: dry-run → apply → undo-batch
    # قواعد واعية بالمحتوى (content_keywords مقابل document_text)
    # -------------------------------------------------------------------

    def _ruleset_from_request(req: "RulesDryRunRequest"):
        from src.core.rule_schemas import Rule, Ruleset
        if not req.rules:
            raise HTTPException(400, "لا توجد قواعد — مرّر قائمة rules")
        rules = []
        for i, r in enumerate(req.rules):
            try:
                rules.append(Rule.from_dict(r))
            except Exception as exc:
                raise HTTPException(400, f"قاعدة #{i} غير صالحة: {exc}")
        return Ruleset(name=req.ruleset_name, description="via API", rules=rules)

    @_app.post("/api/rules/dry-run")
    async def rules_dry_run(req: RulesDryRunRequest, _auth: str = Depends(_verify_api_key)):
        from src.core.file_inventory import FileInventory
        from src.core.rule_engine import RuleEngine

        directory = _validate_path(req.folder_path)
        ruleset = _ruleset_from_request(req)
        if not ruleset.enabled_rules:
            raise HTTPException(400, "لا توجد قواعد مفعّلة")
        inventory = FileInventory()
        records = list(inventory.scan(str(directory), recursive=req.recursive))
        plan = RuleEngine(ruleset).dry_run(records, base_dir=str(directory))
        # المسارات المحمية: عرض تحذيري فقط (dry-run للقراءة — لا رفض)
        return {
            "total_records": len(records),
            "plan": plan.to_dict(),
            "protected_hits": protected_hits(plan.planned_actions),
        }

    @_app.post("/api/rules/apply")
    async def rules_apply(req: RulesApplyRequest, _auth: str = Depends(_verify_api_key)):
        from datetime import datetime

        from src.core.file_inventory import FileInventory
        from src.core.rule_engine import RuleEngine

        # الموافقة الصريحة شرط سابق لأي مسح أو تنفيذ؛ لا توجد دلالة آمنة لـ None/[].
        if not req.approved_files:
            raise HTTPException(
                status_code=422,
                detail="يجب تقديم موافقة صريحة على ملف واحد على الأقل",
            )
        if len(set(req.approved_files)) != len(req.approved_files):
            raise HTTPException(
                status_code=422,
                detail="قائمة الموافقات تحتوي مسارات مكررة",
            )

        directory = _validate_path(req.folder_path)
        undo_path = None
        if req.undo_log_path:
            # Security: سجل التراجع يجب أن يبقى داخل الصندوق
            undo_path = _validate_path(req.undo_log_path, must_exist=False)
        ruleset = _ruleset_from_request(req)
        inventory = FileInventory()
        records = list(inventory.scan(str(directory), recursive=req.recursive))
        engine = RuleEngine(ruleset)
        plan = engine.dry_run(records, base_dir=str(directory))
        total_planned = len(plan.planned_actions)
        approved = set(req.approved_files)
        planned_paths = {p.file_path for p in plan.planned_actions}
        if not approved.issubset(planned_paths):
            raise HTTPException(
                status_code=400,
                detail="الموافقة تتضمن مسارًا غير موجود في خطة المعاينة الحالية",
            )
        plan.planned_actions = [
            p for p in plan.planned_actions if p.file_path in approved
        ]
        # حواجز الأمان الموحدة (الجزء 7.3): dry_run أولًا — ثم الحجم — ثم المسارات المحمية
        safety = load_safety_settings()
        if safety.dry_run:
            return {
                "dry_run": True,
                "would_apply": len(plan.planned_actions),
                "planned_before_filter": total_planned,
                "skipped_files": len(plan.skipped_files),
                "note": "وضع المحاكاة الجاف مفعّل (INTELLIFILE_DRY_RUN) — لم يُنفَّذ شيء",
            }
        if not plan.planned_actions:
            return {
                "batch_id": "",
                "applied": 0,
                "planned_before_filter": total_planned,
                "skipped_files": len(plan.skipped_files),
                "note": "لا إجراءات بعد التصفية — لم يُنفَّذ شيء",
            }
        guard_batch_size(len(plan.planned_actions))
        guard_protected_planned(plan.planned_actions)
        batch_id = f"api_{datetime.now():%Y%m%d_%H%M%S}"
        entries = engine.execute(
            plan,
            undo_log_path=str(undo_path) if undo_path else None,
            confirm_destructive=req.confirm_destructive,
            batch_id=batch_id,
        )
        return {
            "batch_id": batch_id,
            "applied": len(entries),
            "planned_before_filter": total_planned,
            "skipped_files": len(plan.skipped_files),
        }

    @_app.post("/api/rules/undo-batch")
    async def rules_undo_batch(req: RulesUndoRequest, _auth: str = Depends(_verify_api_key)):
        from src.core.undo_log import UndoLog

        if not re.fullmatch(r"[\w\-.]+", req.batch_id):
            raise HTTPException(400, "معرّف دفعة غير صالح")
        undo_path = _validate_path(req.undo_log_path, must_exist=True)
        log = UndoLog(str(undo_path))
        log.load()
        return log.rollback_batch(req.batch_id)

    # -------------------------------------------------------------------
    # Duplicates — نقاط نهاية كشف التكرار (الجزء 5.2) — قراءة فقط
    # التنفيذ الفعلي للحذف يمر حصريًا عبر /api/rules/apply (خط المراجعة والتراجع)
    # -------------------------------------------------------------------

    def _duplicates_report(folder_path: str, recursive: bool,
                           similarity_threshold: float):
        """مسح مجلد وبناء تقرير تكرار — مشترك بين النقاط الثلاث"""
        from src.core.duplicate_detector import DuplicateDetector
        from src.core.file_inventory import FileInventory

        directory = _validate_path(folder_path)
        records = list(FileInventory().scan(str(directory), recursive=recursive))
        report = DuplicateDetector(
            similarity_threshold=similarity_threshold
        ).detect(records)
        return records, report

    @_app.post("/api/duplicates/scan")
    async def duplicates_scan(req: DuplicatesScanRequest,
                              _auth: str = Depends(_verify_api_key)):
        _, report = _duplicates_report(
            req.folder_path, req.recursive, req.similarity_threshold)
        return {"summary": report.summary(), "report": report.to_dict()}

    @_app.post("/api/duplicates/preview-deletion")
    async def duplicates_preview_deletion(req: DuplicatesPreviewRequest,
                                          _auth: str = Depends(_verify_api_key)):
        from src.core.duplicate_detector import DuplicateDetector
        from src.core.rule_engine import RuleEngine

        records, report = _duplicates_report(
            req.folder_path, req.recursive, req.similarity_threshold)
        # Ruleset مركّب: قاعدة احتفاظ (tag keep) + قاعدة زائدة (tag redundant
        # وdelete_flag عند flag_redundant) — dry_run فقط، لا يلمس القرص
        ruleset = DuplicateDetector.build_duplicate_ruleset(
            report, flag_redundant=req.flag_redundant)
        plan = RuleEngine(ruleset).dry_run(records)
        return {
            "summary": report.summary(),
            "ruleset_name": ruleset.name,
            "plan": plan.to_dict(),
            "note": ("المقترحات للمراجعة فقط — التنفيذ عبر /api/rules/apply "
                     "مع approved_files، والحذف يحتاج confirm_destructive=true، "
                     "والتراجع عبر /api/rules/undo-batch"),
        }

    @_app.get("/api/duplicates/export-csv")
    async def duplicates_export_csv(
        folder_path: str = Query(..., description="المجلد المراد فحصه"),
        recursive: bool = Query(True),
        similarity_threshold: float = Query(0.92, ge=0.0, le=1.0),
        _auth: str = Depends(_verify_api_key),
    ):
        from datetime import datetime

        _, report = _duplicates_report(
            folder_path, recursive, similarity_threshold)
        rd = report.to_dict()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["group_type", "group_index", "signature", "similarity",
                         "keep", "file_path", "file_name", "file_size", "sha256"])
        for kind, label in (("exact_groups", "exact"), ("near_groups", "near")):
            for idx, group in enumerate(rd[kind]):
                # نفس منطق suggested_keep: الأكبر حجمًا ثم الأبجدية للتعادل
                keep = max(
                    group["files"],
                    key=lambda f: (f["file_size"], f["file_name"] or ""),
                    default=None,
                )
                keep_path = keep["file_path"] if keep else ""
                for f in group["files"]:
                    writer.writerow([
                        label,
                        idx,
                        (group["signature"] or "")[:16],
                        group["similarity"],
                        "yes" if f["file_path"] == keep_path else "no",
                        f["file_path"],
                        f["file_name"],
                        f["file_size"],
                        (f["sha256_hash"] or "")[:16],
                    ])
        # BOM (\ufeff) كي تعرض العربية واسم الملفات بشكل صحيح في Excel
        csv_text = "\ufeff" + buf.getvalue()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return Response(
            content=csv_text.encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition":
                    f'attachment; filename="duplicates_{stamp}.csv"'
            },
        )

    # -------------------------------------------------------------------
    # File Copilot (RAG Chat)
    # -------------------------------------------------------------------

    @_app.post("/api/copilot/chat")
    async def copilot_chat(req: CopilotMessage, _auth: str = Depends(_verify_api_key)):
        copilot = _get_engine("copilot")
        if not copilot:
            raise HTTPException(500, "Copilot engine unavailable")
        return copilot.chat(req.message, req.conversation_id)

    @_app.post("/api/copilot/index")
    async def copilot_index(filepaths: list[str], _auth: str = Depends(_verify_api_key)):
        copilot = _get_engine("copilot")
        if not copilot:
            raise HTTPException(500, "Copilot engine unavailable")
        # Security: validate all file paths
        for fp in filepaths:
            _validate_path(fp)
        count = copilot.index_files(filepaths)
        return {"indexed": count}

    @_app.get("/api/copilot/conversations")
    async def copilot_conversations(_auth: str = Depends(_verify_api_key)):
        copilot = _get_engine("copilot")
        if not copilot:
            raise HTTPException(500, "Copilot engine unavailable")
        return copilot.list_conversations()

    @_app.post("/api/copilot/summarize")
    async def copilot_summarize(filepath: str = Query(...), _auth: str = Depends(_verify_api_key)):
        copilot = _get_engine("copilot")
        if not copilot:
            raise HTTPException(500, "Copilot engine unavailable")
        # Security: validate path
        _validate_path(filepath)
        return {"summary": copilot.summarize_file(filepath)}

    # WebSocket for streaming copilot chat
    @_app.websocket("/api/copilot/ws")
    async def copilot_ws(websocket: WebSocket):
        # Security 1: enforce API key BEFORE accept() — Origin ليس مصادقة
        # (أي عميل غير متصفح لا يرسل Origin أصلاً كان يستطيع الاتصال بلا مفتاح).
        #
        # مقايضة موثّقة: المتصفحات لا تستطيع ضبط headers على WebSocket،
        # لذا يُقبل المفتاح إما من رأس X-API-Key (للعملاء غير المتصفحين —
        # مُفضَّل ولا يُسجَّل في access logs) أو من query param api_key
        # (للمتصفحات — قد يظهر في access logs لخادم uvicorn؛ إن كان ذلك
        # غير مقبول لديك فاستخدم عميلاً يدعم الرأس). الواجهة الويب
        # (web/src/lib/api.ts createCopilotWebSocket) تحتاج تحديثاً لتضمين
        # api_key في الـURL عند تفعيل المصادقة.
        if _API_KEY:
            # المفتاح من: رأس X-API-Key (المُفضَّل للعملاء غير المتصفحين) أو
            # بروتوكول فرعي ifm-key.<key> (للمتصفحات — لا يظهر في access logs)
            # أو query api_key (قد يظهر في سجلات uvicorn — انظر المقايضة أعلاه)
            sub_key = None
            for _sp in (websocket.headers.get("sec-websocket-protocol") or "").split(","):
                _sp = _sp.strip()
                if _sp.startswith("ifm-key."):
                    sub_key = _sp[len("ifm-key."):]
                    break
            provided = (
                websocket.headers.get("x-api-key", "")
                or sub_key
                or websocket.query_params.get("api_key", "")
            )
            if not provided or not hmac.compare_digest(
                provided.encode(), _API_KEY.encode()
            ):
                # رفض قبل قبول الاتصال — لا قبولاً ثم إغلاقاً
                await websocket.close(code=4401, reason="API key required")
                return
            key_via_subprotocol = bool(sub_key) and hmac.compare_digest(
                sub_key.encode(), _API_KEY.encode()
            )
        else:
            key_via_subprotocol = False

        # Security 2: validate origin (دفاع إضافي ضد المتصفحات — ليس مصادقة)
        origin = websocket.headers.get("origin", "")
        allowed_origins = ["http://localhost:3000", "http://localhost:3001", "http://localhost:8420"]
        if origin and origin not in allowed_origins:
            await websocket.close(code=4003, reason="Origin not allowed")
            return

                # الصدى: عند المصادقة عبر البروتوكول الفرعي نُرجع نفس البروتوكول المفتاحي
        if key_via_subprotocol:
            await websocket.accept(subprotocol=f"ifm-key.{_API_KEY}")
        else:
            await websocket.accept()
        copilot = _get_engine("copilot")
        try:
            while True:
                data = await websocket.receive_json()
                message = data.get("message", "")
                # Security: limit message size
                if len(message) > _MAX_WS_MESSAGE_SIZE:
                    await websocket.send_json({"error": "Message too large"})
                    continue
                conv_id = data.get("conversation_id")
                if copilot and message:
                    result = copilot.chat(message, conv_id)
                    await websocket.send_json(result)
                else:
                    await websocket.send_json({"error": "Invalid message"})
        except WebSocketDisconnect:
            logger.info("WebSocket disconnected")
        except Exception as exc:
            # لا يُسجَّل نص الرسالة ولا أي مفتاح — فقط نوع الخطأ
            logger.error("WebSocket error: %s", type(exc).__name__)

    # -------------------------------------------------------------------
    # Multimodal Processing
    # -------------------------------------------------------------------

    @_app.post("/api/process/image")
    async def process_image(filepath: str = Query(...), fix_scan: bool = Query(True), _auth: str = Depends(_verify_api_key)):
        mm = _get_engine("multimodal")
        if not mm:
            raise HTTPException(500, "Multimodal processor unavailable")
        # Security: validate path
        _validate_path(filepath)
        try:
            return mm.process_image(filepath, fix_scan=fix_scan)
        except SensitiveFileBlockedError as exc:
            raise HTTPException(403, str(exc))

    @_app.post("/api/process/audio")
    async def process_audio(filepath: str = Query(...), _auth: str = Depends(_verify_api_key)):
        mm = _get_engine("multimodal")
        if not mm:
            raise HTTPException(500, "Multimodal processor unavailable")
        # Security: validate path
        _validate_path(filepath)
        try:
            return mm.process_audio(filepath)
        except SensitiveFileBlockedError as exc:
            raise HTTPException(403, str(exc))

    @_app.post("/api/process/video")
    async def process_video(filepath: str = Query(...), _auth: str = Depends(_verify_api_key)):
        mm = _get_engine("multimodal")
        if not mm:
            raise HTTPException(500, "Multimodal processor unavailable")
        # Security: validate path
        _validate_path(filepath)
        try:
            return mm.process_video(filepath)
        except SensitiveFileBlockedError as exc:
            raise HTTPException(403, str(exc))

    @_app.post("/api/process/document")
    async def process_document(filepath: str = Query(...), _auth: str = Depends(_verify_api_key)):
        mm = _get_engine("multimodal")
        if not mm:
            raise HTTPException(500, "Multimodal processor unavailable")
        # Security: validate path
        _validate_path(filepath)
        try:
            return mm.process_document(filepath)
        except SensitiveFileBlockedError as exc:
            raise HTTPException(403, str(exc))

    @_app.post("/api/process/upload")
    async def upload_and_process(file: UploadFile = File(...), _auth: str = Depends(_verify_api_key)):
        """Upload a file and process it based on its type."""
        # Security: sanitize filename to prevent path traversal
        safe_name = _sanitize_filename(file.filename)

        # Check file size
        content = await file.read()
        if len(content) > _MAX_UPLOAD_SIZE:
            raise HTTPException(400, "حجم الملف يتجاوز الحد المسموح (100MB)")

        tmp_dir = Path.home() / ".intellifile" / "uploads"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmp_dir / safe_name
        with open(tmp_path, "wb") as f:
            f.write(content)

        mm = _get_engine("multimodal")
        if not mm:
            raise HTTPException(500, "Multimodal processor unavailable")

        ext = Path(safe_name).suffix.lower()
        try:
            if ext in (".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp", ".gif"):
                return mm.process_image(str(tmp_path))
            elif ext in (".mp3", ".wav", ".ogg", ".flac", ".m4a"):
                return mm.process_audio(str(tmp_path))
            elif ext in (".mp4", ".avi", ".mkv", ".mov"):
                return mm.process_video(str(tmp_path))
            elif ext in (".pdf", ".docx", ".xlsx", ".txt"):
                return mm.process_document(str(tmp_path))
            else:
                return {"path": str(tmp_path), "type": "unknown", "name": safe_name}
        finally:
            # Clean up temp file after processing
            try:
                tmp_path.unlink()
            except Exception:
                pass

    # -------------------------------------------------------------------
    # Medical NER — أُزيل (أسلاك ميتة): وحدة وحدة الكيانات الطبية غير
    # موجودة وPRODUCT_IDENTITY.md يستبعد مكونات NER الطبية من هذا المستودع
    # ("Medical NER components must be removed"). كان الـendpoint يعيد 500
    # دائماً بسبب ImportError، والواجهة كانت توحي بميزة غير موجودة.
    # -------------------------------------------------------------------

    # -------------------------------------------------------------------
    # Organize
    # -------------------------------------------------------------------

    @_app.post("/api/organize")
    async def organize(req: OrganizeRequest, _auth: str = Depends(_verify_api_key)):
        fh = _get_engine("file_handler")
        clf = _get_engine("classifier")
        if not fh or not clf:
            raise HTTPException(500, "File handler or classifier unavailable")

        # Security: validate paths are within allowed directories
        source = _validate_path(req.source_dir)
        target = _validate_path(req.target_dir, must_exist=False) if req.target_dir else source

        if not source.is_dir():
            raise HTTPException(400, f"مجلد المصدر غير موجود: {req.source_dir}")

        organized: dict[str, list[str]] = {}
        errors: list[str] = []
        total = 0

        for item in source.iterdir():
            if not item.is_file():
                continue
            total += 1
            try:
                result = clf.classify_file(str(item))
                category = result.get("category", "أخرى")
                # Security: sanitize category for use as path component
                if not _SAFE_CATEGORY_RE.match(category):
                    category = "أخرى"
                organized.setdefault(category, []).append(item.name)

                if not req.dry_run:
                    fh.move_file(str(item), category, str(target))
            except Exception:
                errors.append(f"{item.name}: error during processing")

        return {
            "organized": organized,
            "dry_run": req.dry_run,
            "total_files": total,
            "errors": errors,
        }

    # -------------------------------------------------------------------
    # Stats
    # -------------------------------------------------------------------

    @_app.get("/api/stats")
    async def get_stats(_auth: str = Depends(_verify_api_key)):
        from src import __version__
        from src.core.config import CATEGORIES
        return {
            "categories": CATEGORIES,
            "version": __version__,
        }

    # -------------------------------------------------------------------
    # File serving for the OCR snippet editor (sandboxed by _validate_path)
    # -------------------------------------------------------------------

    @_app.get("/api/file/serve")
    async def file_serve(filepath: str = Query(..., description="مسار الصورة داخل المجلدات المسموحة"), _auth: str = Depends(_verify_api_key)):
        """يخدم صورة من المجلدات المسموحة لمحرر القصاصات (لا يخرج عن الـsandbox).

        الأمان: يتطلب مفتاح API عند تفعيله، والحاجز الحساسي يُطبق قبل الخدمة —
        صور المرضى/المسارات الحساسة لا تُخدم عبر HTTP إطلاقاً.
        """
        from fastapi.responses import FileResponse
        try:
            validated = _validate_path(filepath, must_exist=True)
        except HTTPException:
            raise
        # حاجز الحساسية: لا تُخدم صور حساسة عبر HTTP (اسم/مسار/هدف رابط)
        if is_sensitive_path(validated):
            raise HTTPException(403, "الملف حساس — لا يُخدم عبر API")
        suffix = validated.suffix.lower()
        media = {
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp", ".bmp": "image/bmp", ".gif": "image/gif",
            ".tif": "image/tiff", ".tiff": "image/tiff",
        }.get(suffix)
        if media is None:
            raise HTTPException(400, "الملف ليس صورة مدعومة")
        return FileResponse(validated, media_type=media)

    # -------------------------------------------------------------------
    # Training snippets (قصاصات قابلة للتدريب) + المسارد الطبية
    # -------------------------------------------------------------------

    @_app.post("/api/snippets")
    async def create_snippet(req: SnippetCreate, _auth: str = Depends(_verify_api_key)):
        from src.db.snippet_db import SnippetDB, TrainingSnippet
        if req.bbox.x2 <= req.bbox.x1 or req.bbox.y2 <= req.bbox.y1:
            raise HTTPException(400, "bbox غير صالح — يتطلب x2 > x1 و y2 > y1")
        db = SnippetDB()
        snippet = TrainingSnippet(
            source_image=req.source_image,
            level=req.level,  # type: ignore[arg-type]
            bbox=(req.bbox.x1, req.bbox.y1, req.bbox.x2, req.bbox.y2),
            text=req.text, ocr_text=req.ocr_text,
            confidence=req.confidence, language=req.language,
            category=req.category,
        )
        snippet_id = db.insert(snippet)
        return {"id": snippet_id, **db.to_dict(snippet) | {"id": snippet_id}}

    @_app.get("/api/snippets")
    async def list_snippets(
        status: str = Query("", description="فلترة بالحالة: pending|approved|rejected"),
        source_image: str = Query("", description="فلترة بالصورة المصدر"),
        limit: int = Query(100, ge=1, le=1000),
        _auth: str = Depends(_verify_api_key),
    ):
        from src.db.snippet_db import SnippetDB
        db = SnippetDB()
        if source_image:
            snippets = db.get_by_source(source_image)
        elif status:
            snippets = db.list_by_status(status)  # type: ignore[arg-type]
        else:
            conn = db._connect()
            rows = conn.execute("SELECT * FROM snippets ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            conn.close()
            snippets = [db._row_to_snippet(r) for r in rows]
        return {"items": [db.to_dict(s) for s in snippets[:limit]], "count": len(snippets)}

    @_app.get("/api/snippets/stats")
    async def snippet_stats(_auth: str = Depends(_verify_api_key)):
        from src.db.snippet_db import SnippetDB
        return SnippetDB().stats()

    @_app.patch("/api/snippets/{snippet_id}")
    async def update_snippet(snippet_id: int, req: SnippetUpdate, _auth: str = Depends(_verify_api_key)):
        from src.db.snippet_db import SnippetDB
        db = SnippetDB()
        changed = False
        if req.bbox is not None:
            if req.bbox.x2 <= req.bbox.x1 or req.bbox.y2 <= req.bbox.y1:
                raise HTTPException(400, "bbox غير صالح — يتطلب x2 > x1 و y2 > y1")
            changed |= db.update_bbox(
                snippet_id, (req.bbox.x1, req.bbox.y1, req.bbox.x2, req.bbox.y2)
            )
        if req.text is not None:
            changed |= db.update_text(snippet_id, req.text)
        if req.category is not None:
            changed |= db.update_category(snippet_id, req.category)
        if not changed:
            raise HTTPException(404, "القصاصة غير موجودة أو لا توجد تغييرات")
        updated = db.get(snippet_id)
        return {"ok": True, "id": snippet_id, "snippet": db.to_dict(updated) if updated else None}

    @_app.post("/api/snippets/{snippet_id}/approve")
    async def approve_snippet(snippet_id: int, req: SnippetReview, _auth: str = Depends(_verify_api_key)):
        from src.db.snippet_db import SnippetDB
        if not SnippetDB().approve(snippet_id, req.verified_by):
            raise HTTPException(404, "القصاصة غير موجودة")
        return {"ok": True, "status": "approved"}

    @_app.post("/api/snippets/{snippet_id}/reject")
    async def reject_snippet(snippet_id: int, req: SnippetReview, _auth: str = Depends(_verify_api_key)):
        from src.db.snippet_db import SnippetDB
        if not SnippetDB().reject(snippet_id, req.reason):
            raise HTTPException(404, "القصاصة غير موجودة")
        return {"ok": True, "status": "rejected"}

    @_app.delete("/api/snippets/{snippet_id}")
    async def delete_snippet(snippet_id: int, _auth: str = Depends(_verify_api_key)):
        from src.db.snippet_db import SnippetDB
        if not SnippetDB().delete(snippet_id):
            raise HTTPException(404, "القصاصة غير موجودة")
        return {"ok": True, "deleted": snippet_id}

    @_app.post("/api/snippets/export-hf")
    async def export_snippets_hf(
        include_unchanged: bool = Query(False),
        _auth: str = Depends(_verify_api_key),
    ):
        """تصدير القصاصات المعتمدة محليًا JSONL — الرفع إلى HF خطوة منفصلة صريحة."""
        from src.services.hf_exporter import HFExporter
        from src.db.snippet_db import SnippetDB
        exporter = HFExporter(SnippetDB())
        out = exporter.export(include_unchanged=include_unchanged)
        return {"ok": True, "export_path": str(out)}

    @_app.post("/api/snippets/export-hf/push")
    async def push_snippets_hf(
        x_hf_token: str = Header("", alias="X-HF-Token"),
        _auth: str = Depends(_verify_api_key),
    ):
        """رفع صريح إلى HuggingFace — التوكن في رأس الطلب فقط.

        الأمان: كان التوكن يُمرَّر عبر Query Parameter فيتسرب إلى access
        logs وURLs؛ الآن Header (X-HF-Token) ولا يُسجَّل في أي سجل ولا
        يظهر في رسائل الأخطاء ولا يُخزَّن.
        """
        if not x_hf_token or len(x_hf_token) < 8:
            raise HTTPException(
                400,
                "توكن HuggingFace مطلوب في رأس الطلب X-HF-Token "
                "(لا يُمرَّر في URL إطلاقاً)",
            )
        from src.services.hf_exporter import HFExporter
        from src.db.snippet_db import SnippetDB
        try:
            url = HFExporter(SnippetDB()).push_to_hf(x_hf_token)
        except (ValueError, RuntimeError) as exc:
            # رسالة الخطأ من المكتبة قد تحتوي بيانات — لا نُمرر التوكن ولا
            # نعيد تفاصيل الاستثناء كما هي
            raise HTTPException(400, "فشل الرفع إلى HuggingFace — تحقق من التوكن والصلاحيات")
        return {"ok": True, "url": url}

    @_app.get("/api/snippets/lines")
    async def snippet_lines(
        source_image: str = Query(..., description="مسار الصورة الأصلية"),
        approved_only: bool = Query(False, description="المعتمدات فقط"),
        _auth: str = Depends(_verify_api_key),
    ):
        """تجميع القصاصات في سطور بترتيب RTL الصحيح — معاينة قبل التصدير.

        المرحلة 3 (محادثة DeepSeek): line_aggregator يرتب الكلمات داخل كل سطر
        بحسب x2 تنازليًا (يمين ← يسار) لتفادي النص المقلوب.
        """
        from src.db.snippet_db import SnippetDB
        from src.services.line_aggregator import LineAggregator
        db = SnippetDB()
        snippets = db.get_by_source(source_image)
        if approved_only:
            snippets = [s for s in snippets if s.status == "approved"]
        rows = [
            {
                "id": s.id,
                "bbox": list(s.bbox),
                "text": s.text or s.ocr_text,
                "confidence": s.confidence,
                "source": "snippet-db",
            }
            for s in snippets
        ]
        lines = LineAggregator().aggregate(rows, reading_direction="rtl")
        return {
            "lines": [ln.to_dict() for ln in lines],
            "count": len(lines),
            "words": sum(ln.word_count for ln in lines),
        }

    @_app.post("/api/snippets/validate")
    async def validate_snippets(
        source_image: str = Query(..., description="مسار الصورة الأصلية"),
        approved_only: bool = Query(True, description="المعتمدات فقط (افتراضي)"),
        _auth: str = Depends(_verify_api_key),
    ):
        """بوابات الجودة قبل التصدير — bbox/نص/ثقة/أرقام/وحدات طبية.

        المرحلة 3 (محادثة DeepSeek): dataset_validator يفحص أن الأرقام لم
        تتغير بين ocr_text والنص المصحح (guardrails) ووحدات الجرعات الطبية.
        """
        from src.db.snippet_db import SnippetDB
        from src.services.dataset_validator import DatasetValidator
        db = SnippetDB()
        snippets = db.get_by_source(source_image)
        if approved_only:
            snippets = [s for s in snippets if s.status == "approved"]
        rows = [
            {
                "id": s.id,
                "bbox": list(s.bbox),
                "text": s.text,
                "ocr_text": s.ocr_text,
                "confidence": s.confidence,
                "category": s.category,
            }
            for s in snippets
        ]
        result = DatasetValidator().validate_all(rows, source_image)
        return result.to_dict()

    @_app.get("/api/glossary/suggest")
    async def glossary_suggest(
        text: str = Query(..., min_length=1, description="نص جزئي للبحث"),
        limit: int = Query(8, ge=1, le=25),
        _auth: str = Depends(_verify_api_key),
    ):
        """اقتراحات المسرد الطبي (عربي/إنجليزي) لمحرر OCR — دون اتصال."""
        from src.core.glossary_service import get_glossary_service
        suggestions = get_glossary_service().suggest(text, limit=limit)
        return {"suggestions": suggestions, "count": len(suggestions)}

    @_app.get("/api/glossary/info")
    async def glossary_info(_auth: str = Depends(_verify_api_key)):
        from src.core.glossary_service import get_glossary_service
        svc = get_glossary_service()
        return {"path": str(svc.path), "terms": svc.size}

    # -------------------------------------------------------------------
    # عقد الخطأ الموحد (الجزء 7.2): كل IFMException → JSON عربي منظم
    # -------------------------------------------------------------------

    @_app.middleware("http")
    async def _add_request_id(request: Request, call_next):
        request.state.request_id = (
            request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        )
        return await call_next(request)

    @_app.exception_handler(IFMException)
    async def _ifm_exception_handler(request: Request, exc: IFMException):
        logger.warning(
            "IFM error %s: %s | %s", exc.code, exc.message_ar, exc.detail
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.code,
                "message": exc.message_ar,
                "detail": exc.detail,
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @_app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("خطأ غير معالج في %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": "internal_error",
                "message": "حدث خطأ غير متوقع. راجع سجلات الخادم.",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    return _app



# When run directly: uvicorn src.api.server:app --port 8421
app = create_app()
