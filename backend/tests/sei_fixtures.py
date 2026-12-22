"""Synthetic public-SEI-shaped responses; no real links, sessions or process contents."""

import html

import httpx

from app.sei_connector import BASE

NUMBER = "53500.000001/2026-10"
SECOND = "53500.000002/2026-55"
PROCESS_URL = BASE + "md_pesq_processo_exibir.php?md_pesq_parametros=synthetic_process"
DOC_URL = BASE + "md_pesq_documento_consulta_externa.php?md_pesq_parametros=synthetic_document"
SEARCH_FORM = """<html><body><form id="seiSearch" action="md_pesq_processo_pesquisar.php?acao_externa=protocolo_pesquisar">
<input name="hdnFlagPesquisa" value="1" type="hidden"><input name="txtProtocoloPesquisa">
<input type="checkbox" name="chkSinProcessos" checked value="P"></form>
<script>var unused='sessao invalida';$.post('md_pesq_controlador_ajax_externo.php?acao_ajax_externo=protocolo_pesquisar&isPaginacao=true&inicio=' + begin);</script>
</body></html>"""


def listing(entries=None, number=NUMBER, expected=None, history=None, interested=()):
    entries = (
        entries
        if entries is not None
        else [
            ("12345678", "Informe 5", DOC_URL, ""),
            ("12345679", "Anexo", "", "Acesso Restrito. Informação Pessoal"),
            ("53500.000002/2026-65", "Processo relacionado", "", ""),
        ]
    )
    count = len(entries) if expected is None else expected
    rows = []
    for identifier, title, url, restriction in entries:
        protocol = html.escape(identifier)
        if url:
            protocol = f'<a href="javascript:void(0);" onclick="window.open(\'{html.escape(url, quote=True)}\');">{protocol}</a>'
        if restriction:
            protocol += f'<img title="{html.escape(restriction, quote=True)}">'
        rows.append(
            f'<tr><td class="no-print"></td><td>{protocol}</td><td>{html.escape(title)}</td><td>17/12/2026</td><td>17/12/2026</td><td>CGTIC</td><td></td></tr>'
        )
    return f"""<html><body><table id="tblCabecalho"><tr><td>Processo:</td><td>{number}</td></tr>
<tr><td>Tipo:</td><td>Processo sintético</td></tr><tr><td>Data de Registro:</td><td>17/12/2026</td></tr>
<tr><td>Interessados:</td><td> {"".join(html.escape(name) + "<br />" for name in interested)}</td></tr></table>
<table id="tblDocumentos"><caption>Lista de Protocolos ({count} registros):</caption>
<tr><th></th><th>Processo / Documento</th><th>Tipo</th><th>Data</th><th>Data de Inclusão</th><th>Unidade</th></tr>{"".join(rows)}</table>
{history_table(history)}
<div class="cf-turnstile">Verificação exclusiva da geração de PDF</div></body></html>"""


def history_table(history):
    """Tabela tblHistorico como no mod-sei-pesquisa: (data/hora, sigla, nome, descrição, aberto)."""
    if history is None:
        return ""
    rows = "".join(
        f'<tr class="{"andamentoAberto" if opened else "andamentoConcluido"}" data-atividade="{i}">'
        f'<td align="center">{html.escape(at)}</td>'
        f'<td align="center"><a alt="{html.escape(name, quote=True)}" title="{html.escape(name, quote=True)}" class="ancoraSigla">{html.escape(unit)}</a></td>'
        f'<td>{html.escape(text)}<span style="line-height:.5em"><br /></span></td></tr>'
        for i, (at, unit, name, text, opened) in enumerate(history)
    )
    return f"""<table id="tblHistorico" class="infraTable" summary="Histórico de Andamentos">
<caption class="infraCaption">Lista de Andamentos ({len(history)} registros):</caption>
<tr><th class="infraTh">Data/Hora</th><th class="infraTh">Unidade</th><th class="infraTh">Descrição</th></tr>{rows}</table><br />"""


def document(number="12345678", content="Pesquisa de preços de conectividade escolar."):
    return f"""<html><head><title>SEI/ANATEL - {number} - Informe</title></head><body>
<h1>Informe de teste</h1><p>SEI nº {number}</p><p>{content}</p>
<table><tr><th>Item</th><th>Valor</th></tr><tr><td colspan="2">Resultado técnico preservado</td></tr></table>
<script>window.stolen=true</script><iframe src="https://invalid.example"></iframe>
<img src="https://invalid.example/pixel" onerror="bad()"><form><input name="senha"></form>
<p onclick="bad()" style="background:url(https://invalid.example)">Assinatura de teste</p></body></html>"""


class FakeAnatel:
    def __init__(self):
        self.calls = []
        self.listing = listing()
        self.listings = {}  # md_pesq_parametros -> listing, for several processes
        self.document = document()
        self.challenge = False
        self.fail = False
        self.binary = False

    def handler(self, request):
        self.calls.append(request)
        path = request.url.path
        if self.fail:
            return httpx.Response(503, text="Indisponível")
        if path.endswith("md_pesq_processo_pesquisar.php"):
            markup = SEARCH_FORM
            if self.challenge:
                markup = markup.replace("</form>", '<div class="cf-turnstile"></div></form>')
            return httpx.Response(
                200, text=markup, headers={"content-type": "text/html; charset=utf-8"}
            )
        if path.endswith("md_pesq_controlador_ajax_externo.php"):
            return httpx.Response(
                200,
                json={
                    "itens": 1,
                    "html": f'<tr><td><a href="{PROCESS_URL}">{NUMBER}</a></td></tr>',
                },
            )
        if path.endswith("md_pesq_processo_exibir.php"):
            key = request.url.params.get("md_pesq_parametros", "")
            return httpx.Response(
                200,
                text=self.listings.get(key, self.listing),
                headers={"content-type": "text/html; charset=utf-8"},
            )
        if path.endswith("md_pesq_documento_consulta_externa.php"):
            return httpx.Response(
                200,
                content=b"%PDF-external" if self.binary else self.document.encode(),
                headers={
                    "content-type": "application/pdf" if self.binary else "text/html; charset=utf-8"
                },
            )
        raise AssertionError("Unexpected external request")

    def factory(self, **kwargs):
        return httpx.Client(transport=httpx.MockTransport(self.handler), trust_env=False, **kwargs)


def results_page(entries):
    """Rich-text copy of a public search results page: (number, md_pesq_parametros) pairs."""
    rows = "".join(
        f'<tr><td><a href="{BASE}md_pesq_processo_exibir.php?md_pesq_parametros={key}">'
        f'<img alt="Acessar"></a>Processo nº <a href="{BASE}md_pesq_processo_exibir.php?'
        f'md_pesq_parametros={key}">{number}</a></td></tr>'
        for number, key in entries
    )
    return f"<html><body><table>{rows}</table></body></html>"
