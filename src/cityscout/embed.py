"""Place documents, full-text vectors and embeddings.

Build/refresh them: uv run python -m cityscout.embed berlin
Only rows whose document (or the model) changed are re-embedded.
"""
import hashlib
import os
import sys
import time

import httpx

from . import db

# Both via the Jina API (JINA_API_KEY). Gemini's free tier embeds only 1,000 texts a day: too few for 14k places.
EMBED_MODEL = "jina-embeddings-v5-text-small"          # multilingual, 1024 dims
DIMS = 1024
RERANK_MODEL = "jina-reranker-v2-base-multilingual"    # same model M2 ran locally; skipped without a key
RETRIES = 5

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


def _jina(path, body, timeout):
    r = httpx.post(f"https://api.jina.ai/v1/{path}", json=body, timeout=timeout,
                   headers={"Authorization": f"Bearer {os.environ['JINA_API_KEY']}"})
    r.raise_for_status()
    return r.json()


def _embed(texts, task):
    """Jina embeddings, one vector per text. Retries 429/5xx (rate limits are per minute)."""
    db.dsn()   # loads .env
    for attempt in range(RETRIES + 1):
        try:
            data = _jina("embeddings", {"model": EMBED_MODEL, "task": task, "dimensions": DIMS, "input": texts},
                         timeout=60)["data"]
            return [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
        except httpx.HTTPStatusError as e:
            if attempt == RETRIES or not (e.response.status_code == 429 or e.response.status_code >= 500):
                raise
        except httpx.TransportError:
            if attempt == RETRIES:
                raise
        time.sleep(min(60, 5 * 2 ** attempt))


def embed_query(text):
    return _embed([text], "retrieval.query")[0]


def rerank(query, docs):
    """Jina cross-encoder scores for docs (same order), or None without a key or on any error."""
    if not os.environ.get("JINA_API_KEY") or not docs:
        return None
    try:
        res = _jina("rerank", {"model": RERANK_MODEL, "query": query, "documents": docs, "return_documents": False},
                    timeout=4)["results"]
        scores = [0.0] * len(docs)
        for x in res:
            scores[x["index"]] = x["relevance_score"]
        return scores
    except (httpx.HTTPError, KeyError, ValueError) as e:
        print(f"rerank skipped: {e!r}")
        return None


def sync(conn, city, batch=64, pace_s=0.5):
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
            vecs = _embed([d for _, _, d, _ in chunk], "retrieval.passage")
            cur.executemany(
                "UPDATE places SET doc = %s, doc_tsv = to_tsvector('simple', unaccent(%s)), "
                "embedding = %s::vector, embed_hash = %s WHERE osm_type = %s AND osm_id = %s",
                [(d, d, "[" + ",".join(f"{x:.6f}" for x in v) + "]", h, t, o)
                 for (t, o, d, h), v in zip(chunk, vecs)])
            conn.commit()
            print(f"  {i + len(chunk)}/{len(todo)}", end="\r")
            time.sleep(pace_s)   # stay inside the free tier's per-minute limit
    print(f"embedded {len(todo)} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    slug = sys.argv[1] if len(sys.argv) > 1 else "berlin"
    with db.connect() as conn:
        db.apply_schema(conn)
        sync(conn, db.load_city(slug)["slug"])
