import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  BookOpen,
  CircleAlert,
  Download,
  HardDriveDownload,
  ExternalLink,
  LoaderCircle,
  RefreshCw,
  Save,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { api, json, type Process, type SeiCollection, type SeiItem, type SeiText } from './api';

const SEARCH_URL =
  'https://sei.anatel.gov.br/sei/modulos/pesquisa/md_pesq_processo_pesquisar.php?acao_externa=protocolo_pesquisar&acao_origem_externa=protocolo_pesquisar&id_orgao_acesso_externo=0';
const LISTING_PATH = '/sei/modulos/pesquisa/md_pesq_processo_exibir.php';
// Pre-check only, to start the query as soon as a listing link is pasted. The backend still
// validates host, route and process number before any request.
export const listingUrl = (value: string) => {
  try {
    const url = new URL(value.trim());
    return url.protocol === 'https:' &&
      url.hostname === 'sei.anatel.gov.br' &&
      (url.port === '' || url.port === '443') &&
      !url.username &&
      !url.password &&
      url.pathname === LISTING_PATH
      ? url.href
      : '';
  } catch {
    return '';
  }
};
// Formatted NUPs or 17 plain digits, in any order and separated by anything.
export const processNumbers = (value: string) => {
  const found = value.match(/\d{5}\.\d{6}\/\d{4}-\d{2}|(?<!\d)\d{17}(?!\d)/g) || [];
  const numbers = found.map((n) => {
    const d = n.replace(/\D/g, '');
    return `${d.slice(0, 5)}.${d.slice(5, 11)}/${d.slice(11, 15)}-${d.slice(15)}`;
  });
  return [...new Set(numbers)];
};
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'Não foi possível concluir a operação.';
const size = (bytes: number) =>
  bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} MB`;
const dateTime = (value: number) => new Date(value * 1000).toLocaleString('pt-BR');
const escapeHtml = (value: string) =>
  value.replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] || c,
  );

// Saves the text already obtained (sanitized HTML) as a standalone file, with the
// reference of the query. Nothing is requested from SEI here.
export function downloadText(item: ReaderItem, content: SeiText) {
  const title = item.title || 'Documento SEI';
  const reference = [
    `SEI nº ${item.number}`,
    `Processo ${item.process_number}`,
    `Consultado em ${dateTime(content.fetched_at)}`,
    `SHA-256 ${content.sha256}`,
  ];
  const page = `<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>${escapeHtml(`SEI ${item.number} – ${title}`)}</title>
<style>body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;line-height:1.5}table{border-collapse:collapse}td,th{border:1px solid #999;padding:.25rem .5rem}header{border-bottom:1px solid #ccc;margin-bottom:1.5rem;color:#444;font-size:.9rem}</style>
</head>
<body>
<header>
<h1>${escapeHtml(title)}</h1>
<p>${reference.map(escapeHtml).join('<br>')}</p>
<p>Representação textual para leitura obtida pelo AnaliSEI. Não substitui o original assinado${
    content.source_url
      ? `: <a href="${escapeHtml(content.source_url)}">${escapeHtml(content.source_url)}</a>`
      : ''
  }.</p>
</header>
<main>
${content.html}
</main>
</body>
</html>
`;
  const name = `SEI ${item.number} - ${title}`
    .replace(/[\\/:*?"<>|\u0000-\u001f]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 120);
  const url = URL.createObjectURL(new Blob([page], { type: 'text/html;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `${name}.html`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
type OfflineStatus = {
  readable: number;
  saved: number;
  bytes: number;
  estimated_bytes: number;
  analysis_bytes: number;
  pending: { id: string; number: string; process_id: string }[];
};
export type ReaderItem = Pick<SeiItem, 'id' | 'number' | 'title' | 'process_number' | 'url'>;

// Marks the given words inside the rendered text and returns the first mark.
function highlight(root: HTMLElement, words: string[]) {
  const wanted = [...new Set(words.map((w) => w.trim()).filter(Boolean))].sort(
    (a, b) => b.length - a.length,
  );
  if (!wanted.length) return null;
  const escaped = wanted.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const pattern = new RegExp(
    `(?<![\\p{L}\\p{N}])(?:${escaped.join('|')})(?![\\p{L}\\p{N}])`,
    'giu',
  );
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  while (walker.nextNode()) nodes.push(walker.currentNode as Text);
  let first: HTMLElement | null = null;
  for (const node of nodes) {
    const value = node.nodeValue || '';
    pattern.lastIndex = 0;
    if (!pattern.test(value)) continue;
    pattern.lastIndex = 0;
    const fragment = document.createDocumentFragment();
    let last = 0;
    for (const match of value.matchAll(pattern)) {
      const index = match.index ?? 0;
      fragment.append(value.slice(last, index));
      const mark = document.createElement('mark');
      mark.textContent = match[0];
      fragment.append(mark);
      first ??= mark;
      last = index + match[0].length;
    }
    fragment.append(value.slice(last));
    node.replaceWith(fragment);
  }
  return first;
}

const statuses: Record<string, string> = {
  queued: 'Aguardando',
  running: 'Consultando',
  completed: 'Inventário atualizado',
  partial: 'Listagem parcial',
  failed: 'Falha na consulta',
  not_found: 'Processo não localizado',
  interaction_required: 'Verificação necessária',
};

export function SeiInventory({
  base,
  processes,
  addProcess,
  reloadProcesses,
  openPdf,
  initialProcessId = '',
}: {
  base: string;
  initialProcessId?: string;
  processes: Process[];
  addProcess: () => void;
  reloadProcesses: () => Promise<void>;
  openPdf: (sourceId: string, page: number) => void;
}) {
  const [items, setItems] = useState<SeiItem[]>([]);
  const [collections, setCollections] = useState<SeiCollection[]>([]);
  const [total, setTotal] = useState(0);
  const [processId, setProcessId] = useState(initialProcessId);
  const [sourceUrl, setSourceUrl] = useState('');
  const [q, setQ] = useState('');
  const [query, setQuery] = useState('');
  const [missing, setMissing] = useState(false);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reader, setReader] = useState<{ item: SeiItem; version?: string } | null>(null);
  const [downloading, setDownloading] = useState('');
  const sequence = useRef(0);
  const [offline, setOffline] = useState<OfflineStatus | null>(null);
  const [keeping, setKeeping] = useState<{ done: number; total: number } | null>(null);
  const stopKeeping = useRef(false);
  const [batchNumbers, setBatchNumbers] = useState('');
  const [batchQuery, setBatchQuery] = useState('');
  const urlInput = useRef<HTMLInputElement>(null);
  const [focusLink, setFocusLink] = useState(false);
  useEffect(() => {
    // The field is enabled only after the process selection renders.
    if (!focusLink || !processId || busy) return;
    urlInput.current?.focus();
    setFocusLink(false);
  }, [focusLink, processId, busy]);
  const anatel = processes.filter((p) => p.installation.trim().toLowerCase() === 'anatel');

  const refresh = useCallback(async () => {
    const current = ++sequence.current;
    const params = new URLSearchParams({
      q: query,
      process_id: processId,
      include_missing: String(missing),
      offset: String(offset),
      limit: '30',
    });
    const [result, history, status] = await Promise.all([
      api<{ items: SeiItem[]; total: number }>(`${base}/sei-items?${params}`),
      api<SeiCollection[]>(`${base}/sei-collections`),
      api<OfflineStatus>(`${base}/sei-offline?${new URLSearchParams({ process_id: processId })}`),
    ]);
    if (current !== sequence.current) return;
    setOffline(status);
    setItems(result.items);
    setTotal(result.total);
    setCollections(history);
  }, [base, query, processId, missing, offset]);

  useEffect(() => {
    refresh().catch((e) => setError(errorText(e)));
    return () => {
      sequence.current++;
    };
  }, [refresh]);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQuery(q);
      setOffset(0);
    }, 280);
    return () => window.clearTimeout(timer);
  }, [q]);
  async function download(item: SeiItem) {
    setDownloading(item.id);
    setError('');
    const prefix = `${base}/sei-items/${item.id}`;
    try {
      const content = item.saved_versions.length
        ? await api<SeiText>(`${prefix}/contents/${item.saved_versions[0].id}`)
        : await api<SeiText>(`${prefix}/read`, { method: 'POST' });
      downloadText(item, content);
      await refresh();
    } catch (e) {
      setError(
        item.url
          ? `${errorText(e)} Se for um arquivo (PDF ou anexo), use “Abrir no SEI” para baixá-lo na página oficial.`
          : errorText(e),
      );
    } finally {
      setDownloading('');
    }
  }
  const pending = collections.some((c) => ['queued', 'running'].includes(c.status));
  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => refresh().catch((e) => setError(errorText(e))), 2000);
    return () => window.clearInterval(timer);
  }, [pending, refresh]);

  const latest = collections.filter(
    (c, i, rows) => rows.findIndex((r) => r.process_id === c.process_id) === i,
  );
  const awaiting = latest.filter(
    (c) => c.status === 'interaction_required' && anatel.some((p) => p.id === c.process_id),
  );

  function openSearch(number: string) {
    // Copies only the number; the search and the verification stay with the user on the SEI page.
    const guide = `Cole o número ${number} na pesquisa pública, conclua a verificação e abra o processo. Depois copie o endereço da página com a lista de documentos e cole-o no campo Link público da listagem.`;
    setError('');
    // The clipboard API exists only in secure contexts (localhost, not http://analisei:8001).
    if (!window.isSecureContext || !navigator.clipboard) {
      setNotice(`Copie o número ${number}. ${guide}`);
      return;
    }
    setNotice(`Número ${number} copiado. ${guide}`);
    navigator.clipboard
      .writeText(number)
      .catch(() => setNotice(`Copie o número ${number}. ${guide}`));
  }

  function provideLink(id: string) {
    setProcessId(id);
    setSourceUrl('');
    setOffset(0);
    setFocusLink(true);
  }

  async function collect(link = sourceUrl) {
    const ids = processId ? [processId] : anatel.map((p) => p.id);
    if (!ids.length) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api(
        `${base}/sei-collections`,
        json('POST', { process_ids: ids, source_url: link.trim() }),
      );
      await refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  function prepareBatch(event: React.MouseEvent) {
    // Builds the free-text query and opens the official page; the user pastes it, completes the
    // verification and submits the search there. Nothing is sent to the SEI from here.
    setError('');
    const typed = processNumbers(batchNumbers);
    if (batchNumbers.trim() && !typed.length) {
      event.preventDefault();
      setError('Nenhum número de processo reconhecido. Use o formato 53500.000001/2026-10.');
      return;
    }
    const numbers = typed.length ? typed : anatel.map((p) => p.number);
    if (!numbers.length) {
      event.preventDefault();
      setError('Cole os números dos processos ou cadastre processos da Anatel nesta análise.');
      return;
    }
    const searchText = numbers.join(' ou ');
    setBatchQuery(searchText);
    const guide = `Na página da Anatel, cole a pesquisa no campo Pesquisa livre, conclua a verificação e clique em Pesquisar. Depois selecione toda a página de resultados (Ctrl+A), copie e cole no campo abaixo.`;
    const copied = window.isSecureContext && navigator.clipboard;
    setNotice(
      `${copied ? 'Pesquisa copiada' : 'Copie a pesquisa montada'} com ${numbers.length} ${numbers.length === 1 ? 'processo' : 'processos'}. ${guide}`,
    );
    if (copied)
      navigator.clipboard
        .writeText(searchText)
        .catch(() => setNotice(`Copie a pesquisa montada. ${guide}`));
    const known = new Set(anatel.map((p) => p.number));
    const missing = typed.filter((n) => !known.has(n));
    if (!missing.length) return;
    (async () => {
      try {
        for (const number of missing)
          await api(`${base}/processes`, json('POST', { number, installation: 'Anatel' }));
        await reloadProcesses();
      } catch (e) {
        setError(`Não foi possível cadastrar todos os processos: ${errorText(e)}`);
      }
    })();
  }

  async function pasteResults(markup: string, text: string) {
    setError('');
    setNotice('');
    if (!markup.trim()) {
      setError(
        /\d{5}\.\d{6}\/\d{4}-\d{2}/.test(text)
          ? 'O conteúdo colado veio sem os links dos processos. Copie diretamente da página de resultados no navegador, sem passar por um editor de texto.'
          : 'Cole aqui a página de resultados da pesquisa pública da Anatel.',
      );
      return;
    }
    setBusy(true);
    try {
      const result = await api<{ matched: string[]; missing: string[]; ignored: number }>(
        `${base}/sei-collections/from-results`,
        json('POST', { markup }),
      );
      const parts = [
        result.matched.length === 1
          ? `1 processo enviado para consulta: ${result.matched[0]}.`
          : `${result.matched.length} processos enviados para consulta: ${result.matched.join(', ')}.`,
      ];
      if (result.missing.length)
        parts.push(`Não apareceram nestes resultados: ${result.missing.join(', ')}.`);
      if (result.ignored)
        parts.push(
          result.ignored === 1
            ? '1 processo dos resultados não pertence a esta análise e foi ignorado.'
            : `${result.ignored} processos dos resultados não pertencem a esta análise e foram ignorados.`,
        );
      setNotice(parts.join(' '));
      await refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function keepOffline() {
    // Reads, one at a time, the texts of the listing that are not saved yet and keeps them
    // without expiration. Uses the same document links as "Abrir"; PDFs and attachments stay
    // with the user.
    setError('');
    setNotice('');
    stopKeeping.current = false;
    let saved = 0;
    let skipped = 0;
    try {
      const status = await api<OfflineStatus>(
        `${base}/sei-offline?${new URLSearchParams({ process_id: processId })}`,
      );
      const total = status.pending.length;
      if (!total) {
        setNotice(
          status.readable
            ? 'Todos os textos já estão guardados para consulta offline.'
            : 'Não há textos SEI legíveis nesta listagem. Consulte o SEI primeiro.',
        );
        return;
      }
      setKeeping({ done: 0, total });
      for (const [index, entry] of status.pending.entries()) {
        if (stopKeeping.current) break;
        const result = await api<{ saved: boolean }>(`${base}/sei-items/${entry.id}/offline`, {
          method: 'POST',
        });
        if (result.saved) saved++;
        else skipped++;
        setKeeping({ done: index + 1, total });
        // A short pause between documents keeps the load on the public service low.
        await new Promise((resolve) => window.setTimeout(resolve, 300));
      }
      const parts = [
        `${saved} ${saved === 1 ? 'texto guardado' : 'textos guardados'} para consulta offline.`,
      ];
      if (skipped)
        parts.push(
          `${skipped} ${skipped === 1 ? 'item não é texto' : 'itens não são texto'} (PDF, anexo ou indisponível) e continua no SEI.`,
        );
      if (stopKeeping.current) parts.push('Interrompido por você; pode continuar depois.');
      setNotice(parts.join(' '));
    } catch (e) {
      setError(
        `${errorText(e)} ${saved} ${saved === 1 ? 'texto foi guardado' : 'textos foram guardados'}. Atualize o link da listagem e tente de novo para continuar de onde parou.`,
      );
    } finally {
      setKeeping(null);
      await refresh().catch(() => undefined);
    }
  }

  async function clearCache() {
    if (
      !window.confirm(
        'Limpar os textos temporários desta análise? O inventário, os PDFs importados e os textos salvos para uso offline serão preservados.',
      )
    )
      return;
    setBusy(true);
    setError('');
    try {
      const result = await api<{ message: string }>(`${base}/sei-cache`, { method: 'DELETE' });
      setNotice(result.message);
      await refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="info">
        <CircleAlert size={18} />
        <span>
          Ao consultar ou atualizar um processo, o AnaliSEI baixa a listagem e guarda todos os
          textos SEI para consulta offline. PDFs e anexos continuam sendo baixados por você no SEI.
        </span>
      </div>
      <section className="sei-consult">
        <div className="sei-consult-row">
          <label>
            Processos da Anatel
            <select
              aria-label="Processo para consulta SEI"
              value={processId}
              onChange={(e) => {
                setProcessId(e.target.value);
                setSourceUrl('');
                setOffset(0);
              }}
            >
              <option value="">Todos os processos da Anatel</option>
              {anatel.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.number}
                </option>
              ))}
            </select>
          </label>
          <button
            className="primary"
            disabled={busy || !anatel.length || (!processId && anatel.length > 20)}
            onClick={() => collect()}
          >
            {busy ? <LoaderCircle className="spin" size={17} /> : <RefreshCw size={17} />}Consultar
            SEI
          </button>
          {keeping ? (
            <button className="secondary" onClick={() => (stopKeeping.current = true)}>
              <LoaderCircle className="spin" size={17} />
              Guardando {keeping.done} de {keeping.total}… Parar
            </button>
          ) : (
            offline &&
            offline.pending.length > 0 &&
            !pending && (
              <button
                className="secondary"
                disabled={busy}
                title="Os textos são baixados sozinhos a cada consulta. Use para tentar de novo os que falharam. PDFs e anexos continuam no SEI."
                onClick={keepOffline}
              >
                <HardDriveDownload size={17} />
                Baixar textos que faltam
              </button>
            )
          )}
          <a
            className="secondary sei-link"
            href={SEARCH_URL}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => {
              const selected = anatel.find((p) => p.id === processId);
              if (selected) openSearch(selected.number);
            }}
          >
            <ExternalLink size={16} />
            Abrir pesquisa pública
          </a>
        </div>
        {offline && offline.readable > 0 && (
          <p className="sei-hint" role="status">
            {offline.saved === offline.readable
              ? offline.readable === 1
                ? 'O texto SEI está guardado para consulta offline'
                : `Todos os ${offline.readable} textos SEI estão guardados para consulta offline`
              : `${offline.saved} de ${offline.readable} textos SEI guardados para consulta offline`}
            {offline.saved > 0 && `, ocupando ${size(offline.bytes)} no disco`}
            {offline.saved > 0 &&
              offline.saved < offline.readable &&
              ` (cerca de ${size(offline.estimated_bytes)} com todos)`}
            {processId &&
              offline.analysis_bytes > offline.bytes &&
              `. Toda a análise: ${size(offline.analysis_bytes)}`}
            .
          </p>
        )}
        {!anatel.length && (
          <p className="sei-hint">
            Cadastre um processo da Anatel para consultar a listagem.{' '}
            <button className="text-btn" onClick={addProcess}>
              Cadastrar processo
            </button>
          </p>
        )}
        {!processId && anatel.length > 20 && (
          <p className="sei-hint">
            Selecione um processo para consultar. O limite por lote é de 20 processos.
          </p>
        )}
        <label className="sei-url-label">
          Link público da listagem (opcional)
          <input
            type="url"
            aria-label="Link público da listagem"
            placeholder="Selecione um processo e cole o endereço da página Pesquisa Processual do SEI"
            ref={urlInput}
            value={sourceUrl}
            disabled={!processId || busy}
            onChange={(e) => setSourceUrl(e.target.value)}
            onPaste={(e) => {
              const pasted = e.clipboardData.getData('text');
              const link = listingUrl(pasted);
              if (!link) return;
              e.preventDefault();
              setSourceUrl(link);
              collect(link);
            }}
          />
        </label>
        {sourceUrl.trim() && !listingUrl(sourceUrl) && (
          <p className="sei-hint sei-url-warning" role="status">
            Este endereço não parece ser a página de listagem de um processo na consulta pública da
            Anatel. Copie o endereço da página Pesquisa Processual, aberta a partir do resultado da
            pesquisa.
          </p>
        )}
        <p className="sei-hint">
          Se a pesquisa por número pedir verificação, selecione o processo e use Abrir pesquisa
          pública: o número é copiado para você colar no SEI. Conclua a verificação, abra o processo
          e copie o endereço da página que lista os documentos. Ao colar esse link acima, a consulta
          começa na hora. As próximas atualizações reutilizam o link enquanto ele estiver válido.
        </p>
        <div className="sei-results-paste">
          <strong>Carregar vários processos de uma vez</strong>
          <label className="sei-batch-label">
            1. Números dos processos (opcional)
            <textarea
              aria-label="Números dos processos para o lote"
              placeholder="Cole os números, um por linha ou separados por vírgula. Em branco, usa os processos da Anatel desta análise."
              rows={2}
              value={batchNumbers}
              onChange={(e) => setBatchNumbers(e.target.value)}
            />
          </label>
          <a
            className="secondary sei-link sei-batch-open"
            href={SEARCH_URL}
            target="_blank"
            rel="noopener noreferrer"
            onClick={prepareBatch}
          >
            <ExternalLink size={16} />
            Copiar pesquisa e abrir Anatel
          </a>
          {batchQuery && (
            <input
              className="sei-batch-query"
              aria-label="Pesquisa montada"
              readOnly
              value={batchQuery}
              onFocus={(e) => e.target.select()}
            />
          )}
          <p className="sei-hint">
            2. Na Anatel, cole a pesquisa no campo Pesquisa livre, conclua a verificação e clique em
            Pesquisar. Números novos são cadastrados nesta análise como processos da Anatel.
          </p>
          <p className="sei-hint">
            3. Na página de resultados, selecione tudo (Ctrl+A), copie e cole abaixo. O AnaliSEI
            consulta os processos desta análise que aparecem ali e ignora os demais. Se houver mais
            de uma página de resultados, repita em cada página.
          </p>
          <textarea
            aria-label="Colar resultados da pesquisa pública"
            placeholder="Cole aqui a página de resultados da pesquisa pública"
            rows={2}
            value=""
            disabled={busy || !anatel.length}
            onChange={() => undefined}
            onPaste={(e) => {
              e.preventDefault();
              pasteResults(
                e.clipboardData.getData('text/html'),
                e.clipboardData.getData('text/plain'),
              );
            }}
          />
        </div>
        {awaiting.length > 0 && (
          <div className="sei-awaiting" aria-label="Processos aguardando verificação">
            <strong>
              {awaiting.length === 1
                ? '1 processo aguarda verificação na pesquisa pública'
                : `${awaiting.length} processos aguardam verificação na pesquisa pública`}
            </strong>
            {awaiting.map((c) => (
              <div key={c.process_id} className="sei-awaiting-row">
                <span>{c.process_number}</span>
                <a
                  className="text-btn"
                  href={SEARCH_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={`Abrir pesquisa pública para ${c.process_number}`}
                  onClick={() => openSearch(c.process_number)}
                >
                  Abrir pesquisa e copiar número
                </a>
                <button
                  className="text-btn"
                  aria-label={`Informar link de ${c.process_number}`}
                  onClick={() => provideLink(c.process_id)}
                >
                  Informar link
                </button>
              </div>
            ))}
          </div>
        )}
        {collections.length > 0 && (
          <div className="sei-current-queries" aria-live="polite">
            {latest
              .filter((c) => !processId || c.process_id === processId)
              .map((c) => (
                <div key={c.id} className={`sei-query ${c.status}`}>
                  <strong>
                    {c.process_number} · {statuses[c.status] || c.status}
                  </strong>
                  <span>{c.message}</span>
                  <small>{dateTime(c.updated_at)}</small>
                </div>
              ))}
          </div>
        )}
      </section>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <div className="info" role="status">
          {notice}
        </div>
      )}
      <div className="catalogue-toolbar">
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label="Buscar no inventário SEI"
            placeholder="Número SEI, tipo, descrição ou unidade…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <button className="secondary" onClick={clearCache} disabled={busy}>
          <Trash2 size={15} />
          Limpar cache
        </button>
      </div>
      <label className="sei-checkbox">
        <input
          type="checkbox"
          checked={missing}
          onChange={(e) => {
            setMissing(e.target.checked);
            setOffset(0);
          }}
        />
        Mostrar itens ausentes da última listagem completa
      </label>
      <section className="catalogue">
        <div className="section-bar">
          <span>
            <strong>{total}</strong> itens no inventário
          </span>
          <span>Conteúdo sob demanda</span>
        </div>
        {!items.length ? (
          <div className="empty">
            <BookOpen size={28} />
            <h2>Nenhum item listado</h2>
            <p>
              Consulte os processos ou ajuste os filtros. Nenhum documento será baixado em lote.
            </p>
          </div>
        ) : (
          <>
            <div className="table-scroll">
              <table className="sei-table">
                <thead>
                  <tr>
                    <th>DOCUMENTO / PROCESSO</th>
                    <th>DATAS E UNIDADE</th>
                    <th>ACESSO E ARMAZENAMENTO</th>
                    <th>AÇÕES</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <strong>{item.title || 'Sem descrição'}</strong>
                        <small className="sei-meta">
                          {item.kind === 'process' ? 'Processo relacionado' : 'SEI nº'}{' '}
                          {item.number}
                        </small>
                        <small className="sei-meta">No processo {item.process_number}</small>
                        <div className="sei-badges">
                          {item.change === 'new' && <span>Novo</span>}
                          {item.change === 'changed' && <span>Atualizado</span>}
                          {!item.present && <span>Ausente da última listagem</span>}
                        </div>
                      </td>
                      <td>
                        {item.document_date || 'Data não informada'}
                        <small className="sei-meta">
                          Inclusão: {item.included_date || 'não informada'}
                        </small>
                        <small className="sei-meta">{item.unit || 'Unidade não informada'}</small>
                      </td>
                      <td>
                        <span>
                          {item.access === 'restricted'
                            ? 'Acesso restrito'
                            : item.url
                              ? 'Link disponível'
                              : 'Acesso não verificado'}
                        </span>
                        <small className="sei-meta">
                          {{
                            saved: 'Texto salvo offline',
                            cached: 'Texto em cache',
                            listed: 'Apenas listado',
                          }[item.storage] || 'Apenas listado'}
                        </small>
                        {item.restriction && (
                          <small className="sei-meta" title={item.restriction}>
                            {item.restriction}
                          </small>
                        )}
                      </td>
                      <td>
                        <div className="sei-item-actions">
                          {item.kind === 'document' &&
                            item.access === 'linked' &&
                            Boolean(item.present) && (
                              <button className="text-btn" onClick={() => setReader({ item })}>
                                <BookOpen size={15} />
                                Ler texto
                              </button>
                            )}
                          {item.saved_versions.length > 0 && (
                            <button
                              className="text-btn"
                              onClick={() =>
                                setReader({ item, version: item.saved_versions[0].id })
                              }
                            >
                              Abrir texto salvo
                            </button>
                          )}
                          {item.kind === 'document' &&
                            ((item.access === 'linked' && Boolean(item.present)) ||
                              item.saved_versions.length > 0) && (
                              <button
                                className="text-btn"
                                disabled={downloading === item.id}
                                onClick={() => download(item)}
                              >
                                {downloading === item.id ? (
                                  <LoaderCircle className="spin" size={15} />
                                ) : (
                                  <Download size={15} />
                                )}
                                Baixar
                              </button>
                            )}
                          {item.url && (
                            <a href={item.url} target="_blank" rel="noopener noreferrer">
                              <ExternalLink size={14} />
                              Abrir no SEI
                            </a>
                          )}
                          {item.pdf_matches.map((match) => (
                            <button
                              key={match.source_id + match.page}
                              className="text-btn"
                              onClick={() => openPdf(match.source_id, match.page)}
                            >
                              Abrir no PDF importado
                            </button>
                          ))}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <span>
                {offset + 1}–{Math.min(offset + items.length, total)} de {total}
              </span>
              <div>
                <button
                  className="text-btn"
                  disabled={!offset}
                  onClick={() => setOffset(Math.max(0, offset - 30))}
                >
                  Anterior
                </button>
                <button
                  className="text-btn"
                  disabled={offset + 30 >= total}
                  onClick={() => setOffset(offset + 30)}
                >
                  Próxima
                </button>
              </div>
            </div>
          </>
        )}
      </section>
      {collections.length > 0 && (
        <details className="sei-history">
          <summary>Histórico das consultas</summary>
          {collections.map((c) => (
            <article key={c.id}>
              <strong>
                {c.process_number} · {statuses[c.status] || c.status}
              </strong>
              <span>
                {dateTime(c.created_at)} · {c.message}
              </span>
            </article>
          ))}
        </details>
      )}
      {reader && (
        <TextReader
          key={reader.item.id + (reader.version || '')}
          base={base}
          item={reader.item}
          version={reader.version}
          close={() => setReader(null)}
          updated={refresh}
        />
      )}
    </>
  );
}

export function TextReader({
  base,
  item,
  version,
  close,
  updated,
  words = [],
  backLabel = 'Voltar ao inventário',
}: {
  base: string;
  item: ReaderItem;
  version?: string;
  close: () => void;
  updated: () => Promise<void>;
  words?: string[];
  backLabel?: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const [found, setFound] = useState(0);
  const [content, setContent] = useState<SeiText | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    let active = true;
    const prefix = `${base}/sei-items/${item.id}`;
    const request = version
      ? api<SeiText>(`${prefix}/contents/${version}`)
      : api<SeiText>(`${prefix}/read`, { method: 'POST' });
    request
      .then((result) => {
        if (active) {
          setContent(result);
          updated().catch(() => {});
        }
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      });
    return () => {
      active = false;
      element?.close();
    };
  }, [base, item.id, version]);
  useEffect(() => {
    if (!content || !body.current || !words.length) return;
    const first = highlight(body.current, words);
    setFound(body.current.querySelectorAll('mark').length);
    first?.scrollIntoView({ block: 'center' });
  }, [content, words]);
  async function keep() {
    if (!content) return;
    setBusy(true);
    setError('');
    try {
      setContent(
        await api<SeiText>(`${base}/sei-items/${item.id}/contents/${content.id}/keep`, {
          method: 'POST',
        }),
      );
      await updated();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog
      className="sei-text-dialog"
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      aria-label={`Leitor de texto SEI ${item.number}`}
    >
      <div className="modal-header">
        <div>
          <span className="eyebrow">SEI Nº {item.number}</span>
          <h2>{item.title}</h2>
          <p>
            {item.process_number} ·{' '}
            {content ? `Consultado em ${dateTime(content.fetched_at)}` : 'Obtendo texto…'}
          </p>
        </div>
        <button className="icon-btn" aria-label="Fechar leitor de texto" onClick={close}>
          <X size={20} />
        </button>
      </div>
      <div className="sei-reader-tools">
        <button className="text-btn" onClick={close}>
          <ArrowLeft size={16} />
          {backLabel}
        </button>
        {words.length > 0 && content && (
          <span className="reader-found">
            {found
              ? `${found} ${found === 1 ? 'ocorrência destacada' : 'ocorrências destacadas'}`
              : 'Termos não destacados nesta visualização'}
          </span>
        )}
        {item.url && (
          <a href={item.url} target="_blank" rel="noopener noreferrer">
            <ExternalLink size={15} />
            Abrir original no SEI
          </a>
        )}
        {content && (
          <button className="secondary" onClick={() => downloadText(item, content)}>
            <Download size={16} />
            Baixar
          </button>
        )}
        {content && (
          <button className="secondary" onClick={keep} disabled={busy || content.saved}>
            {busy ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
            {content.saved ? 'Texto salvo offline' : 'Salvar texto offline'}
          </button>
        )}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!content && !error && (
        <div className="empty">
          <LoaderCircle className="spin" size={25} />
          <p>Lendo o documento solicitado…</p>
        </div>
      )}
      {content && (
        <>
          <div
            ref={body}
            className="sei-text-content"
            dangerouslySetInnerHTML={{ __html: content.html }}
          />
          <details className="sei-reference">
            <summary>Referência da consulta</summary>
            <p>
              SEI nº {item.number} · {dateTime(content.fetched_at)}
            </p>
            <p className="hash">SHA-256: {content.sha256}</p>
            <p>
              Representação textual para leitura.{' '}
              {content.saved
                ? 'Esta versão foi preservada para uso offline.'
                : 'Este texto está em cache temporário. Salve para preservar esta versão.'}
            </p>
          </details>
        </>
      )}
    </dialog>
  );
}
