"""Anatel public inventory and explicitly requested text; never bulk-download documents."""

import hashlib
import html
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit

import httpx

ORIGIN = "https://sei.anatel.gov.br"
BASE = ORIGIN + "/sei/modulos/pesquisa/"
SEARCH_URL = (
    BASE
    + "md_pesq_processo_pesquisar.php?"
    + urlencode(
        {
            "acao_externa": "protocolo_pesquisar",
            "acao_origem_externa": "protocolo_pesquisar",
            "id_orgao_acesso_externo": "0",
        }
    )
)
PATHS = {
    "/sei/modulos/pesquisa/" + name
    for name in (
        "md_pesq_processo_pesquisar.php",
        "md_pesq_controlador_ajax_externo.php",
        "md_pesq_processo_exibir.php",
        "md_pesq_documento_consulta_externa.php",
    )
}
client_factory = httpx.Client
logging.getLogger("httpx").setLevel(logging.WARNING)
MAX_BYTES = 4 * 1024 * 1024


class SeiError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def safe_url(value, base=BASE):
    value = html.unescape(value).strip()
    try:
        parsed = urlsplit(urljoin(base, value))
        valid = (
            parsed.scheme == "https"
            and parsed.hostname == "sei.anatel.gov.br"
            and parsed.port in (None, 443)
            and not parsed.username
            and not parsed.password
            and parsed.path in PATHS
        )
    except ValueError:
        valid = False
    if not valid:
        raise SeiError(
            "unavailable", "O SEI indicou um endereço fora da consulta pública permitida."
        )
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))


def norm(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )


@dataclass
class Node:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    def all(self, tag=None, **attrs):
        if (tag is None or self.tag == tag) and all(
            self.attrs.get(key) == value for key, value in attrs.items()
        ):
            yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.all(tag, **attrs)

    def first(self, tag=None, **attrs):
        return next(self.all(tag, **attrs), None)

    def text(self):
        if self.tag in {"script", "style", "head", "template", "noscript"}:
            return ""
        text = " ".join(
            child.text() if isinstance(child, Node) else child for child in self.children
        ).strip()
        return re.sub(r"[\x00\ud800-\udfff]", "�", text)


class Tree(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        if len(self.stack) > 200:
            raise SeiError(
                "changed_layout", "A página recebida do SEI excede os limites de leitura."
            )
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in {"img", "input", "meta", "link", "hr", "br", "source", "wbr", "area"}:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def link_from(node, base):
    for anchor in node.all("a"):
        target = anchor.attrs.get("href", "")
        if target.startswith("javascript:") or not target:
            match = re.search(r"window\.open\(\s*(['\"])(.*?)\1", anchor.attrs.get("onclick", ""))
            target = match[2] if match else ""
        if target:
            try:
                return safe_url(target, base)
            except SeiError:
                continue
    return ""


PROCESS_NUMBER = re.compile(r"\d{5}\.\d{6}/\d{4}-\d{2}")


def result_links(markup):
    """Signed listing links per process number in a results page the user copied and pasted."""
    links = {}
    for anchor in Tree(markup).root.all("a"):
        number = anchor.text().strip()
        if not PROCESS_NUMBER.fullmatch(number):
            continue
        try:
            url = safe_url(anchor.attrs.get("href", ""))
        except SeiError:
            continue
        if urlsplit(url).path.endswith("md_pesq_processo_exibir.php"):
            links.setdefault(number, url)
    return links


def check_interaction(root):
    challenge = any(
        "cf-turnstile" in node.attrs.get("class", "").split()
        or "g-recaptcha" in node.attrs.get("class", "").split()
        for node in root.all()
    )
    if (
        challenge
        or root.first("input", id="txtInfraCaptcha")
        or root.first("input", type="password")
    ):
        raise SeiError("interaction_required", "A consulta do SEI exige verificação no navegador.")
    text = norm(root.text())
    if any(s in text for s in ("desafio nao foi resolvido", "sessao expirada", "sessao invalida")):
        raise SeiError("interaction_required", "A sessão do SEI expirou ou exige verificação.")


DATE_TIME = re.compile(r"(\d{2})/(\d{2})/(\d{4})(?:\s+(\d{2}):(\d{2}))?")


def parse_activities(root):
    """Andamentos da tabela tblHistorico, na ordem da página; None quando a origem não os exibe."""
    table = root.first("table", id="tblHistorico")
    if table is None:
        return None
    activities = []
    for row in table.all("tr"):
        cells = [c for c in row.children if isinstance(c, Node) and c.tag == "td"]
        if len(cells) < 3:
            continue
        match = DATE_TIME.search(cells[0].text())
        if not match:
            continue
        day, month, year, hour, minute = match.groups()
        anchor = cells[1].first("a")
        unit = (anchor.text() if anchor else cells[1].text()).strip()
        if not unit:
            continue
        activities.append(
            {
                "at": f"{year}-{month}-{day}T{hour or '00'}:{minute or '00'}",
                "unit": unit[:120],
                "unit_name": ((anchor.attrs.get("title") or "") if anchor else "").strip()[:300],
                "description": " ".join(cells[2].text().split())[:2000],
                "open": "andamentoAberto" in row.attrs.get("class", "").split(),
            }
        )
    return activities


def cell_lines(node):
    """Linhas de uma célula em que os valores são separados por <br>."""
    parts = []

    def walk(current):
        for child in current.children:
            if not isinstance(child, Node):
                parts.append(re.sub(r"\s+", " ", child))
            elif child.tag == "br":
                parts.append("\n")
            elif child.tag not in {"script", "style", "img"}:
                walk(child)

    walk(node)
    text = re.sub(r"[\x00\ud800-\udfff]", "�", "".join(parts))
    return [line for line in (" ".join(raw.split()) for raw in text.split("\n")) if line]


def parse_header(table):
    """Autuação (tblCabecalho): tipo do processo, data de registro e interessados cadastrados."""
    result = {"type": "", "registered": "", "interested": []}
    for row in table.all("tr"):
        cells = [c for c in row.children if isinstance(c, Node) and c.tag in {"td", "th"}]
        if len(cells) < 2:
            continue
        label = norm(cells[0].text()).strip(" :")
        values = cell_lines(cells[1])
        if label.startswith("interessad"):
            result["interested"] = [value[:250] for value in values][:500]
        elif label.startswith("tipo"):
            result["type"] = " ".join(values)[:250]
        elif label.startswith("data"):
            result["registered"] = " ".join(values)[:40]
    return result


def parse_inventory(markup, number, source_url):
    root = Tree(markup).root
    table = root.first("table", id="tblDocumentos")
    if table is None:
        check_interaction(root)
        if "processo nao encontrado" in norm(root.text()):
            raise SeiError("not_found", "Processo não localizado na consulta pública.")
        raise SeiError("changed_layout", "A listagem de documentos do SEI não foi reconhecida.")
    header = root.first("table", id="tblCabecalho")
    if header is None or number not in header.text():
        raise SeiError("changed_layout", "O SEI retornou uma listagem de outro processo.")
    headings = [norm(n.text()) for n in table.all("th")]
    protocol_index = next((i for i, label in enumerate(headings) if "documento" in label), None)
    if protocol_index is None:
        raise SeiError("changed_layout", "As colunas da listagem do SEI não foram reconhecidas.")
    items, skipped = {}, 0
    for row in table.all("tr"):
        cells = [c for c in row.children if isinstance(c, Node) and c.tag == "td"]
        if not cells:
            continue
        if len(cells) < protocol_index + 5:
            skipped += 1
            continue
        protocol, title, date, included, unit = cells[protocol_index : protocol_index + 5]
        match = re.search(r"\b(?:\d{5}\.\d{6}/\d{4}-\d{2}|\d{6,12})\b", protocol.text())
        if not match:
            skipped += 1
            continue
        identifier = match[0]
        url = link_from(protocol, source_url)
        restriction = re.sub(
            r"[\x00\ud800-\udfff]",
            "�",
            " ".join(n.attrs.get("title", "") for n in protocol.all("img")),
        ).strip()
        kind = "process" if "/" in identifier else "document"
        item = {
            "number": identifier,
            "kind": kind,
            "title": title.text()[:500],
            "document_date": date.text()[:40],
            "included_date": included.text()[:40],
            "unit": unit.text()[:120],
            "url": url,
            "access": "linked" if url else "restricted" if restriction else "unknown",
            "restriction": restriction[:1000],
        }
        key = (kind, identifier)
        if key in items and items[key] != item:
            raise SeiError("changed_layout", "O SEI retornou metadados conflitantes na listagem.")
        items[key] = item
    caption = table.first("caption")
    count = re.search(r"\(([\d.]+)\s+registros?\)", caption.text() if caption else "")
    expected = int(count[1].replace(".", "")) if count else None
    complete = not skipped and expected is not None and expected == len(items)
    if not items and expected != 0:
        raise SeiError(
            "changed_layout", "A listagem foi recebida, mas seus itens não puderam ser lidos."
        )
    return {
        "items": list(items.values()),
        "source_url": safe_url(source_url),
        "complete": complete,
        "expected": expected,
        "skipped": skipped,
        "activities": parse_activities(root),
        "header": parse_header(header),
    }


ALLOWED_TAGS = {
    "p",
    "div",
    "span",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "td",
    "th",
    "caption",
    "ul",
    "ol",
    "li",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "sup",
    "sub",
    "blockquote",
    "pre",
    "code",
    "br",
    "hr",
}
DROP_TAGS = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "form",
    "input",
    "button",
    "select",
    "textarea",
    "svg",
    "math",
    "head",
    "template",
    "noscript",
}


def render_safe(node):
    if isinstance(node, str):
        return html.escape(re.sub(r"[\x00\ud800-\udfff]", "�", node))
    if node.tag in DROP_TAGS:
        return ""
    inner = "".join(render_safe(child) for child in node.children)
    if node.tag not in ALLOWED_TAGS:
        return inner
    attrs = ""
    if node.tag in {"td", "th"}:
        for name in ("rowspan", "colspan"):
            value = node.attrs.get(name, "")
            if value.isdigit() and 1 <= int(value) <= 50:
                attrs += f' {name}="{int(value)}"'
    if node.tag in {"br", "hr"}:
        return f"<{node.tag}>"
    return f"<{node.tag}{attrs}>{inner}</{node.tag}>"


def parse_text(markup, number):
    root = Tree(markup).root
    check_interaction(root)
    title = root.first("title")
    identity = title.text() if title else ""
    # A native SEI document supplies its identity in the title or footer.
    visible = (root.first("body") or root).text()
    if not re.search(rf"(?<!\d){re.escape(number)}(?!\d)", identity + " " + visible):
        raise SeiError("unavailable", "O conteúdo recebido não identifica o documento solicitado.")
    if any(
        s in norm(visible) for s in ("documento nao encontrado", "acesso restrito provisoriamente")
    ):
        raise SeiError(
            "unavailable", "O teor deste documento não está disponível na consulta pública."
        )
    sanitized = render_safe(root.first("body") or root)
    text = Tree(sanitized).root.text()
    if sum(c.isalnum() for c in text) < 20:
        raise SeiError("binary", "Este item não contém texto HTML útil. Use Abrir no SEI.")
    return {"html": sanitized, "text": text}


class AnatelClient:
    def __enter__(self):
        self.client = client_factory(timeout=httpx.Timeout(20, connect=10), follow_redirects=False)
        return self

    def __exit__(self, *args):
        self.client.close()

    def request(self, method, url, data=None, *, text_only=False):
        url = safe_url(url)
        try:
            for _ in range(4):
                with self.client.stream(method, url, data=data) as response:
                    if response.is_redirect:
                        url = safe_url(response.headers.get("location", ""), url)
                        if response.status_code in (301, 302, 303):
                            method, data = "GET", None
                        continue
                    if response.status_code in (401, 403):
                        raise SeiError(
                            "interaction_required", "O SEI recusou o acesso a esta consulta."
                        )
                    if response.status_code >= 400:
                        raise SeiError(
                            "unavailable", "O serviço de consulta do SEI está indisponível."
                        )
                    content_type = response.headers.get("content-type", "").lower()
                    if text_only and not any(
                        t in content_type for t in ("text/html", "text/plain")
                    ):
                        raise SeiError(
                            "binary", "Este documento é um arquivo externo. Use Abrir no SEI."
                        )
                    chunks, length = [], 0
                    for chunk in response.iter_bytes():
                        length += len(chunk)
                        if length > MAX_BYTES:
                            raise SeiError(
                                "unavailable", "A resposta do SEI excedeu o limite de leitura."
                            )
                        chunks.append(chunk)
                    payload = b"".join(chunks)
                    encoding = response.encoding or "utf-8"
                    if "charset=" not in content_type:
                        meta = re.search(rb'charset\s*=\s*["\']?([\w-]+)', payload[:5000], re.I)
                        encoding = meta[1].decode("ascii") if meta else encoding
                    try:
                        text = payload.decode(encoding, errors="replace")
                    except LookupError:
                        text = payload.decode("utf-8", errors="replace")
                    return text, url, hashlib.sha256(payload).hexdigest()
            raise SeiError("unavailable", "A consulta do SEI redirecionou muitas vezes.")
        except (httpx.HTTPError, ImportError) as exc:
            raise SeiError(
                "unavailable", "Não foi possível conectar ao SEI. Tente novamente."
            ) from exc

    def inventory(self, number, source_url=""):
        if not PROCESS_NUMBER.fullmatch(number):
            raise SeiError("unavailable", "Número de processo inválido.")
        if source_url:
            source_url = safe_url(source_url)
            if not urlsplit(source_url).path.endswith("md_pesq_processo_exibir.php"):
                raise SeiError(
                    "unavailable", "Informe o link da página de listagem do processo no SEI."
                )
            listing, listing_url, _ = self.request("GET", source_url)
            return parse_inventory(listing, number, listing_url)
        markup, url, _ = self.request("GET", SEARCH_URL)
        root = Tree(markup).root
        check_interaction(root)
        form = root.first("form", id="seiSearch")
        if form is None:
            raise SeiError("changed_layout", "O formulário de consulta do SEI não foi reconhecido.")
        data = {}
        for node in form.all("input"):
            name = node.attrs.get("name", "")
            kind = node.attrs.get("type", "text").lower()
            if (
                name
                and kind not in {"submit", "button"}
                and (kind != "checkbox" or "checked" in node.attrs)
            ):
                data[name] = node.attrs.get("value", "")
        data.update(
            {
                "txtProtocoloPesquisa": number,
                "chkSinProcessos": "P",
                "q": "",
                "hdnFlagPesquisa": "1",
                "selTipoProcedimentoPesquisa": "",
                "selSeriePesquisa": "",
                "partialfields": "prot_pesq:*" + re.sub(r"\D", "", number) + "* AND sta_prot:P",
            }
        )
        form_url = safe_url(form.attrs.get("action", ""), url)
        markup, url, _ = self.request("POST", form_url, data)
        root = Tree(markup).root
        check_interaction(root)
        # Older installations render results directly; current Anatel uses this AJAX endpoint.
        search = re.search(r"\$\.post\(\s*['\"]([^'\"]+)", markup)
        total = 1
        for start in range(0, 500, 50):
            result_markup = markup
            if search:
                ajax_url = safe_url(search[1].split("&inicio=")[0], url)
                separator = "&" if "?" in ajax_url else "?"
                result, _, _ = self.request(
                    "POST",
                    ajax_url + separator + urlencode({"inicio": start, "rowsSolr": 50}),
                    data,
                )
                try:
                    import json

                    response = json.loads(result)
                    result_markup, total = response["html"], int(response["itens"])
                except (ValueError, KeyError, TypeError) as exc:
                    check_interaction(Tree(result).root)
                    raise SeiError(
                        "changed_layout", "A resposta da pesquisa do SEI não foi reconhecida."
                    ) from exc
            results = Tree(result_markup).root
            check_interaction(results)
            for row in results.all("tr"):
                if number not in row.text():
                    continue
                for anchor in row.all("a"):
                    if anchor.text().strip() != number:
                        continue
                    link = link_from(anchor, url)
                    if link and urlsplit(link).path.endswith("md_pesq_processo_exibir.php"):
                        listing, listing_url, _ = self.request("GET", link)
                        return parse_inventory(listing, number, listing_url)
            if start + 50 >= total or not search:
                break
        if total > 500:
            raise SeiError(
                "unavailable", "A pesquisa retornou muitos resultados. Refine a consulta no SEI."
            )
        raise SeiError("not_found", "Processo não localizado na consulta pública.")

    def read_text(self, url, number):
        if not urlsplit(safe_url(url)).path.endswith("md_pesq_documento_consulta_externa.php"):
            raise SeiError(
                "unavailable", "O link deste item não corresponde a um documento textual do SEI."
            )
        markup, final_url, digest = self.request("GET", url, text_only=True)
        return {**parse_text(markup, number), "source_url": final_url, "sha256": digest}
