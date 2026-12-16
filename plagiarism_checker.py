"""Détection des ressemblances avec les articles déjà publiés localement."""
from collections import Counter
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import tempfile


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_CORPUS_PATH = PROJECT_ROOT / "data" / "published_articles.json"
BLOCK_TAGS = {"address", "blockquote", "br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "p"}
WORD_PATTERN = re.compile(r"\w+", re.UNICODE)


class _ArticleTextParser(HTMLParser):
    """Extrait les blocs textuels d'un article HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.parts: list[str] = []

    def _flush(self) -> None:
        text = " ".join(" ".join(self.parts).split())
        if text:
            self.blocks.append(text)
        self.parts.clear()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in BLOCK_TAGS:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data)


def _extract_segments(article_text: str) -> list[str]:
    parser = _ArticleTextParser()
    parser.feed(article_text)
    parser.close()
    parser._flush()
    return parser.blocks


def _ngram_vector(text: str) -> Counter[tuple[str, ...]]:
    words = [word.casefold() for word in WORD_PATTERN.findall(text)]
    return Counter(
        tuple(words[index:index + size])
        for size in (2, 3)
        for index in range(len(words) - size + 1)
    )


def _cosine_similarity(left: Counter, right: Counter) -> float:
    if not left or not right:
        return 0.0
    dot_product = sum(count * right.get(ngram, 0) for ngram, count in left.items())
    left_norm = math.sqrt(sum(count * count for count in left.values()))
    right_norm = math.sqrt(sum(count * count for count in right.values()))
    return min(dot_product / (left_norm * right_norm), 1.0)


def _corpus_path() -> Path:
    configured_path = os.getenv("PLAGIARISM_CORPUS_PATH", "").strip()
    if not configured_path:
        return DEFAULT_CORPUS_PATH
    path = Path(configured_path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _load_corpus(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8") as corpus_file:
            corpus = json.load(corpus_file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Impossible de lire le corpus de plagiat {path}: {error}") from error
    if not isinstance(corpus, list):
        raise RuntimeError(f"Le corpus de plagiat {path} doit contenir une liste JSON.")

    for index, entry in enumerate(corpus):
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("content"), str)
            or not entry["content"].strip()
        ):
            raise RuntimeError(
                f"Entrée {index + 1} invalide dans le corpus de plagiat {path}."
            )
        entry.setdefault("title", "Article sans titre")
        entry.setdefault("source", f"corpus local: {entry['title']}")
    return corpus


def verify_article_uniqueness(article_text: str, threshold: float = 0.25) -> dict:
    """Compare les paragraphes de l'article au corpus local avec des n-grammes."""
    if not isinstance(article_text, str) or not article_text.strip():
        raise ValueError("Le texte de l'article doit être une chaîne non vide.")
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or not math.isfinite(threshold)
        or not 0 <= threshold <= 1
    ):
        raise ValueError("Le seuil de similarité doit être un nombre compris entre 0 et 1.")

    segments = _extract_segments(article_text)
    corpus = _load_corpus(_corpus_path())
    flagged_segments = []
    maximum_similarity = 0.0

    for segment in segments:
        segment_vector = _ngram_vector(segment)
        best_matches = []
        for article in corpus:
            article_matches = [
                _cosine_similarity(segment_vector, _ngram_vector(source_segment))
                for source_segment in _extract_segments(article["content"])
            ]
            similarity = max(article_matches, default=0.0)
            maximum_similarity = max(maximum_similarity, similarity)
            if similarity >= threshold:
                best_matches.append((similarity, article["source"]))

        for similarity, source in best_matches:
            flagged_segments.append(
                {
                    "segment": segment,
                    "source": source,
                    "similarity_score": similarity,
                }
            )

    return {
        "is_unique": not flagged_segments,
        "similarity_score": float(maximum_similarity),
        "flagged_segments": flagged_segments,
    }


def record_published_article(article_text: str, title: str, source: str) -> None:
    """Ajoute idempotemment un article confirmé publié au corpus local."""
    if not article_text.strip():
        raise ValueError("Le texte de l'article publié ne peut pas être vide.")
    if not title.strip() or not source.strip():
        raise ValueError("Le titre et la source de l'article publié sont obligatoires.")

    path = _corpus_path()
    corpus = _load_corpus(path)
    if any(entry["source"] == source for entry in corpus):
        return

    corpus.append({"title": title, "source": source, "content": article_text})
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            json.dump(corpus, temporary_file, ensure_ascii=False, indent=2)
            temporary_file.write("\n")
            temporary_path = Path(temporary_file.name)
        os.replace(temporary_path, path)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()
