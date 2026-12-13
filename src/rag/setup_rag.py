import faiss
import numpy as np
from langchain.embeddings import HuggingFaceEmbeddings

# Initialize embeddings model (replace with actual model)
embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")

def embed_code(code):
    return embeddings.embed_query(code)

def build_rag_index(code_snippets):
    # Convert code snippets to embeddings
    vectors = np.array([embed_code(code) for code in code_snippets])
    # Create FAISS index
    index = faiss.IndexFlatL2(vectors.shape[1])
    index.add(vectors)
    return index

if __name__ == "__main__":
    code_snippets = [
        "def add(a, b): return a + b",
        "def subtract(a, b): return a - b"
    ]
    index = build_rag_index(code_snippets)
    print("RAG index built with", index.ntotal, "vectors")
