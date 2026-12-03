"""Section snapshots and a replaceable local lexical retriever."""

from collections import Counter
from math import log
from pathlib import Path
import re
from typing import Protocol
from unicodedata import normalize

from .schema import Chunk, Corpus, SearchHit


HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
STOP_WORDS = set(
    "a an and are at be by can did do does for from how in is it of on or "
    "that the their these this to was were what when which who why with".split()
)


def terms(text: str) -> list[str]:
    return [
        word for word in re.findall(r"[^\W_]+", normalize("NFKC", text).casefold())
        if word not in STOP_WORDS
    ]


def query_key(query: str) -> tuple[str, ...]:
    return tuple(sorted(set(terms(query))))


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-") or "section"


def ingest(directory: Path, *, synthetic: bool = False) -> Corpus:
    chunks = []
    document_ids = set()
    if not directory.is_dir():
        raise ValueError(f"corpus directory does not exist: {directory}")

    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            document_id = slug(path.relative_to(directory).with_suffix("").as_posix())
            if document_id in document_ids:
                raise ValueError(f"source paths generate a colliding document ID: {document_id}")
            document_ids.add(document_id)
            chunks.extend(parse_document(path, document_id))

    if not chunks:
        raise ValueError("no nonempty Markdown/TXT sections found")

    return Corpus(kind="synthetic" if synthetic else "local", chunks=chunks)


def parse_document(path: Path, document_id: str) -> list[Chunk]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    metadata = {}
    if lines and lines[0].strip() == "---":
        for index, line in enumerate(lines[1:], 1):
            if line.strip() == "---":
                lines = lines[index + 1:]
                break
            key, separator, value = line.partition(":")
            if separator and key.lower() in {"title", "url", "doi"}:
                metadata[key.lower()] = value.strip().strip('"\'')
        else:
            raise ValueError(f"unclosed metadata block: {path}")

    title = metadata.get("title") or next(
        (line[2:].strip() for line in lines if line.startswith("# ")), path.stem
    )
    chunks = []
    section = "Full text"
    headings: list[tuple[int, str]] = []
    body: list[str] = []
    seen: Counter[str] = Counter()

    def flush():
        content = "\n".join(body).strip()
        body.clear()
        if content:
            section_id = slug(section.rsplit(" / ", 1)[-1])
            seen[section_id] += 1
            chunks.append(Chunk(
                document_id=document_id, title=title, section=section,
                chunk_id=f"{document_id}.{section_id}.{seen[section_id]}",
                text=content, url=metadata.get("url"), doi=metadata.get("doi"),
            ))

    fence = None
    for line in lines:
        marker = FENCE.match(line) if path.suffix.lower() == ".md" else None
        if fence:
            body.append(line)
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            body.append(line)
            continue

        heading = HEADING.match(line) if path.suffix.lower() == ".md" else None
        if heading:
            flush()
            level, label = len(heading[1]), heading[2]
            headings = [(depth, name) for depth, name in headings if depth < level]
            headings.append((level, label))
            section = " / ".join(name for depth, name in headings if depth > 1 or name != title) or title
        else:
            body.append(line)
    flush()
    return chunks


class Retriever(Protocol):
    def search(self, query: str, top_k: int) -> list[SearchHit]: ...
    def read(self, chunk_id: str) -> Chunk: ...


class BM25:
    def __init__(self, corpus: Corpus):
        self.chunks = {chunk.chunk_id: chunk for chunk in corpus.chunks}
        self.term_counts = {
            key: Counter(terms(f"{chunk.title} {chunk.section} {chunk.text}"))
            for key, chunk in self.chunks.items()
        }
        self.lengths = {key: counts.total() for key, counts in self.term_counts.items()}
        document_frequency = Counter(term for counts in self.term_counts.values() for term in counts)
        total = len(self.chunks)
        self.idf = {
            term: log(1 + (total - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()
        }
        self.average_length = max(1.0, sum(self.lengths.values()) / total)

    def search(self, query: str, top_k: int) -> list[SearchHit]:
        scores = []
        query_terms = query_key(query)
        for key, counts in self.term_counts.items():
            length_factor = 1.2 * (0.25 + 0.75 * self.lengths[key] / self.average_length)
            score = sum(
                self.idf[term] * 2.2 * counts[term] / (counts[term] + length_factor)
                for term in query_terms if term in counts
            )
            if score > 0:
                scores.append((score, key))
        scores.sort(key=lambda pair: (-pair[0], pair[1]))
        return [
            SearchHit(**self.chunks[key].source().model_dump(), score=score)
            for score, key in scores[:top_k]
        ]

    def read(self, chunk_id: str) -> Chunk:
        return self.chunks[chunk_id]
