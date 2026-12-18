import { useEffect, useState } from 'react';
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  FileText,
  LoaderCircle,
  Search,
  X,
} from 'lucide-react';
import { api, type Process, type TextHit, type TextSearchResult, type TextSnippet } from './api';
import { TextReader } from './SeiInventory';

export interface TextSearchState {
  q: string;
  processId: string;
  origin: 'all' | 'pdf' | 'sei';
  variations: boolean;
  offset: number;
}

export const emptyTextSearch: TextSearchState = {
  q: '',
  processId: '',
  origin: 'all',
  variations: true,
  offset: 0,
};

const LIMIT = 30;
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'Não foi possível concluir a pesquisa.';
const dateTime = (value: number) => new Date(value * 1000).toLocaleString('pt-BR');

function Snippet({ snippet }: { snippet: TextSnippet }) {
  const parts = [];
  let last = 0;
  snippet.marks.forEach(([start, end], index) => {
    if (start < last) return;
    parts.push(snippet.text.slice(last, start));
    parts.push(<mark key={index}>{snippet.text.slice(start, end)}</mark>);
    last = end;
  });
  parts.push(snippet.text.slice(last));
  return (
    <p className="text-hit-snippet">
      {snippet.page != null && <span className="snippet-page">p. {snippet.page}</span>}
      {parts}
    </p>
  );
}

export function TextSearch({
  base,
  processes,
  state,
  setState,
  openPdf,
}: {
  base: string;
  processes: Process[];
  state: TextSearchState;
  setState: (next: TextSearchState) => void;
  openPdf: (sourceId: string, page: number) => void;
}) {
  const [q, setQ] = useState(state.q);
  const [result, setResult] = useState<TextSearchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [reader, setReader] = useState<TextHit | null>(null);
  const update = (change: Partial<TextSearchState>) => setState({ ...state, offset: 0, ...change });

  useEffect(() => {
    if (q === state.q) return;
    const timer = window.setTimeout(() => update({ q }), 350);
    return () => window.clearTimeout(timer);
  }, [q]);

  useEffect(() => {
    if (!state.q.trim()) {
      setResult(null);
      setError('');
      return;
    }
    let active = true;
    setLoading(true);
    const params = new URLSearchParams({
      q: state.q,
      process_id: state.processId,
      origin: state.origin,
      variations: String(state.variations),
      offset: String(state.offset),
      limit: String(LIMIT),
    });
    api<TextSearchResult>(`${base}/text-search?${params}`)
      .then((data) => {
        if (!active) return;
        setResult(data);
        setError('');
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [base, state]);

  const coverage = result?.coverage;
  return (
    <>
      <div className="catalogue-toolbar text-search-toolbar">
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label="Pesquisar nos textos"
            placeholder='Ex.: multa "pedido de reconsideração" ou advertência -arquivado'
            value={q}
            autoFocus
            onChange={(e) => setQ(e.target.value)}
          />
          {q && (
            <button className="icon-btn" aria-label="Limpar pesquisa" onClick={() => setQ('')}>
              <X size={15} />
            </button>
          )}
        </label>
        <select
          className="filter-select"
          aria-label="Filtrar por processo"
          value={state.processId}
          onChange={(e) => update({ processId: e.target.value })}
        >
          <option value="">Todos os processos</option>
          {processes.map((p) => (
            <option key={p.id} value={p.id}>
              {p.number}
            </option>
          ))}
        </select>
        <select
          className="filter-select"
          aria-label="Origem do texto"
          value={state.origin}
          onChange={(e) => update({ origin: e.target.value as TextSearchState['origin'] })}
        >
          <option value="all">PDFs e textos SEI</option>
          <option value="pdf">Somente PDFs</option>
          <option value="sei">Somente textos SEI</option>
        </select>
        <label className="sei-checkbox text-search-check">
          <input
            type="checkbox"
            checked={state.variations}
            onChange={(e) => update({ variations: e.target.checked })}
          />
          Incluir variações da palavra
        </label>
      </div>
      <p className="search-help">
        Todas as palavras precisam aparecer no documento. Use aspas para frase exata,{' '}
        <strong>ou</strong> para alternativas e <strong>-palavra</strong> para excluir. Acentos e
        maiúsculas não importam.
        {state.variations && ' Com variações, "multa" também encontra "multas" e "multado".'}
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!state.q.trim() ? (
        <div className="empty">
          <Search size={26} />
          <h2>Pesquise no conteúdo dos documentos</h2>
          <p>
            A pesquisa alcança as páginas lidas dos PDFs importados e os textos SEI já abertos ou
            salvos nesta análise.
          </p>
        </div>
      ) : loading && !result ? (
        <div className="empty">
          <LoaderCircle className="spin" size={25} />
          <p>Pesquisando…</p>
        </div>
      ) : result ? (
        <>
          <div className="text-search-summary" aria-live="polite">
            <strong>
              {result.total === 0
                ? 'Nenhum documento encontrado'
                : `${result.total.toLocaleString('pt-BR')} ${result.total === 1 ? 'documento encontrado' : 'documentos encontrados'}`}
            </strong>
            {loading && <LoaderCircle className="spin" size={15} />}
            {coverage && (
              <span>
                Pesquisados: {coverage.pdf_pages.toLocaleString('pt-BR')} páginas de PDF e{' '}
                {coverage.sei_texts.toLocaleString('pt-BR')}{' '}
                {coverage.sei_texts === 1 ? 'texto SEI' : 'textos SEI'}.
              </span>
            )}
          </div>
          {coverage && coverage.sei_without_text > 0 && state.origin !== 'pdf' && (
            <p className="text-search-notice">
              {coverage.sei_without_text}{' '}
              {coverage.sei_without_text === 1
                ? 'documento do inventário SEI ainda não teve o texto aberto'
                : 'documentos do inventário SEI ainda não tiveram o texto aberto'}{' '}
              e ficam fora desta pesquisa. Textos em cache temporário deixam de ser pesquisados
              quando o cache vence; salve offline os que quiser manter.
            </p>
          )}
          <ol className="text-hits">
            {result.items.map((hit) => (
              <li key={hit.kind + hit.key} className="text-hit">
                <div className="text-hit-head">
                  <span className={`origin-tag ${hit.kind}`}>
                    {hit.kind === 'pdf' ? <FileText size={13} /> : <BookOpen size={13} />}
                    {hit.kind === 'pdf' ? 'PDF' : hit.saved ? 'Texto SEI salvo' : 'Texto SEI'}
                  </span>
                  <button
                    className="text-hit-title"
                    onClick={() =>
                      hit.kind === 'pdf' ? openPdf(hit.source_id!, hit.page || 1) : setReader(hit)
                    }
                  >
                    {hit.title || 'Documento sem título'}
                  </button>
                  <span className="text-hit-count">
                    {hit.occurrences} {hit.occurrences === 1 ? 'ocorrência' : 'ocorrências'}
                  </span>
                </div>
                <div className="text-hit-meta">
                  {hit.process_number && <span>Processo {hit.process_number}</span>}
                  {hit.sei_number && <span>SEI nº {hit.sei_number}</span>}
                  {hit.kind === 'pdf' && hit.pages && (
                    <span>
                      {hit.filename} · {hit.pages.length === 1 ? 'página' : 'páginas'}{' '}
                      {hit.pages.slice(0, 12).join(', ')}
                      {hit.pages.length > 12 ? '…' : ''}
                    </span>
                  )}
                  {hit.kind === 'sei' && hit.fetched_at && (
                    <span>Texto obtido em {dateTime(hit.fetched_at)}</span>
                  )}
                </div>
                {hit.snippets.map((s, i) => (
                  <Snippet key={i} snippet={s} />
                ))}
              </li>
            ))}
          </ol>
          {result.total > LIMIT && (
            <div className="pagination text-search-pager">
              <button
                className="secondary"
                disabled={state.offset === 0}
                onClick={() => update({ offset: Math.max(0, state.offset - LIMIT) })}
              >
                <ChevronLeft size={16} />
                Anteriores
              </button>
              <span>
                {state.offset + 1}–{Math.min(result.total, state.offset + LIMIT)} de {result.total}
              </span>
              <button
                className="secondary"
                disabled={state.offset + LIMIT >= result.total}
                onClick={() => update({ offset: state.offset + LIMIT })}
              >
                Próximos
                <ChevronRight size={16} />
              </button>
            </div>
          )}
        </>
      ) : null}
      {reader && (
        <TextReader
          key={reader.key}
          base={base}
          item={{
            id: reader.item_id!,
            number: reader.sei_number,
            title: reader.title,
            process_number: reader.process_number,
            url: reader.url || '',
          }}
          version={reader.content_id}
          words={reader.words}
          backLabel="Voltar à pesquisa"
          close={() => setReader(null)}
          updated={async () => {}}
        />
      )}
    </>
  );
}
