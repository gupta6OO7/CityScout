"""Place documents, full-text vectors and embeddings.

Build/refresh them: uv run python -m cityscout.embed berlin
Only rows whose document (or the model) changed are re-embedded.
"""
import hashlib
import sys
import time
from functools import cache

from . import db

EMBED_MODEL = "intfloat/multilingual-e5-small"   # 384 dims; needs "query: " / "passage: " prefixes
RERANK_MODEL = "jinaai/jina-reranker-v2-base-multilingual"

CATEGORY_WORDS = {
    "cafe": "café", "restaurant": "restaurant", "bar": "bar", "pub": "pub", "fast_food": "fast food imbiss",
    "biergarten": "biergarten beer garden", "ice_cream": "ice cream eis", "nightclub": "nightclub club",
    "food_court": "food court", "bakery": "bakery bäckerei",
}
ATTR_WORDS = {"wifi": "wifi", "outdoor_seating": "outdoor seating", "vegan": "vegan",
              "vegetarian": "vegetarian", "wheelchair": "wheelchair accessible"}


def place_doc(name, category, cuisine, attrs):
    """'Milchmädchen | café | cuisine: coffee shop | wifi, outdoor seating'. `attrs` maps attr -> tri."""
    parts = [name or "(no name)", CATEGORY_WORDS.get(category, category.replace("_", " "))]
    if cuisine:
        parts.append("cuisine: " + ", ".join(c.replace("_", " ") for c in cuisine))
    yes = [ATTR_WORDS[a] for a in ATTR_WORDS if attrs.get(a) == "yes"]
    if yes:
        parts.append(", ".join(yes))
    return " | ".join(parts)


@cache
def embedder():
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType
    if EMBED_MODEL not in {m["model"] for m in TextEmbedding.list_supported_models()}:
        TextEmbedding.add_custom_model(
            model=EMBED_MODEL, pooling=PoolingType.MEAN, normalization=True,
            sources=ModelSource(hf=EMBED_MODEL), dim=384, model_file="onnx/model.onnx")
    return TextEmbedding(EMBED_MODEL)


@cache
def reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    return TextCrossEncoder(RERANK_MODEL)


def embed_query(text):
    return next(iter(embedder().embed(["query: " + text])))


def sync(conn, city, batch=256):
    """Recompute doc + tsvector for every place; embed those whose sha1(model + doc) changed."""
    rows = conn.execute(
        f"SELECT osm_type, osm_id, name, category, cuisine, {', '.join(ATTR_WORDS)}, embed_hash "
        "FROM places WHERE city = %s", (city,)).fetchall()
    todo = []
    for r in rows:
        doc = place_doc(r[2], r[3], r[4], dict(zip(ATTR_WORDS, r[5:10])))
        h = hashlib.sha1(f"{EMBED_MODEL}\n{doc}".encode()).hexdigest()
        if h != r[10]:
            todo.append((r[0], r[1], doc, h))
    print(f"{len(rows)} places, {len(todo)} to embed")
    t0 = time.time()
    with conn.cursor() as cur:
        for i in range(0, len(todo), batch):
            chunk = todo[i:i + batch]
            vecs = embedder().embed(["passage: " + d for _, _, d, _ in chunk], batch_size=batch)
            cur.executemany(
                "UPDATE places SET doc = %s, doc_tsv = to_tsvector('simple', unaccent(%s)), "
                "embedding = %s::vector, embed_hash = %s WHERE osm_type = %s AND osm_id = %s",
                [(d, d, "[" + ",".join(f"{x:.6f}" for x in v) + "]", h, t, o)
                 for (t, o, d, h), v in zip(chunk, vecs)])
            conn.commit()
            print(f"  {i + len(chunk)}/{len(todo)}", end="\r")
    print(f"embedded {len(todo)} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    slug = sys.argv[1] if len(sys.argv) > 1 else "berlin"
    with db.connect() as conn:
        db.apply_schema(conn)
        sync(conn, db.load_city(slug)["slug"])
