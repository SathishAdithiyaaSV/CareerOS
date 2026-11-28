import os
import pytest

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_MODEL_TESTS") != "1", reason="requires local model weights")


def test_model_produces_valid_cpu_embeddings():
    from app.integrations.local_embeddings import embed_texts
    vectors = embed_texts(["Python web backend", "Build an API in Python"])
    assert len(vectors) == 2
    assert len(vectors[0]) == 384
    assert sum(a*b for a, b in zip(*vectors, strict=True)) > 0.3
