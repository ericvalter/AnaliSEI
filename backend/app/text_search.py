"""Pesquisa nos textos disponíveis da análise.

Alcança somente o texto que o aplicativo já tem: páginas lidas dos PDFs importados e textos
SEI lidos (cache temporário ou versões salvas). Nada é consultado na origem aqui.

Sintaxe: palavras exigem todas (E); "entre aspas" é frase exata; ``ou``/``OR`` separa
alternativas; ``-palavra`` exclui. Acentos e maiúsculas são ignorados. Com variações, cada
palavra encontra também plural, gênero e derivações próximas (radical simples do português).
"""

import re
import time
import unicodedata
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select

from .models import Document, Page, Process, SeiContent, SeiItem, Source
from .sei_service import unpack

MAX_RESULTS = 500
SNIPPETS = 3
WINDOW = 110
STOPWORDS = {
    "a", "ao", "aos", "as", "com", "da", "das", "de", "do", "dos", "e", "em", "na", "nas",
    "no", "nos", "o", "os", "para", "pela", "pelas", "pelo", "pelos", "por", "que", "se",
    "um", "uma",
}  # fmt: skip
# Terminações retiradas uma vez, da mais longa para a mais curta; depois a vogal final.
SUFFIXES = (
    "acoes", "icoes", "mente", "ados", "adas", "idos", "idas", "coes", "cao", "oes", "aes",
    "ais", "eis", "ado", "ada", "ido", "ida", "ao", "ar", "er", "ir", "es", "s",
)  # fmt: skip
TOKEN = re.compile(r'"([^"]*)"?|(\S+)')


def fold(text):
    """Texto sem acentos e em minúsculas, com o índice do caractere original de cada posição."""
    chars, origin = [], []
    for index, char in enumerate(text):
        for piece in unicodedata.normalize("NFKD", char.casefold()):
            if not unicodedata.combining(piece):
                chars.append(piece)
                origin.append(index)
    origin.append(len(text))
    return "".join(chars), origin


def stem(word):
    if len(word) < 5 or any(c.isdigit() for c in word):
        return None
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            word = word[: -len(suffix)]
            break
    if word[-1] in "aeo" and len(word) > 4:
        word = word[:-1]
    return word


def word_pattern(word, variations):
    root = stem(word) if variations else None
    if root:
        return rf"(?<!\w){re.escape(root)}\w*", root
    return rf"(?<!\w){re.escape(word)}(?!\w)", word


@dataclass
class Term:
    regex: re.Pattern
    hint: str  # trecho que toda ocorrência contém, para pré-filtrar no banco
    label: str


@dataclass
class Query:
    groups: list[list[Term]] = field(default_factory=list)
    excluded: list[Term] = field(default_factory=list)

    @property
    def terms(self):
        return [term for group in self.groups for term in group]


def make_term(words, variations, label):
    if len(words) == 1:
        pattern, hint = word_pattern(words[0], variations)
    else:
        # Frase: palavras exatas, na ordem, separadas por espaço ou pontuação.
        pattern = r"(?<!\w)" + r"\W+".join(re.escape(w) for w in words) + r"(?!\w)"
        hint = max(words, key=len)
    return Term(re.compile(pattern), hint, label)


def parse(text, variations=True):
    query, group = Query(), []
    for match in TOKEN.finditer(text[:300]):
        phrase, raw = match.group(1), match.group(2)
        if raw is not None and raw.casefold() in {"ou", "or"}:
            if group:
                query.groups.append(group)
            group = []
            continue
        negative = raw is not None and raw.startswith("-") and len(raw) > 1
        source = phrase if phrase is not None else raw[1:] if negative else raw
        words = re.findall(r"\w+", fold(source)[0])
        if not words:
            continue
        if phrase is None and len(words) == 1 and words[0] in STOPWORDS:
            continue
        term = make_term(words, variations and phrase is None, source.strip())
        (query.excluded if negative else group).append(term)
    if group:
        query.groups.append(group)
    query.groups = [g[:12] for g in query.groups[:6]]
    return query


def find(query, folded):
    """Posições das ocorrências quando o texto satisfaz a pesquisa; senão None."""
    if any(term.regex.search(folded) for term in query.excluded):
        return None
    spans, matched = [], False
    for group in query.groups:
        found = [list(term.regex.finditer(folded)) for term in group]
        if all(found):
            matched = True
            spans += [(m.start(), m.end()) for hits in found for m in hits]
    return sorted(set(spans)) if matched else None


def snippets(text, origin, spans, limit=SNIPPETS, page=None):
    """Trechos em torno das ocorrências, com as marcações em posições do texto original."""
    result, used_until = [], -1
    for start, end in spans:
        if len(result) >= limit:
            break
        a, b = origin[start], origin[end]
        if a < used_until:
            continue
        left = max(0, a - WINDOW)
        right = min(len(text), b + WINDOW)
        # Corta em espaço para não partir palavras.
        if left > 0:
            space = text.find(" ", left, a)
            left = space + 1 if space != -1 else left
        if right < len(text):
            space = text.rfind(" ", b, right)
            right = space if space != -1 else right
        marks = [
            [origin[s] - left, origin[e] - left]
            for s, e in spans
            if origin[s] >= left and origin[e] <= right
        ]
        excerpt = text[left:right]
        result.append(
            {
                "page": page,
                "text": ("…" if left > 0 else "") + excerpt + ("…" if right < len(text) else ""),
                "marks": [
                    [s + (1 if left > 0 else 0), e + (1 if left > 0 else 0)] for s, e in marks
                ],
            }
        )
        used_until = right
    return result


def found_words(text, origin, spans, words):
    for s, e in spans:
        if len(words) >= 20:
            break
        words.add(text[origin[s] : origin[e]])


def search_pdfs(db, analysis_id, process_id, query):
    hints = [term.hint for term in query.terms]
    filters = [Source.analysis_id == analysis_id]
    if process_id:
        filters.append(Source.process_id == process_id)
    sources = {s.id: s for s in db.scalars(select(Source).where(*filters))}
    if not sources:
        return [], 0
    searched = db.scalar(select(func.count(Page.id)).where(Page.source_id.in_(sources)))
    candidates = set(
        db.scalars(
            select(Page.source_id)
            .where(
                Page.source_id.in_(sources),
                or_(*(Page.search_text.contains(hint, autoescape=True) for hint in hints)),
            )
            .distinct()
        )
    )
    # Todas as páginas dos arquivos candidatos: exclusões e termos em outras páginas contam.
    pages = db.execute(
        select(Page.source_id, Page.number, Page.text)
        .where(Page.source_id.in_(candidates))
        .order_by(Page.source_id, Page.number)
    ).all()
    by_source = {}
    for source_id, number, text in pages:
        by_source.setdefault(source_id, []).append((number, text))
    results = []
    for source_id, rows in by_source.items():
        source = sources[source_id]
        documents = list(
            db.scalars(
                select(Document)
                .where(Document.source_id == source_id)
                .order_by(Document.start_page)
            )
        )
        for doc in documents:
            inside = [(n, t) for n, t in rows if doc.start_page <= n <= doc.end_page]
            if not inside:
                continue
            # Um documento atende à pesquisa pelo conjunto de suas páginas lidas.
            joined = "\n".join(t for _, t in inside)
            if find(query, fold(joined)[0]) is None:
                continue
            count, hits, words, pages = 0, [], set(), []
            for number, text in inside:
                folded, origin = fold(text)
                spans = [
                    (m.start(), m.end())
                    for term in query.terms
                    for m in term.regex.finditer(folded)
                ]
                if not spans:
                    continue
                spans = sorted(set(spans))
                pages.append(number)
                count += len(spans)
                found_words(text, origin, spans, words)
                if len(hits) < SNIPPETS:
                    hits += snippets(text, origin, spans, SNIPPETS - len(hits), number)
            if not count:
                continue
            results.append(
                {
                    "kind": "pdf",
                    "key": doc.id,
                    "process_id": source.process_id,
                    "title": doc.title,
                    "sei_number": doc.sei_number,
                    "source_id": source.id,
                    "filename": source.filename,
                    "page": hits[0]["page"] if hits else doc.start_page,
                    "pages": pages,
                    "occurrences": count,
                    "snippets": hits,
                    "words": sorted(words),
                }
            )
    return results, searched or 0


def search_sei(db, analysis_id, process_id, query):
    filters = [SeiItem.analysis_id == analysis_id, SeiItem.present == 1]
    if process_id:
        filters.append(SeiItem.process_id == process_id)
    now = time.time()
    rows = db.execute(
        select(SeiItem, SeiContent)
        .join(SeiContent, SeiContent.item_id == SeiItem.id)
        .where(*filters, or_(SeiContent.saved == 1, SeiContent.expires_at > now))
        .order_by(SeiContent.fetched_at.desc())
    ).all()
    latest = {}
    for item, content in rows:
        latest.setdefault(item.id, (item, content))
    documents = db.scalar(
        select(func.count(SeiItem.id)).where(
            *filters, SeiItem.kind == "document", SeiItem.access == "linked"
        )
    )
    results = []
    for item, content in latest.values():
        text = unpack(content.payload).get("text", "")
        folded, origin = fold(text)
        spans = find(query, folded)
        if not spans:
            continue
        words = set()
        found_words(text, origin, spans, words)
        results.append(
            {
                "kind": "sei",
                "key": item.id,
                "process_id": item.process_id,
                "title": item.title,
                "sei_number": item.number,
                "item_id": item.id,
                "content_id": content.id,
                "url": item.url,
                "saved": bool(content.saved),
                "fetched_at": content.fetched_at,
                "document_date": item.document_date,
                "occurrences": len(spans),
                "snippets": snippets(text, origin, spans),
                "words": sorted(words),
            }
        )
    return results, len(latest), max(0, (documents or 0) - len(latest))


def search(db, analysis_id, text, process_id="", origin="all", variations=True, offset=0, limit=30):
    query = parse(text, variations)
    coverage = {"pdf_pages": 0, "sei_texts": 0, "sei_without_text": 0}
    if not query.groups:
        return {"items": [], "total": 0, "coverage": coverage, "terms": []}
    results = []
    if origin in ("all", "pdf"):
        found, coverage["pdf_pages"] = search_pdfs(db, analysis_id, process_id, query)
        results += found
    if origin in ("all", "sei"):
        found, coverage["sei_texts"], coverage["sei_without_text"] = search_sei(
            db, analysis_id, process_id, query
        )
        results += found
    results.sort(key=lambda r: (-r["occurrences"], r["title"].casefold()))
    results = results[:MAX_RESULTS]
    numbers = {
        p.id: p.number
        for p in db.scalars(
            select(Process).where(
                Process.id.in_({r["process_id"] for r in results if r["process_id"]})
            )
        )
    }
    for row in results:
        row["process_number"] = numbers.get(row["process_id"], "")
    return {
        "items": results[offset : offset + limit],
        "total": len(results),
        "coverage": coverage,
        "terms": [t.label for t in query.terms],
    }
