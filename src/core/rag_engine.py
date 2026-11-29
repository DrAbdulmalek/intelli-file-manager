"""محرك RAG - توليد معزز بالاسترجاع للإجابة عن أسئلة الملفات"""
import logging
from typing import List, Optional
from pathlib import Path

logger = logging.getLogger(__name__)


class RAGEngine:
    """محرك RAG باستخدام ChromaDB"""

    def __init__(self, config=None, ai_engine=None):
        # دعم التوافق مع الإصدارات القديمة والجديدة
        if config is None:
            from .config import Config
            self.config = Config()
        else:
            self.config = config
        
        self.ai_engine = ai_engine
        self._persist_dir = getattr(self.config, 'vector_db_path', None) or str(Path.home() / ".intellifile" / "vectors")
        self._client = None
        self._embedding_function = None
        self._init_chroma()
        self._init_embeddings()

    def _init_chroma(self):
        """تهيئة ChromaDB"""
        try:
            import chromadb
            self._client = chromadb.PersistentClient(path=str(Path(self._persist_dir).expanduser()))
            logger.info("تم تهيئة ChromaDB")
        except ImportError:
            logger.error("chromadb غير مثبت")
        except Exception as e:
            logger.error(f"خطأ في تهيئة ChromaDB: {e}")

    def _init_embeddings(self):
        """تهيئة دالة التضمين"""
        if not self._client:
            logger.warning("ChromaDB غير مهيأ، لن يتم استخدام التضمين")
            self._embedding_function = None
            return
        
        try:
            from chromadb.utils import embedding_functions
            self._embedding_function = embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name="all-MiniLM-L6-v2"
            )
            logger.info("تم تهيئة دالة التضمين")
        except Exception as e:
            logger.warning(f"فشل تهيئة دالة التضمين: {e}")
            self._embedding_function = None

    def ingest_file(self, filepath: str, chunk_size: int = 500) -> int:
        """استيعاب ملف في قاعدة المعرفة"""
        if not self._client:
            return 0

        path = Path(filepath)
        collection_name = path.stem.replace(" ", "_")[:50]

        try:
            # استخراج النص
            text = self._extract_text(filepath)
            if not text:
                return 0

            chunks = self._chunk_text(text, chunk_size)
            collection = self._client.get_or_create_collection(
                name=collection_name, metadata={"hnsw:space": "cosine"}
            )

            ids = [f"{collection_name}_{i}" for i in range(len(chunks))]
            metadatas = [{"source": str(path), "chunk": i} for i in range(len(chunks))]
            documents = chunks

            if ids:
                collection.add(ids=ids, documents=documents, metadatas=metadatas)
                logger.info(f"تم استيعاب {len(chunks)} مقطع من {path.name}")
            return len(chunks)
        except Exception as e:
            logger.error(f"خطأ في استيعاب {filepath}: {e}")
            return 0

    def index_documents(self, filepaths: List[str], chunk_size: int = 500) -> int:
        """فهرسة قائمة ملفات في قاعدة المعرفة (اسم شائع لـ ingest_file)"""
        total = 0
        for fp in filepaths:
            total += self.ingest_file(fp, chunk_size=chunk_size)
        return total

    def semantic_search(self, query: str, top_k: int = 5) -> List[dict]:
        """بحث دلالي يعيد قائمة نتائج تحتوي على اسم الملف والتشابه والمحتوى"""
        if not self._client:
            return []

        results: List[dict] = []
        try:
            for collection_name in self._list_collection_names():
                try:
                    collection = self._client.get_collection(collection_name)
                    count = collection.count()
                    if count == 0:
                        continue
                    res = collection.query(
                        query_texts=[query],
                        n_results=min(top_k, count),
                    )
                    docs = res.get("documents", [[]])[0]
                    metas = res.get("metadatas", [[]])[0]
                    dists = res.get("distances", [[]])[0]
                    for doc, meta, dist in zip(docs, metas, dists):
                        source = Path(meta.get("source", "")).name if meta else "Unknown"
                        results.append({
                            "file_name": source,
                            "path": meta.get("source", "") if meta else "",
                            "content": doc,
                            "similarity": max(0.0, 1.0 - float(dist)),
                        })
                except Exception:
                    continue

            results.sort(key=lambda r: r["similarity"], reverse=True)
            return results[:top_k]
        except Exception as e:
            logger.error(f"خطأ في البحث الدلالي: {e}")
            return results

    def query(self, question: str, n_results: int = 5) -> str:
        """البحث عن إجابة لسؤال"""
        if not self._client:
            return "خطأ: ChromaDB غير متاح"

        try:
            # البحث في جميع المجميعات
            results_text = []
            for collection_name in self._list_collection_names():
                try:
                    collection = self._client.get_collection(collection_name)
                    results = collection.query(
                        query_texts=[question],
                        n_results=min(n_results, collection.count())
                    )
                    for doc in results["documents"][0]:
                        results_text.append(doc)
                except Exception:
                    continue

            if not results_text:
                return "لم يتم العثور على نتائج."

            context = "\n\n".join(f"[مقطع {i+1}]: {t}" for i, t in enumerate(results_text[:5]))
            prompt = (
                f"بناءً على المعلومات التالية، أجب عن السؤال:\n"
                f"السؤال: {question}\n\n"
                f"المعلومات:\n{context}\n\n"
                f"أجب باختصار ودقة بالعربية."
            )

            try:
                import ollama
                client = ollama.Client()
                # استخدام نموذج موحد llama3.2
                response = client.chat("llama3.2", messages=[
                    {"role": "system", "content": "أنت مساعد ذكي. أجب بالعربية بدقة."},
                    {"role": "user", "content": prompt}
                ])
                return response["message"]["content"]
            except Exception:
                return f"تم العثور على {len(results_text)} مقطع متعلق. لكن لا يمكن الاتصال بـ Ollama."

        except Exception as e:
            logger.error(f"خطأ في الاستعلام: {e}")
            return f"خطأ: {e}"

    def _list_collection_names(self) -> List[str]:
        """قائمة أسماء المجميعات"""
        if not self._client:
            return []
        try:
            return [c.name for c in self._client.list_collections()]
        except Exception:
            return []

    def _extract_text(self, filepath: str) -> str:
        """استخراج نص من ملف"""
        path = Path(filepath)
        ext = path.suffix.lower()
        try:
            if ext in (".txt", ".md", ".csv", ".json", ".yaml", ".yml"):
                return path.read_text(encoding="utf-8", errors="ignore")
            elif ext == ".pdf":
                import pdfplumber
                with pdfplumber.open(filepath) as pdf:
                    return "\n".join(p.extract_text() or "" for p in pdf.pages)
            elif ext == ".docx":
                from docx import Document
                doc = Document(filepath)
                return "\n".join(p.text for p in doc.paragraphs)
        except Exception as e:
            logger.debug(f"خطأ في قراءة {filepath}: {e}")
        return ""

    def _chunk_text(self, text: str, chunk_size: int) -> List[str]:
        """تقسيم النص إلى مقاطع"""
        if len(text) <= chunk_size:
            return [text]
        chunks = []
        words = text.split()
        for i in range(0, len(words), chunk_size):
            chunk = " ".join(words[i:i + chunk_size])
            chunks.append(chunk)
        return chunks
