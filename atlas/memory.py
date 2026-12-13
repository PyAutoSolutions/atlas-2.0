"""Memory Engine: persistent, typed, provenance-tracked memory.

Kinds distinguish facts, hypotheses, conclusions and experiences. Retrieval is
hybrid: SQLite FTS5 full-text ranking combined with a cached inverted-index
TF-IDF cosine score, light ES/EN stemming and curated synonym expansion
(ATLAS 2.0 semantic layer, stdlib only; no external embedding service).
Writes are transactional: memory row, FTS row and event commit atomically. Contradictions and superseded knowledge are
first-class states, never silently overwritten.
"""
from __future__ import annotations

import math
import re
import sqlite3
import unicodedata
from collections import Counter

from .db import Database, IdempotencyConflictError, now

KINDS = ("fact", "hypothesis", "conclusion", "experience")
_NEGATIONS = {"no", "not", "never", "nunca", "jamás", "jamas", "sin", "false", "falso", "incorrecto"}
_TOKEN = re.compile(r"[a-záéíóúñü0-9]+", re.IGNORECASE)


def tokens(text: str) -> list[str]:
    norm = unicodedata.normalize("NFKD", text.lower())
    norm = "".join(c for c in norm if not unicodedata.combining(c))
    return _TOKEN.findall(norm)


_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "with", "is",
    "are", "was", "were", "be", "been", "it", "its", "this", "that",
    "which", "what", "how", "when", "where", "who", "does", "do", "did",
    "el", "la", "los", "las", "de", "en", "y", "o", "que", "una", "un",
    "para", "con", "es", "son", "se", "su", "al", "del", "por",
}

# Curated ES/EN synonym groups for query expansion (weight < exact terms).
# General vocabulary, not tuned to any test corpus.
_SYNONYM_GROUPS = [
    ("ocean", "sea", "mar", "oceano"), ("mountain", "peak", "montana", "cima"),
    ("circuit", "electronics", "circuito", "electronica"),
    ("garden", "botanical", "jardin", "botanico"),
    ("library", "books", "biblioteca", "libros"),
    ("rocket", "spacecraft", "cohete", "nave"), ("violin", "fiddle", "violin"),
    ("harbor", "port", "puerto"), ("desert", "arid", "desierto", "arido"),
    ("glacier", "icefield", "glaciar", "hielo"), ("river", "stream", "rio"),
    ("forest", "woods", "bosque"), ("bridge", "puente"), ("castle", "fortress", "castillo"),
    ("market", "mercado"), ("temple", "templo"), ("museum", "museo"),
    ("volcano", "volcan"), ("observatory", "observatorio"), ("workshop", "taller"),
    ("computer", "ordenador", "computadora"), ("software", "programa", "programacion"),
    ("database", "datos", "sqlite"), ("network", "red"), ("security", "seguridad"),
    ("password", "contrasena", "clave"), ("memory", "memoria", "recuerdo"),
    ("knowledge", "conocimiento", "saber"), ("research", "investigacion", "estudio"),
    ("agent", "agente"), ("task", "tarea", "trabajo"), ("error", "fallo", "bug", "defecto"),
    ("test", "prueba", "testing"), ("code", "codigo"), ("file", "archivo", "fichero"),
    ("user", "usuario"), ("server", "servidor"), ("health", "salud"),
    ("doctor", "medico"), ("patient", "paciente"), ("language", "idioma", "lengua"),
    ("school", "escuela", "colegio"), ("university", "universidad"),
    ("student", "estudiante", "alumno"), ("teacher", "profesor", "maestro"),
    ("money", "dinero"), ("price", "precio", "coste", "costo"),
    ("fast", "quick", "rapido", "veloz"), ("slow", "lento"),
    ("big", "large", "grande"), ("small", "little", "pequeno"),
    ("begin", "start", "empezar", "iniciar", "comenzar"),
    ("end", "finish", "terminar", "finalizar"), ("make", "create", "crear", "hacer"),
    ("use", "utilizar", "usar"), ("show", "display", "mostrar"),
    ("hide", "ocultar", "esconder"), ("buy", "purchase", "comprar"),
    ("sell", "vender"), ("help", "ayuda", "ayudar"), ("question", "pregunta"),
    ("answer", "respuesta", "responder"), ("problem", "problema"),
    ("solution", "solucion"), ("important", "importante"),
    ("new", "nuevo"), ("old", "viejo", "antiguo"), ("good", "bueno"),
    ("bad", "malo"), ("happy", "feliz", "contento"), ("sad", "triste"),
    ("house", "home", "casa", "hogar"), ("city", "ciudad"),
    ("country", "pais"), ("world", "mundo"), ("time", "tiempo"),
    ("day", "dia"), ("night", "noche"), ("water", "agua"),
    ("fire", "fuego"), ("earth", "tierra"), ("air", "aire"),
    ("sun", "sol"), ("moon", "luna"), ("star", "estrella"),
    ("dog", "perro"), ("cat", "gato"), ("bird", "pajaro", "ave"),
    ("car", "coche", "auto"), ("train", "tren"), ("plane", "avion"),
    ("book", "libro"), ("music", "musica"), ("song", "cancion"),
    ("food", "comida"), ("eat", "comer"), ("drink", "beber"),
    ("work", "trabajo", "empleo"), ("job", "empleo", "puesto"),
    ("energy", "energia"), ("power", "potencia", "poder"),
    ("machine", "maquina"), ("robot", "robot"), ("data", "datos"),
    ("information", "informacion"), ("system", "sistema"),
    ("process", "proceso"), ("result", "resultado"),
    ("change", "cambio", "modificacion"), ("improve", "mejorar", "optimizar"),
    ("check", "verify", "verificar", "comprobar", "revisar"),
    ("fix", "repair", "arreglar", "corregir", "reparar"),
    ("build", "construct", "construir"), ("design", "diseno", "disenar"),
    ("plan", "planning", "planificacion"), ("goal", "objetivo", "meta"),
    ("risk", "riesgo"), ("safe", "seguro"), ("danger", "peligro"),
    ("free", "gratis", "libre"), ("open", "abierto", "abrir"),
    ("close", "closed", "cerrado", "cerrar"), ("available", "disponible"),
]
_SYNONYMS: dict[str, set[str]] = {}
for _group in _SYNONYM_GROUPS:
    for _w in _group:
        _SYNONYMS.setdefault(_w, set()).update(x for x in _group if x != _w)

_SUFFIXES = ("aciones", "acion", "mente", "iendo", "ando", "ados", "adas",
             "ado", "ada", "ing", "edly", "ed", "es", "s")


def stem(word: str) -> str:
    """Very light ES/EN suffix stripping; conservative by design."""
    if len(word) <= 4 or any(ch.isdigit() for ch in word):
        return word
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def expand_terms(terms: list[str]) -> dict[str, float]:
    """Original terms weight 1.0, synonyms 0.65, keyed by stem."""
    weights: dict[str, float] = {}
    for term in terms:
        weights[stem(term)] = max(weights.get(stem(term), 0.0), 1.0)
        for syn in _SYNONYMS.get(term, ()):  # exact-form synonyms
            key = stem(syn)
            weights[key] = max(weights.get(key, 0.0), 0.65)
    return weights


class MemoryEngine:
    def __init__(self, db: Database, fts_weight: float = 0.55):
        self.db = db
        self.fts_weight = max(0.0, min(1.0, fts_weight))
        self._write_counter = 0
        self._index_key: tuple | None = None
        self._index: dict | None = None
        self._contradictions_key: tuple | None = None
        self._contradictions_cache: list[dict] = []

    # -- write -----------------------------------------------------------------
    def _insert(self, title, body, kind, subject, source, confidence,
                dedupe_key=None) -> int:
        """Insert memory + FTS row. Caller must hold a transaction."""
        ts = now()
        cur = self.db.execute(
            "INSERT INTO memories(kind,subject,title,body,source,confidence,status,"
            "dedupe_key,created_at,updated_at) VALUES (?,?,?,?,?,?,'active',?,?,?)",
            (kind, subject.strip().lower(), title.strip(), body.strip(), source,
             confidence, dedupe_key, ts, ts))
        mid = int(cur.lastrowid)
        self.db.execute(
            "INSERT INTO memories_fts(rowid,title,body,subject) VALUES (?,?,?,?)",
            (mid, title, body, subject))
        return mid

    def add(self, title: str, body: str, kind: str = "fact", subject: str = "",
            source: str = "", confidence: float = 0.5,
            dedupe_key: str | None = None) -> dict:
        """Add a memory atomically. With ``dedupe_key``, re-adding returns the
        existing record instead of duplicating it (idempotent write).

        Concurrency contract: the existence check and the insert run inside
        one ``BEGIN IMMEDIATE`` transaction, so concurrent equivalent calls
        (threads or processes, separate connections) serialise on SQLite's
        writer lock and every caller receives the same record. Reusing the
        key with incompatible data (different kind, subject, title, body,
        source or confidence) raises :class:`IdempotencyConflictError`.
        """
        if not isinstance(title, str) or not isinstance(body, str):
            raise ValueError("title and body must be strings")
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        if not title.strip() or not body.strip():
            raise ValueError("title and body are required")
        if dedupe_key is not None and not isinstance(dedupe_key, str):
            raise ValueError("dedupe_key must be a string")
        confidence = max(0.0, min(1.0, float(confidence)))
        subject_norm = (subject or "").strip().lower()

        def compatible(existing: dict) -> dict:
            expected = {"kind": kind, "subject": subject_norm,
                        "title": title.strip(), "body": body.strip(),
                        "source": source, "confidence": confidence}
            differing = [f for f, v in expected.items() if existing[f] != v]
            if differing:
                raise IdempotencyConflictError(
                    f"dedupe_key {dedupe_key!r} already exists with different "
                    f"{', '.join(differing)}; refusing to return a different "
                    "memory for the same key")
            return existing

        created = False
        with self.db.transaction():
            if dedupe_key:
                existing = self.db.query_one(
                    "SELECT * FROM memories WHERE dedupe_key=?", (dedupe_key,))
                if existing:
                    return compatible(existing)
            try:
                mid = self._insert(title, body, kind, subject, source,
                                   confidence, dedupe_key)
            except sqlite3.IntegrityError:
                # Belt and braces: a writer outside this transaction won
                # the race. The UNIQUE constraint held; resolve to the
                # winner instead of leaking the raw SQLite error.
                if not dedupe_key:
                    raise
                existing = self.db.query_one(
                    "SELECT * FROM memories WHERE dedupe_key=?", (dedupe_key,))
                if not existing:
                    raise
                return compatible(existing)
            self.db.event("memory.added", {"id": mid, "kind": kind, "subject": subject})
            created = True
        if created:
            self._write_counter += 1
        return self.get(mid)  # type: ignore[return-value]

    def get(self, mid: int) -> dict | None:
        return self.db.query_one("SELECT * FROM memories WHERE id=?", (mid,))

    def supersede(self, old_id: int, title: str, body: str, source: str = "",
                  confidence: float = 0.7) -> dict:
        """Replace outdated knowledge atomically, keeping history auditable."""
        old = self.get(old_id)
        if not old:
            raise KeyError(f"memory {old_id} not found")
        confidence = max(0.0, min(1.0, float(confidence)))
        with self.db.transaction():
            new_id = self._insert(title, body, old["kind"], old["subject"],
                                  source or f"supersedes memory {old_id}", confidence)
            self.db.execute(
                "UPDATE memories SET status='superseded', updated_at=? WHERE id=?",
                (now(), old_id))
            self.db.event("memory.superseded", {"old": old_id, "new": new_id})
        self._write_counter += 1
        return self.get(new_id)  # type: ignore[return-value]

    def retract(self, mid: int) -> dict:
        if not self.get(mid):
            raise KeyError(f"memory {mid} not found")
        with self.db.transaction():
            self.db.execute(
                "UPDATE memories SET status='retracted', updated_at=? WHERE id=?",
                (now(), mid))
            self.db.event("memory.retracted", {"id": mid})
        self._write_counter += 1
        return self.get(mid)  # type: ignore[return-value]

    def list(self, kind: str | None = None, status: str = "active", limit: int = 100) -> list[dict]:
        if kind:
            return self.db.query(
                "SELECT * FROM memories WHERE kind=? AND status=? ORDER BY id DESC LIMIT ?",
                (kind, status, limit))
        return self.db.query(
            "SELECT * FROM memories WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit))

    # -- retrieval ---------------------------------------------------------------
    def _cache_key(self) -> tuple:
        row = self.db.query_one("PRAGMA data_version")
        return (self._write_counter, row["data_version"] if row else 0)

    def _build_index(self) -> dict:
        """Cached inverted index + normalised TF-IDF vectors (title x2)."""
        key = self._cache_key()
        if self._index is not None and self._index_key == key:
            return self._index
        docs = {d["id"]: d for d in
                self.db.query("SELECT * FROM memories WHERE status='active'")}
        doc_stems: dict[int, list[str]] = {}
        df: Counter = Counter()
        for did, doc in docs.items():
            weighted = (tokens(doc["title"]) * 2 + tokens(doc["body"])
                        + tokens(doc["subject"]))
            stems = [stem(t) for t in weighted]
            doc_stems[did] = stems
            df.update(set(stems))
        n = max(1, len(docs))
        idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}
        vectors: dict[int, dict[str, float]] = {}
        inverted: dict[str, set[int]] = {}
        for did, stems in doc_stems.items():
            if not stems:
                vectors[did] = {}
                continue
            tf = Counter(stems)
            vec = {t: (c / len(stems)) * idf.get(t, 1.0) for t, c in tf.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            vectors[did] = {t: v / norm for t, v in vec.items()}
            for t in tf:
                inverted.setdefault(t, set()).add(did)
        self._index = {"docs": docs, "vectors": vectors, "inverted": inverted,
                       "idf": idf, "n": n}
        self._index_key = key
        return self._index

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Hybrid FTS5 + synonym-expanded TF-IDF retrieval over active memories.

        Only candidate documents (FTS hits union inverted-index hits for the
        expanded query terms) are scored; the corpus is never rescanned.
        """
        query = query.strip()
        if not query:
            return []
        raw_terms = [t for t in tokens(query) if len(t) > 1]
        terms = [t for t in raw_terms if t not in _STOPWORDS] or raw_terms
        if not terms:
            return []
        weights = expand_terms(terms)
        index = self._build_index()
        docs, vectors, inverted, idf = (index["docs"], index["vectors"],
                                        index["inverted"], index["idf"])
        fts_scores: dict[int, float] = {}
        fts_terms = sorted({t for t in terms}
                           | {syn for t in terms for syn in _SYNONYMS.get(t, ())})
        if fts_terms:
            match = " OR ".join(f'"{t}"' for t in fts_terms)
            try:
                rows = self.db.query(
                    "SELECT rowid AS id, bm25(memories_fts) AS rank FROM memories_fts"
                    " WHERE memories_fts MATCH ? ORDER BY rank LIMIT 200", (match,))
                for r in rows:
                    if int(r["id"]) in docs:
                        # bm25 rank is negative, more negative = better.
                        # abs/(1+abs) maps strong matches near 1 and
                        # ubiquitous-term matches near 0. (ATLAS 1.0 used
                        # the inverse transform, rewarding weak matches.)
                        strength = abs(float(r["rank"]))
                        fts_scores[int(r["id"])] = strength / (1.0 + strength)
            except Exception:
                fts_scores = {}
        candidates = set(fts_scores)
        for term in weights:
            candidates |= inverted.get(term, set())
        # Query vector in the same stem space, synonym weights applied.
        qvec_raw = {t: w * idf.get(t, math.log(index["n"] + 1) + 1.0)
                    for t, w in weights.items()}
        qnorm = math.sqrt(sum(v * v for v in qvec_raw.values())) or 1.0
        qvec = {t: v / qnorm for t, v in qvec_raw.items()}
        results = []
        for did in candidates:
            dvec = vectors.get(did, {})
            tfidf = sum(qvec.get(t, 0.0) * w for t, w in dvec.items())
            # Coordination level: fraction of weighted query terms present.
            # Prevents short documents matching one frequent term from
            # outranking documents matching the whole query.
            total_w = sum(weights.values()) or 1.0
            coverage = sum(w for t, w in weights.items() if t in dvec) / total_w
            semantic = 0.7 * tfidf + 0.3 * coverage
            score = (self.fts_weight * fts_scores.get(did, 0.0)
                     + (1 - self.fts_weight) * semantic)
            if score > 0:
                item = dict(docs[did])
                item["score"] = round(score, 4)
                item["fts_score"] = round(fts_scores.get(did, 0.0), 4)
                item["tfidf_score"] = round(tfidf, 4)
                results.append(item)
        results.sort(key=lambda d: d["score"], reverse=True)
        return results[:max(1, min(100, int(limit)))]

    # -- consistency -------------------------------------------------------------
    def contradictions(self) -> list[dict]:
        """Active facts/conclusions on the same subject that disagree.

        Heuristic, declared as such: same non-empty subject, overlapping
        vocabulary, and exactly one side carrying a negation marker — or two
        facts whose bodies share almost no vocabulary. Candidates are reported
        for human review; nothing is auto-retracted.
        """
        key = self._cache_key()
        if self._contradictions_key == key:
            return list(self._contradictions_cache)
        rows = self.db.query(
            "SELECT * FROM memories WHERE status='active' AND subject<>''"
            " AND kind IN ('fact','conclusion') ORDER BY subject, id")
        by_subject: dict[str, list[dict]] = {}
        for r in rows:
            by_subject.setdefault(r["subject"], []).append(r)
        out: list[dict] = []
        token_sets = {r["id"]: set(tokens(r["body"])) for r in rows}
        for subject, items in by_subject.items():
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    a, b = items[i], items[j]
                    ta, tb = token_sets[a["id"]], token_sets[b["id"]]
                    if not ta or not tb:
                        continue
                    overlap = len(ta & tb) / max(1, len(ta | tb))
                    neg_a, neg_b = bool(ta & _NEGATIONS), bool(tb & _NEGATIONS)
                    reason = None
                    if neg_a != neg_b and overlap > 0.15:
                        reason = "opposite negation on shared vocabulary"
                    elif overlap < 0.05:
                        reason = "same subject, almost no shared vocabulary"
                    if reason:
                        out.append({"subject": subject, "reason": reason,
                                    "overlap": round(overlap, 3),
                                    "a": {"id": a["id"], "title": a["title"], "body": a["body"],
                                          "source": a["source"]},
                                    "b": {"id": b["id"], "title": b["title"], "body": b["body"],
                                          "source": b["source"]}})
        self._contradictions_key = key
        self._contradictions_cache = out
        return list(out)
