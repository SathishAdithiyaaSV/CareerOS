"""Local CPU sentence embeddings for user-approved project facts."""
from functools import lru_cache
import math

from app.services.live_monitor import emit
from app.core.config import get_settings

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_KEY = f"{MODEL_ID}@{MODEL_REVISION}"
DIMENSION = 384


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer
    settings = get_settings()
    if settings.embedding_model != MODEL_ID or settings.embedding_dimension != DIMENSION:
        raise ValueError("Embedding configuration does not match the database model and dimension")
    model = SentenceTransformer(MODEL_ID, revision=MODEL_REVISION, device="cpu", trust_remote_code=False)
    if model.get_sentence_embedding_dimension() != DIMENSION:
        raise ValueError("Unexpected local embedding dimension")
    return model


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts or any(not text.strip() or len(text) > 12000 for text in texts):
        raise ValueError("Embedding text is empty or exceeds the size limit")
    emit("Tool", "Local MiniLM", f"Embed {len(texts)} skill names for vector comparison.")
    vectors = _model().encode(texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
    output = [row.tolist() for row in vectors]
    if any(len(row) != DIMENSION or not all(math.isfinite(value) for value in row) for row in output):
        raise ValueError("Local embedding output is invalid")
    return output
