"""Keep PyTorch and FAISS OpenMP runtimes in separate processes on Windows."""
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from multiprocessing import get_context


@cache
def _model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer("BAAI/bge-base-en-v1.5")


def _encode(texts, options):
    return _model().encode(texts, **options)


class WindowsEncoder:
    def __init__(self):
        self.worker = ProcessPoolExecutor(1, mp_context=get_context("spawn"))

    def encode(self, texts, **options):
        return self.worker.submit(_encode, texts, options).result()


@cache
def embedding_model():
    return WindowsEncoder() if sys.platform == "win32" else _model()


def release_embedding_worker():
    if sys.platform == "win32" and embedding_model.cache_info().currsize:
        embedding_model().worker.shutdown(wait=True)
        embedding_model.cache_clear()
