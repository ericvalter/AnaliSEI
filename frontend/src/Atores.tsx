import { useEffect, useState, type FormEvent } from 'react';
import {
  ChevronDown,
  ChevronRight,
  CircleAlert,
  LoaderCircle,
  Search,
  Users,
  X,
} from 'lucide-react';
import { api, json, type Process } from './api';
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
  role_label: string;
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
interface Review {
  id: string;
  status: 'confirmed' | 'corrected' | 'discarded' | 'joined';
  name: string;
  kind: string;
  role: string;
  position: string;
}
interface Role {
  key: string;
  label: string;
  group: Group;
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
  keys: string[];
  found: { name: string; kind: Kind; names: string[] };
  joined: { id: string; name: string }[];
  review: Review | null;
}
type Save = (actor: Actor, body: Record<string, string>) => Promise<boolean>;
interface ActorsResult {
  actors: Actor[];
  roles: Role[];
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
  const [showDiscarded, setShowDiscarded] = useState(false);
  const [saveError, setSaveError] = useState('');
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

  // Recarrega sem apagar a lista, para não perder o lugar na tela.
  const change = async (request: () => Promise<unknown>) => {
    setSaveError('');
    const processId = state.processId;
    try {
      await request();
      const data = await api<ActorsResult>(
        `${base}/atores?process_id=${encodeURIComponent(processId)}`,
      );
      setResult(data);
      return true;
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : 'Não foi possível guardar a correção.');
      return false;
    }
  };
  const save: Save = (actor, body) =>
    change(() => api(`${base}/atores/revisao`, json('PUT', { keys: actor.keys, ...body })));
  const undo = (id: string) =>
    change(() => api(`${base}/atores/revisao/${id}`, { method: 'DELETE' }));

  const words = plain(state.q).split(/\s+/).filter(Boolean);
  const matching = (result?.actors || []).filter((actor) => {
    if (state.kind && actor.kind !== state.kind) return false;
    const text = plain(
      [actor.name, ...actor.aliases, ...actor.cnpjs, ...actor.positions].join(' ') +
        ' ' +
        actor.roles.map((r) => r.label).join(' '),
    );
    return words.every((word) => text.includes(word));
  });
  const shown = matching.filter((a) => a.review?.status !== 'discarded');
  const discarded = matching.filter((a) => a.review?.status === 'discarded');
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
      {saveError && (
        <p className="error" role="alert">
          {saveError}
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
          {shown.length === 0 && discarded.length === 0 && (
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
                  roles={result!.roles}
                  others={result!.actors.filter(
                    (a) => a.key !== actor.key && a.review?.status !== 'discarded',
                  )}
                  save={save}
                  undo={undo}
                  openSource={(source) =>
                    source.kind === 'pdf'
                      ? openPdf(source.source_id!, source.page || 1)
                      : setReader({ source, words: actor.found.names })
                  }
                />
              ))}
            </ul>
          </section>
        );
      })}
      {discarded.length > 0 && (
        <section className="actors-group" aria-label="Descartados">
          <button
            className="text-btn"
            aria-expanded={showDiscarded}
            onClick={() => setShowDiscarded(!showDiscarded)}
          >
            {showDiscarded ? 'Ocultar descartados' : `Ver descartados (${discarded.length})`}
          </button>
          {showDiscarded && (
            <ul>
              {discarded.map((actor) => (
                <li className="actor actor-discarded" key={actor.key}>
                  <span>{actor.name}</span>
                  <button className="text-btn" onClick={() => undo(actor.review!.id)}>
                    Restaurar
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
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
  roles,
  others,
  save,
  undo,
}: {
  actor: Actor;
  open: boolean;
  toggle: () => void;
  showProcesses: boolean;
  openSource: (source: ActorSource) => void;
  searchName: (name: string) => void;
  roles: Role[];
  others: Actor[];
  save: Save;
  undo: (id: string) => Promise<boolean>;
}) {
  const [mode, setMode] = useState<'' | 'edit' | 'join'>('');
  const [busy, setBusy] = useState(false);
  const run = async (action: () => Promise<boolean>) => {
    setBusy(true);
    if (await action()) setMode('');
    setBusy(false);
  };
  const review = actor.review;
  const details = [
    actor.positions[0],
    actor.cnpjs.length ? `CNPJ ${actor.cnpjs.join(', ')}` : '',
    showProcesses && actor.processes.length > 1 ? `${actor.processes.length} processos` : '',
  ].filter(Boolean);
  return (
    <li className="actor">
      <button className="actor-row" aria-expanded={open} onClick={toggle}>
        {open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
        <span className="actor-name">
          <strong>
            {actor.name}
            {review && review.status !== 'joined' && (
              <span className="actor-reviewed">
                {review.status === 'confirmed' ? 'Confirmado' : 'Corrigido por você'}
              </span>
            )}
          </strong>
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
          <div className="actor-actions">
            {!review && (
              <button
                className="text-btn"
                disabled={busy}
                onClick={() => run(() => save(actor, { status: 'confirmed' }))}
              >
                Confirmar
              </button>
            )}
            <button className="text-btn" onClick={() => setMode(mode === 'edit' ? '' : 'edit')}>
              Corrigir
            </button>
            <button
              className="text-btn"
              disabled={!others.length}
              onClick={() => setMode(mode === 'join' ? '' : 'join')}
            >
              Juntar com outro
            </button>
            <button
              className="text-btn"
              disabled={busy}
              onClick={() => run(() => save(actor, { status: 'discarded' }))}
            >
              Descartar
            </button>
            {review && (
              <button
                className="text-btn"
                disabled={busy}
                onClick={() => run(() => undo(review.id))}
              >
                {review.status === 'confirmed' ? 'Desfazer confirmação' : 'Desfazer correção'}
              </button>
            )}
          </div>
          {mode === 'edit' && (
            <EditActor
              actor={actor}
              roles={roles}
              busy={busy}
              cancel={() => setMode('')}
              save={(body) => run(() => save(actor, body))}
            />
          )}
          {mode === 'join' && (
            <JoinActor
              actor={actor}
              others={others}
              busy={busy}
              cancel={() => setMode('')}
              save={(body) => run(() => save(actor, body))}
            />
          )}
          {review?.status === 'corrected' && (
            <p>
              Identificado originalmente como {actor.found.name} ({KINDS[actor.found.kind]}).
            </p>
          )}
          {actor.joined.map((other) => (
            <p key={other.id}>
              Você juntou {other.name} a este ator.{' '}
              <button
                className="text-btn"
                disabled={busy}
                onClick={() => run(() => undo(other.id))}
              >
                Separar
              </button>
            </p>
          ))}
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
                  <span className="actor-role">{source.role_label}</span>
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
              <button className="text-btn" onClick={() => searchName(actor.found.name)}>
                Pesquisar este nome em todos os textos
              </button>
            </p>
          )}
        </div>
      )}
    </li>
  );
}

function EditActor({
  actor,
  roles,
  busy,
  cancel,
  save,
}: {
  actor: Actor;
  roles: Role[];
  busy: boolean;
  cancel: () => void;
  save: (body: Record<string, string>) => void;
}) {
  const review = actor.review;
  const [name, setName] = useState(actor.name);
  const [kind, setKind] = useState<string>(actor.kind);
  const [role, setRole] = useState(review?.role || '');
  const [position, setPosition] = useState(actor.positions[0] || '');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // Guarda só o que difere do identificado, para o restante acompanhar novas leituras.
    save({
      status: 'corrected',
      name: name.trim() === actor.found.name ? '' : name.trim(),
      kind: kind === actor.found.kind ? '' : kind,
      role,
      position:
        position.trim() === (actor.positions[0] || '') ? review?.position || '' : position.trim(),
    });
  };
  return (
    <form className="actor-form" aria-label={`Corrigir ${actor.name}`} onSubmit={submit}>
      <label>
        Nome
        <input required maxLength={250} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        O que é
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          {Object.entries(KINDS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Papel
        <select value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="">Manter os papéis identificados</option>
          {GROUPS.map(([group, title]) => (
            <optgroup key={group} label={title}>
              {roles
                .filter((r) => r.group === group)
                .map((r) => (
                  <option key={r.key} value={r.key}>
                    {r.label}
                  </option>
                ))}
            </optgroup>
          ))}
        </select>
      </label>
      <label>
        Cargo ou descrição
        <input maxLength={250} value={position} onChange={(e) => setPosition(e.target.value)} />
      </label>
      <p>A correção vale para todos os processos desta análise e é mantida nas atualizações.</p>
      <div>
        <button className="primary" disabled={busy || !name.trim()}>
          Salvar correção
        </button>
        <button type="button" className="secondary" onClick={cancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

function JoinActor({
  actor,
  others,
  busy,
  cancel,
  save,
}: {
  actor: Actor;
  others: Actor[];
  busy: boolean;
  cancel: () => void;
  save: (body: Record<string, string>) => void;
}) {
  const [target, setTarget] = useState('');
  const options = [...others].sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'));
  const chosen = others.find((a) => a.key === target);
  return (
    <form
      className="actor-form"
      aria-label={`Juntar ${actor.name}`}
      onSubmit={(event) => {
        event.preventDefault();
        if (chosen) save({ status: 'joined', target: chosen.key, name: chosen.name });
      }}
    >
      <label>
        {actor.name} é o mesmo que
        <select required value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">Escolha o ator</option>
          {options.map((a) => (
            <option key={a.key} value={a.key}>
              {a.name} ({KINDS[a.kind]})
            </option>
          ))}
        </select>
      </label>
      <p>Os documentos dos dois passam a aparecer no ator escolhido. Você pode separar depois.</p>
      <div>
        <button className="primary" disabled={busy || !chosen}>
          Juntar
        </button>
        <button type="button" className="secondary" onClick={cancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
