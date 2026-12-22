import { useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  CircleAlert,
  LoaderCircle,
  Search,
  Users,
  X,
} from 'lucide-react';
import { api, type Process } from './api';
import { TextReader } from './SeiInventory';

export interface AtoresState {
  processId: string;
  q: string;
  kind: string;
  open: string;
}
export const emptyAtores: AtoresState = { processId: '', q: '', kind: '', open: '' };

type Group = 'partes' | 'responsaveis' | 'representantes' | 'unidades' | 'outros';
type Kind = 'pessoa' | 'empresa' | 'orgao' | 'entidade' | 'unidade' | 'indefinido';

interface ActorSource {
  kind: 'cadastro' | 'andamentos' | 'listagem' | 'sei' | 'pdf';
  role: string;
  title: string;
  excerpt: string;
  process_number: string;
  date: string;
  sei_number?: string;
  item_id?: string;
  content_id?: string;
  url?: string;
  source_id?: string;
  page?: number;
}
interface Actor {
  key: string;
  name: string;
  aliases: string[];
  kind: Kind;
  group: Group;
  cnpjs: string[];
  positions: string[];
  roles: { key: string; label: string; count: number }[];
  documents: number;
  document_types: { type: string; count: number }[];
  processes: string[];
  first: string;
  last: string;
  source_count: number;
  sources: ActorSource[];
}
interface ActorsResult {
  actors: Actor[];
  coverage: {
    sei_texts: number;
    sei_without_text: number;
    pdf_pages: number;
    without_header: string[];
  };
}

const GROUPS: [Group, string, string][] = [
  ['partes', 'Partes interessadas', 'Quem tem interesse no processo ou é alcançado por ele'],
  ['responsaveis', 'Responsáveis', 'Quem relata, decide, fiscaliza ou assina os documentos'],
  ['representantes', 'Representantes', 'Quem fala ou assina em nome de uma parte'],
  ['unidades', 'Unidades', 'Setores por onde o processo passou ou que incluíram documentos'],
  ['outros', 'Outros citados', 'Destinatários e empresas mencionadas com CNPJ'],
];
const KINDS: Record<Kind, string> = {
  pessoa: 'Pessoa',
  empresa: 'Empresa',
  orgao: 'Órgão público',
  entidade: 'Associação ou entidade',
  unidade: 'Unidade',
  indefinido: 'Tipo não identificado',
};

const plain = (value: string) =>
  value
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
const day = (value: string) => value.split('-').reverse().join('/');
const period = (actor: Actor) =>
  !actor.first
    ? ''
    : actor.first === actor.last
      ? day(actor.first)
      : `${day(actor.first)} a ${day(actor.last)}`;
const count = (value: number, one: string, many: string) =>
  `${value.toLocaleString('pt-BR')} ${value === 1 ? one : many}`;

export function Atores({
  base,
  processes,
  state,
  setState,
  openPdf,
  searchName,
}: {
  base: string;
  processes: Process[];
  state: AtoresState;
  setState: (next: AtoresState) => void;
  openPdf: (sourceId: string, page: number) => void;
  searchName: (name: string) => void;
}) {
  const [result, setResult] = useState<ActorsResult | null>(null);
  const [error, setError] = useState('');
  const [reader, setReader] = useState<{ source: ActorSource; words: string[] } | null>(null);
  const update = (change: Partial<AtoresState>) => setState({ ...state, ...change });

  useEffect(() => {
    let active = true;
    setResult(null);
    setError('');
    api<ActorsResult>(`${base}/atores?process_id=${encodeURIComponent(state.processId)}`)
      .then((data) => {
        if (active) setResult(data);
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : 'Falha ao identificar os atores.');
      });
    return () => {
      active = false;
    };
  }, [base, state.processId]);

  const words = plain(state.q).split(/\s+/).filter(Boolean);
  const shown = (result?.actors || []).filter((actor) => {
    if (state.kind && actor.kind !== state.kind) return false;
    const text = plain(
      [actor.name, ...actor.aliases, ...actor.cnpjs, ...actor.positions].join(' ') +
        ' ' +
        actor.roles.map((r) => r.label).join(' '),
    );
    return words.every((word) => text.includes(word));
  });
  const coverage = result?.coverage;

  return (
    <>
      <div className="catalogue-toolbar text-search-toolbar">
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label="Filtrar atores"
            placeholder="Nome, cargo, papel ou CNPJ"
            value={state.q}
            onChange={(e) => update({ q: e.target.value })}
          />
          {state.q && (
            <button
              className="icon-btn"
              aria-label="Limpar filtro"
              onClick={() => update({ q: '' })}
            >
              <X size={15} />
            </button>
          )}
        </label>
        <select
          className="filter-select"
          aria-label="Processo dos atores"
          value={state.processId}
          onChange={(e) => update({ processId: e.target.value, open: '' })}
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
          aria-label="Tipo de ator"
          value={state.kind}
          onChange={(e) => update({ kind: e.target.value })}
        >
          <option value="">Todos os tipos</option>
          {Object.entries(KINDS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <p className="search-help">
        Identificação automática pelo cadastro do SEI, pelas assinaturas e pelo que está escrito nos
        textos. Clique em um nome para conferir de onde veio cada papel.
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!result && !error && (
        <div className="empty">
          <LoaderCircle className="spin" size={25} />
          <p>Lendo os textos para identificar os atores. A primeira vez pode demorar.</p>
        </div>
      )}
      {coverage && (
        <>
          <div className="text-search-summary" aria-live="polite">
            <strong>{count(shown.length, 'ator identificado', 'atores identificados')}</strong>
            <span>
              Lidos: {count(coverage.sei_texts, 'texto SEI', 'textos SEI')} e{' '}
              {count(coverage.pdf_pages, 'página de PDF', 'páginas de PDF')}.
            </span>
          </div>
          {coverage.without_header.length > 0 && (
            <div className="info actors-notice">
              <CircleAlert size={16} />
              <span>
                {coverage.without_header.length === 1
                  ? `Atualize o processo ${coverage.without_header[0]} no Inventário SEI para ler os interessados cadastrados.`
                  : `Atualize ${coverage.without_header.length} processos no Inventário SEI para ler os interessados cadastrados.`}
              </span>
            </div>
          )}
          {coverage.sei_without_text > 0 && (
            <div className="info actors-notice">
              <CircleAlert size={16} />
              <span>
                {count(
                  coverage.sei_without_text,
                  'documento ainda está sem texto baixado e ficou',
                  'documentos ainda estão sem texto baixado e ficaram',
                )}{' '}
                fora desta identificação.
              </span>
            </div>
          )}
          {shown.length === 0 && (
            <div className="empty">
              <Users size={26} />
              <h2>Nenhum ator encontrado</h2>
              <p>
                {result.actors.length
                  ? 'Mude os filtros para ver os demais.'
                  : 'Consulte o processo no Inventário SEI ou importe os PDFs dele.'}
              </p>
            </div>
          )}
        </>
      )}
      {GROUPS.map(([group, title, help]) => {
        const rows = shown.filter((a) => a.group === group);
        if (!rows.length) return null;
        return (
          <section className="actors-group" key={group} aria-label={title}>
            <h2>
              {title} <span>{rows.length}</span>
              <small>{help}</small>
            </h2>
            <ul>
              {rows.map((actor) => (
                <ActorRow
                  key={actor.key}
                  actor={actor}
                  open={state.open === actor.key}
                  toggle={() => update({ open: state.open === actor.key ? '' : actor.key })}
                  showProcesses={!state.processId}
                  searchName={searchName}
                  openSource={(source) =>
                    source.kind === 'pdf'
                      ? openPdf(source.source_id!, source.page || 1)
                      : setReader({ source, words: [actor.name, ...actor.aliases] })
                  }
                />
              ))}
            </ul>
          </section>
        );
      })}
      {result && result.actors.length > 0 && (
        <p className="search-help actors-note">
          Nomes iguais são reunidos, mas homônimos podem existir. O tipo é deduzido do nome quando
          não há CNPJ ou assinatura. A ausência de alguém nesta lista não prova que não participou.
        </p>
      )}
      {reader && (
        <TextReader
          key={reader.source.item_id}
          base={base}
          item={{
            id: reader.source.item_id!,
            number: reader.source.sei_number || '',
            title: reader.source.title,
            process_number: reader.source.process_number,
            url: reader.source.url || '',
          }}
          version={reader.source.content_id}
          words={reader.words}
          backLabel="Voltar aos atores"
          close={() => setReader(null)}
          updated={async () => {}}
        />
      )}
    </>
  );
}

function ActorRow({
  actor,
  open,
  toggle,
  showProcesses,
  openSource,
  searchName,
}: {
  actor: Actor;
  open: boolean;
  toggle: () => void;
  showProcesses: boolean;
  openSource: (source: ActorSource) => void;
  searchName: (name: string) => void;
}) {
  const details = [
    actor.positions[0],
    actor.cnpjs.length ? `CNPJ ${actor.cnpjs.join(', ')}` : '',
    showProcesses && actor.processes.length > 1 ? `${actor.processes.length} processos` : '',
  ].filter(Boolean);
  const roleName = (key: string) => actor.roles.find((r) => r.key === key)?.label || '';
  return (
    <li className="actor">
      <button className="actor-row" aria-expanded={open} onClick={toggle}>
        {open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
        <span className="actor-name">
          <strong>{actor.name}</strong>
          {details.length > 0 && <small>{details.join(' · ')}</small>}
        </span>
        <span className="actor-kind">{KINDS[actor.kind]}</span>
        <span className="actor-roles">
          {actor.roles.map((role) => (
            <span className="actor-role" key={role.key}>
              {role.label}
            </span>
          ))}
        </span>
        <span className="actor-count">
          {actor.documents > 0 && count(actor.documents, 'documento', 'documentos')}
          {actor.first && <small>{period(actor)}</small>}
        </span>
      </button>
      {open && (
        <div className="actor-detail">
          {actor.aliases.length > 0 && <p>Também aparece como {actor.aliases.join('; ')}.</p>}
          {actor.positions.length > 1 && (
            <p>Outros cargos: {actor.positions.slice(1).join('; ')}.</p>
          )}
          {actor.document_types.length > 0 && (
            <p>
              Aparece em: {actor.document_types.map((t) => `${t.type} (${t.count})`).join(', ')}
            </p>
          )}
          {showProcesses && actor.processes.some(Boolean) && (
            <p>Processos: {actor.processes.filter(Boolean).join(', ')}</p>
          )}
          <ol>
            {actor.sources.map((source, index) => (
              <li key={index}>
                <div>
                  <span className="actor-role">{roleName(source.role)}</span>
                  {source.kind === 'sei' || source.kind === 'pdf' ? (
                    <button className="text-btn" onClick={() => openSource(source)}>
                      {source.title}
                      {source.page ? `, página ${source.page}` : ''}
                    </button>
                  ) : (
                    <span>{source.title}</span>
                  )}
                  <small>
                    {[
                      source.sei_number && `SEI nº ${source.sei_number}`,
                      source.date,
                      showProcesses && source.process_number,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </small>
                </div>
                <q>{source.excerpt}</q>
              </li>
            ))}
          </ol>
          {actor.group !== 'unidades' && actor.documents > 0 && (
            <p>
              {actor.source_count > actor.sources.length &&
                `Mostrando ${actor.sources.length} de ${actor.source_count} fontes. `}
              <button className="text-btn" onClick={() => searchName(actor.name)}>
                Pesquisar este nome em todos os textos
              </button>
            </p>
          )}
        </div>
      )}
    </li>
  );
}
