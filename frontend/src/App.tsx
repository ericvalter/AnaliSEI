import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import {
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  FileSearch,
  FileText,
  FolderOpen,
  Layers3,
  LayoutDashboard,
  LoaderCircle,
  ListTree,
  Plus,
  Search,
  Tags,
  TextSearch as TextSearchIcon,
  ShieldCheck,
  Split,
  Trash2,
  UploadCloud,
  Users,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import {
  api,
  json,
  statusName,
  type Analysis,
  type Document,
  type ImportItem,
  type Note,
  type Page,
  type Process,
  type ProcessPace,
  type Segment,
  type Source,
} from './api';
import { Assuntos, type ProcessSubject } from './Assuntos';
import { Atores, emptyAtores, type AtoresState, type ProcessSummary } from './Atores';
import { DiskUsage } from './DiskUsage';
import { PdfReader } from './PdfReader';
import { SeiInventory } from './SeiInventory';
import { TextSearch, emptyTextSearch, type TextSearchState } from './TextSearch';
import {
  ProcessOrderBar,
  ProcessPaceCells,
  sortProcesses,
  type Paces,
  type ProcessOrder,
} from './ProcessOrder';
import { TramitacaoDialog } from './Tramitacao';

type View = 'documents' | 'processes' | 'coverage' | 'sei' | 'search' | 'actors' | 'subjects';
type ModalName = 'analysis' | 'process' | 'import' | null;
const date = (value: number) => new Date(value * 1000).toLocaleDateString('pt-BR');
const bytes = (value: number) =>
  `${(value / 1024 / 1024).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} MB`;
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'Não foi possível concluir a operação.';

function confirmDeletePdf(filename: string) {
  return window.confirm(
    `Excluir "${filename}" desta análise?\n\n` +
      'A leitura em andamento será interrompida. As páginas extraídas, a separação de documentos e as observações deste PDF serão removidas desta análise.\n\n' +
      'Outras análises não serão alteradas. Depois você poderá importar o PDF novamente.',
  );
}

function Modal({
  title,
  caption,
  close,
  children,
}: {
  title: string;
  caption: string;
  close: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
    return () => {
      dialog.current?.close();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
    >
      <div className="modal-header">
        <div>
          <span className="eyebrow">AnaliSEI</span>
          <h2>{title}</h2>
          <p>{caption}</p>
        </div>
        <button className="icon-btn" aria-label="Fechar janela" onClick={close}>
          <X size={20} />
        </button>
      </div>
      {children}
    </dialog>
  );
}

function Status({ source }: { source: Source }) {
  return (
    <span className={`status ${source.job.status}`}>
      <span />
      {statusName[source.job.status] || source.job.status}
    </span>
  );
}

export default function App() {
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [analysisId, setAnalysisId] = useState('');
  const activeId = useRef(analysisId);
  activeId.current = analysisId;
  const [processes, setProcesses] = useState<Process[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [total, setTotal] = useState(0);
  const [view, setView] = useState<View>('documents');
  const [seiProcess, setSeiProcess] = useState('');
  const [tramitacao, setTramitacao] = useState('');
  const [order, setOrder] = useState<ProcessOrder>('number');
  const [paces, setPaces] = useState<Paces>({});
  const [modal, setModal] = useState<ModalName>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [listLoading, setListLoading] = useState(false);
  const [q, setQ] = useState('');
  const [query, setQuery] = useState('');
  const [processFilter, setProcessFilter] = useState('');
  const [offset, setOffset] = useState(0);
  const [tick, setTick] = useState(0);
  const [selected, setSelected] = useState('');
  const [deleting, setDeleting] = useState('');
  const [page, setPage] = useState(1);
  const [subjects, setSubjects] = useState<ProcessSubject[] | null>(null);
  const [subjectProcess, setSubjectProcess] = useState('');
  const [actors, setActors] = useState<AtoresState>(emptyAtores);
  const [actorRows, setActorRows] = useState<ProcessSummary[] | null>(null);
  const [textSearch, setTextSearch] = useState<TextSearchState>(emptyTextSearch);
  const current = analyses.find((a) => a.id === analysisId);
  const selectedSource = sources.find((s) => s.id === selected);
  const base = `/analyses/${analysisId}`;

  // Uma resposta atrasada de outra análise não pode aparecer nesta.
  const keepActorRows = useCallback(
    (rows: ProcessSummary[]) => {
      if (activeId.current === analysisId) setActorRows(rows);
    },
    [analysisId],
  );

  useEffect(() => {
    let active = true;
    api<Analysis[]>('/analyses')
      .then((rows) => {
        if (!active) return;
        setAnalyses(rows);
        setAnalysisId(rows[0]?.id || '');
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
  }, []);

  const refresh = useCallback(async (id = activeId.current) => {
    if (!id) return;
    const [p, s] = await Promise.all([
      api<Process[]>(`/analyses/${id}/processes`),
      api<Source[]>(`/analyses/${id}/sources`),
    ]);
    if (activeId.current !== id) return;
    setProcesses(p);
    setSources(s);
    setTick((t) => t + 1);
  }, []);

  useEffect(() => {
    setProcesses([]);
    setPaces({});
    setSources([]);
    setDocuments([]);
    setSelected('');
    setQ('');
    setQuery('');
    setProcessFilter('');
    setOffset(0);
    setTextSearch(emptyTextSearch);
    setActors(emptyAtores);
    setActorRows(null);
    setSubjects(null);
    setSubjectProcess('');
    setView('documents');
    setError('');
    refresh(analysisId).catch((e) => {
      if (activeId.current === analysisId) setError(errorText(e));
    });
  }, [analysisId, refresh]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQuery(q);
      setOffset(0);
    }, 280);
    return () => window.clearTimeout(timer);
  }, [q]);

  useEffect(() => {
    if (!analysisId) return;
    let active = true;
    setListLoading(true);
    const params = new URLSearchParams({
      q: query,
      process_id: processFilter,
      offset: String(offset),
      limit: '30',
    });
    api<{ items: Document[]; total: number }>(`${base}/documents?${params}`)
      .then((result) => {
        if (active) {
          setDocuments(result.items);
          setTotal(result.total);
        }
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      })
      .finally(() => {
        if (active) setListLoading(false);
      });
    return () => {
      active = false;
    };
  }, [analysisId, base, query, processFilter, offset, tick]);

  useEffect(() => {
    if (!analysisId || view !== 'processes') return;
    let active = true;
    api<ProcessPace[]>(`${base}/tramitacao`)
      .then((rows) => {
        if (active) setPaces(Object.fromEntries(rows.map((row) => [row.process_id, row])));
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      });
    return () => {
      active = false;
    };
  }, [analysisId, base, view]);

  useEffect(() => {
    if (!analysisId || (view !== 'processes' && view !== 'subjects')) return;
    let active = true;
    api<ProcessSubject[]>(`${base}/assuntos`)
      .then((rows) => {
        if (active) setSubjects(rows);
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      });
    return () => {
      active = false;
    };
  }, [analysisId, base, view, processes.length]);

  const pending = sources.some((s) => ['queued', 'running'].includes(s.job.status));
  useEffect(() => {
    if (!pending) return;
    const id = analysisId;
    const timer = window.setInterval(() => {
      refresh(id).catch((e) => {
        if (activeId.current === id) setError(errorText(e));
      });
    }, 2000);
    return () => window.clearInterval(timer);
  }, [analysisId, pending, refresh]);

  const readable = sources.reduce((sum, s) => sum + s.job.readable_pages, 0);
  const receivedPages = sources.reduce((sum, s) => sum + s.page_count, 0);
  const trouble = sources.filter((s) => ['partial', 'failed'].includes(s.job.status)).length;
  const open = (source: Source, number = 1) => {
    setSelected(source.id);
    setPage(number);
  };

  async function deletePdf(source: Source) {
    if (!confirmDeletePdf(source.filename)) return;
    const id = analysisId;
    setDeleting(source.id);
    setError('');
    try {
      await api(`${base}/sources/${source.id}`, { method: 'DELETE' });
      if (activeId.current !== id) return;
      setSources((rows) => rows.filter((s) => s.id !== source.id));
      setSelected((value) => (value === source.id ? '' : value));
      setOffset(0);
      await refresh(id);
    } catch (e) {
      if (activeId.current === id) setError(errorText(e));
    } finally {
      setDeleting('');
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a
          className="brand"
          href="#"
          onClick={(event) => {
            event.preventDefault();
            setSelected('');
          }}
        >
          <span className="brand-icon">
            <Layers3 size={23} />
          </span>
          <span>
            Anali<span className="brand-light">SEI</span>
            <small>PROCESSOS EM PERSPECTIVA</small>
          </span>
        </a>
        <div className="workspace-label">
          ÁREA DE ANÁLISE{' '}
          <button
            className="icon-btn"
            aria-label="Nova área de análise"
            onClick={() => setModal('analysis')}
          >
            <Plus size={16} />
          </button>
        </div>
        <div className="workspace-select">
          <FolderOpen size={18} />
          <select
            aria-label="Área de análise"
            value={analysisId}
            onChange={(e) => setAnalysisId(e.target.value)}
          >
            {!analyses.length && <option value="">Crie sua primeira análise</option>}
            {analyses.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>
        <nav aria-label="Navegação principal">
          <button
            className={view === 'documents' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('documents');
              setSelected('');
            }}
          >
            <FileSearch size={19} />
            Documentos<span>{total}</span>
          </button>
          <button
            className={view === 'processes' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('processes');
              setSelected('');
            }}
          >
            <FolderOpen size={19} />
            Processos<span>{processes.length}</span>
          </button>
          <button
            className={view === 'subjects' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('subjects');
              setSelected('');
            }}
          >
            <Tags size={19} />
            Assuntos
          </button>
          <button
            className={view === 'actors' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('actors');
              setSelected('');
            }}
          >
            <Users size={19} />
            Atores e partes
          </button>
          <button
            className={view === 'search' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('search');
              setSelected('');
            }}
          >
            <TextSearchIcon size={19} />
            Pesquisa nos textos
          </button>
          <button
            className={view === 'sei' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('sei');
              setSeiProcess('');
              setSelected('');
            }}
          >
            <ListTree size={19} />
            Inventário SEI
          </button>
          <button
            className={view === 'coverage' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('coverage');
              setSelected('');
            }}
          >
            <LayoutDashboard size={19} />
            Importações e cobertura{trouble > 0 && <i className="nav-dot" />}
          </button>
        </nav>
        <div className="sidebar-next">
          <span className="eyebrow">PRÓXIMAS ETAPAS</span>
          <p>A análise assistida será integrada ao seu acervo.</p>
          <span className="version-tag">Em desenvolvimento</span>
        </div>
        <DiskUsage />
        <div className="sidebar-bottom">
          <span className="local-dot" />
          <div>
            Ambiente local<small>Catálogo e inventário · v0.2</small>
          </div>
          <ShieldCheck size={19} />
        </div>
      </aside>

      <main>
        <header className="topbar">
          <div>
            <span className="breadcrumb">Áreas de análise</span>
            <ChevronRight size={14} />
            <strong>{current?.name || 'Comece uma análise'}</strong>
          </div>
          <span className="pilot">PILOTO LOCAL</span>
        </header>
        {error && (
          <div role="alert" className="error banner">
            <CircleAlert size={18} />
            <span>{error}</span>
            <button
              className="icon-btn"
              aria-label="Dispensar mensagem"
              onClick={() => setError('')}
            >
              <X size={16} />
            </button>
          </div>
        )}
        {loading ? (
          <div className="empty">
            <LoaderCircle className="spin" />
            <h2>Carregando suas análises…</h2>
          </div>
        ) : !current ? (
          <div className="welcome">
            <span className="large-icon">
              <Layers3 size={32} />
            </span>
            <span className="eyebrow">UM NOVO OLHAR SOBRE OS PROCESSOS</span>
            <h1>
              Conecte documentos.
              <br />
              Encontre o que importa.
            </h1>
            <p>
              Reúna os processos de um trabalho em uma área de análise. Pesquise o conjunto e
              confira cada informação no documento original.
            </p>
            <button className="primary" onClick={() => setModal('analysis')}>
              <Plus size={18} />
              Criar primeira análise
            </button>
            <div className="welcome-features">
              <span>
                <UploadCloud size={18} />
                Importação de PDFs
              </span>
              <span>
                <Search size={18} />
                Busca entre processos
              </span>
              <span>
                <BookOpen size={18} />
                Fontes verificáveis
              </span>
            </div>
          </div>
        ) : selectedSource ? (
          <Reader
            key={`${analysisId}-${selected}`}
            source={selectedSource}
            base={base}
            page={page}
            setPage={setPage}
            processes={processes}
            back={() => setSelected('')}
            updated={() => refresh()}
          />
        ) : (
          <div className="content">
            <div className="page-heading">
              <div>
                <span className="eyebrow">
                  {view === 'documents'
                    ? 'SEU ACERVO, CONECTADO'
                    : view === 'processes'
                      ? 'CONTEXTO DO TRABALHO'
                      : view === 'sei'
                        ? 'PRIMEIRO A LISTAGEM, DEPOIS A LEITURA'
                        : view === 'search'
                          ? 'O CONTEÚDO, NÃO SÓ OS TÍTULOS'
                          : view === 'actors'
                            ? 'QUEM É QUEM EM CADA PROCESSO'
                            : view === 'subjects'
                              ? 'DO QUE CADA PROCESSO TRATA'
                              : 'TRANSPARÊNCIA DA LEITURA'}
                </span>
                <h1>
                  {view === 'documents'
                    ? 'Documentos'
                    : view === 'processes'
                      ? 'Processos da análise'
                      : view === 'sei'
                        ? 'Inventário SEI'
                        : view === 'search'
                          ? 'Pesquisa nos textos'
                          : view === 'actors'
                            ? 'Atores e partes interessadas'
                            : view === 'subjects'
                              ? 'Assunto principal'
                              : 'Importações e cobertura'}
                </h1>
                <p>
                  {view === 'documents'
                    ? 'Explore os documentos de todos os processos em um só lugar.'
                    : view === 'processes'
                      ? 'Organize os processos que fazem parte deste trabalho.'
                      : view === 'sei'
                        ? 'Liste os documentos da Anatel; os textos ficam guardados para consulta offline.'
                        : view === 'search'
                          ? 'Encontre palavras e frases dentro dos PDFs e dos textos SEI já lidos.'
                          : view === 'actors'
                            ? 'Veja, em cada processo, quem são as partes interessadas e o que elas são.'
                            : view === 'subjects'
                              ? 'Veja o assunto ou a demanda principal de cada processo, com os documentos que a indicam.'
                              : 'Acompanhe exatamente quais arquivos e páginas foram lidos.'}
                </p>
              </div>
              <button
                className="primary"
                onClick={() =>
                  setModal(view === 'processes' || view === 'sei' ? 'process' : 'import')
                }
              >
                <Plus size={18} />
                {view === 'processes' || view === 'sei' ? 'Adicionar processo' : 'Importar PDFs'}
              </button>
            </div>
            {current.objective && (
              <p className="objective">
                <span>OBJETIVO</span>
                {current.objective}
              </p>
            )}
            {view !== 'sei' && view !== 'search' && view !== 'actors' && view !== 'subjects' && (
              <section className="stats" aria-label="Resumo da análise">
                <Stat
                  icon={<FolderOpen size={19} />}
                  label="Processos cadastrados"
                  value={processes.length}
                  sub="Vinculados a esta análise"
                />
                <Stat
                  icon={<FileText size={19} />}
                  label="Arquivos recebidos"
                  value={sources.length}
                  sub={`${receivedPages.toLocaleString('pt-BR')} páginas nos PDFs`}
                />
                <Stat
                  icon={<BookOpen size={19} />}
                  label="Páginas com texto útil"
                  value={readable}
                  sub={`${receivedPages ? Math.round((readable / receivedPages) * 100) : 0}% das páginas recebidas`}
                />
                <Stat
                  icon={<CircleAlert size={19} />}
                  label="Arquivos com pendências"
                  value={trouble}
                  sub={pending ? 'Há arquivos em processamento' : 'Confira em importações'}
                />
              </section>
            )}
            {view === 'subjects' && (
              <Assuntos
                key={analysisId}
                base={base}
                rows={subjects}
                failed={Boolean(error)}
                open={subjectProcess}
                setOpen={setSubjectProcess}
                openPdf={(sourceId, number) => {
                  const source = sources.find((s) => s.id === sourceId);
                  if (source) open(source, number);
                }}
                searchText={(text, processId) => {
                  setTextSearch({ ...emptyTextSearch, q: `"${text}"`, processId });
                  setView('search');
                }}
              />
            )}
            {view === 'actors' && (
              <Atores
                key={analysisId}
                base={base}
                processes={processes}
                result={actorRows}
                setResult={keepActorRows}
                state={actors}
                setState={setActors}
                openPdf={(sourceId, number) => {
                  const source = sources.find((s) => s.id === sourceId);
                  if (source) open(source, number);
                }}
                searchName={(name, processId) => {
                  setTextSearch({
                    ...emptyTextSearch,
                    q: `"${name}"`,
                    processId,
                  });
                  setView('search');
                }}
              />
            )}
            {view === 'search' && (
              <TextSearch
                key={analysisId}
                base={base}
                processes={processes}
                state={textSearch}
                setState={setTextSearch}
                openPdf={(sourceId, number) => {
                  const source = sources.find((s) => s.id === sourceId);
                  if (source) open(source, number);
                }}
              />
            )}
            {view === 'sei' && (
              <SeiInventory
                key={analysisId + seiProcess}
                base={base}
                initialProcessId={seiProcess}
                processes={processes}
                addProcess={() => setModal('process')}
                reloadProcesses={() => refresh()}
                openPdf={(sourceId, number) => {
                  const source = sources.find((s) => s.id === sourceId);
                  if (source) open(source, number);
                }}
              />
            )}
            {view === 'documents' && (
              <>
                <div className="catalogue-toolbar">
                  <label className="search-field">
                    <Search size={18} />
                    <input
                      aria-label="Buscar documentos"
                      placeholder="Buscar por termo, título ou número SEI…"
                      value={q}
                      onChange={(e) => setQ(e.target.value)}
                    />
                    {q && (
                      <button
                        className="icon-btn"
                        aria-label="Limpar busca"
                        onClick={() => setQ('')}
                      >
                        <X size={15} />
                      </button>
                    )}
                  </label>
                  <select
                    className="filter-select"
                    aria-label="Filtrar por processo"
                    value={processFilter}
                    onChange={(e) => {
                      setProcessFilter(e.target.value);
                      setOffset(0);
                    }}
                  >
                    <option value="">Todos os processos</option>
                    {processes.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.number}
                      </option>
                    ))}
                  </select>
                </div>
                <section className="catalogue">
                  <div className="section-bar">
                    <span>
                      <strong>{total}</strong> {total === 1 ? 'documento' : 'documentos'}
                      {query && ' encontrados'}
                    </span>
                    <span>
                      {listLoading ? (
                        <LoaderCircle className="spin" size={15} />
                      ) : (
                        'Mais recentes primeiro'
                      )}
                    </span>
                  </div>
                  {!documents.length ? (
                    <Empty
                      icon={<FileSearch size={28} />}
                      title={
                        q || processFilter
                          ? 'Nenhum documento encontrado'
                          : 'Seu acervo começa aqui'
                      }
                      text={
                        q || processFilter
                          ? 'Experimente outro termo ou remova o filtro de processo.'
                          : 'Importe os PDFs dos processos para catalogar e pesquisar os documentos.'
                      }
                      action={
                        !q && !processFilter ? (
                          <button className="secondary" onClick={() => setModal('import')}>
                            <UploadCloud size={17} />
                            Importar primeiros PDFs
                          </button>
                        ) : undefined
                      }
                    />
                  ) : (
                    <>
                      <div className="table-scroll">
                        <table>
                          <thead>
                            <tr>
                              <th>DOCUMENTO</th>
                              <th>PROCESSO</th>
                              <th>PÁGINAS</th>
                              <th>LEITURA</th>
                              <th aria-label="Abrir documento" />
                            </tr>
                          </thead>
                          <tbody>
                            {documents.map((d) => (
                              <tr key={d.id}>
                                <td>
                                  <button
                                    className="document-button"
                                    onClick={() => open(d.source, d.match_page)}
                                  >
                                    <span className="file-icon">
                                      <FileText size={20} />
                                    </span>
                                    <span>
                                      <strong>{d.title}</strong>
                                      <small>
                                        {d.sei_number ? `SEI nº ${d.sei_number} · ` : ''}
                                        {d.reviewed
                                          ? 'Separação revisada'
                                          : 'Separação a conferir'}{' '}
                                        · {date(d.source.created_at)}
                                      </small>
                                      {d.snippet && <em>{d.snippet}</em>}
                                    </span>
                                  </button>
                                </td>
                                <td>
                                  <span
                                    className={d.source.process_number ? 'process-number' : 'muted'}
                                  >
                                    {d.source.process_number || 'Sem vínculo'}
                                  </span>
                                </td>
                                <td className="nowrap">
                                  {d.start_page === d.end_page
                                    ? d.start_page
                                    : `${d.start_page}–${d.end_page}`}
                                </td>
                                <td>
                                  <Status source={d.source} />
                                </td>
                                <td>
                                  <button
                                    className="icon-btn"
                                    aria-label={`Abrir ${d.title}`}
                                    onClick={() => open(d.source, d.match_page)}
                                  >
                                    <ArrowRight size={18} />
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      <div className="pagination">
                        <span>
                          {offset + 1}–{Math.min(offset + documents.length, total)} de {total}
                        </span>
                        <div>
                          <button
                            className="icon-btn"
                            aria-label="Página anterior do catálogo"
                            disabled={offset === 0}
                            onClick={() => setOffset(Math.max(0, offset - 30))}
                          >
                            <ChevronLeft size={18} />
                          </button>
                          <button
                            className="icon-btn"
                            aria-label="Próxima página do catálogo"
                            disabled={offset + 30 >= total}
                            onClick={() => setOffset(offset + 30)}
                          >
                            <ChevronRight size={18} />
                          </button>
                        </div>
                      </div>
                    </>
                  )}
                </section>
                <div className="footnote">
                  <ShieldCheck size={16} />
                  As referências abrem o original preservado. A cobertura considera somente os
                  arquivos recebidos.
                </div>
              </>
            )}
            {view === 'processes' && processes.length > 1 && (
              <ProcessOrderBar
                order={order}
                setOrder={setOrder}
                missing={processes.filter((p) => !paces[p.id]).length}
              />
            )}
            {view === 'processes' && (
              <section className="process-list">
                {processes.length ? (
                  sortProcesses(processes, paces, order).map((p) => {
                    const files = sources.filter((s) => s.process_id === p.id).length;
                    const found = subjects?.find((row) => row.id === p.id)?.main?.text;
                    return (
                      <article className="process-row" key={p.id}>
                        <strong className="process-row-number">{p.number}</strong>
                        <span className="process-row-installation">{p.installation}</span>
                        <span
                          className={
                            p.subject || found ? 'process-row-subject' : 'process-row-subject muted'
                          }
                          title={
                            p.subject || (found && `Identificado nos textos: ${found}`) || undefined
                          }
                        >
                          {p.subject || found || 'Objeto não informado'}
                        </span>
                        <ProcessPaceCells pace={paces[p.id]} order={order} />
                        <span className="process-row-files">
                          {files} {files === 1 ? 'PDF' : 'PDFs'}
                        </span>
                        <div className="process-row-actions">
                          {p.installation.trim().toLowerCase() === 'anatel' && (
                            <button
                              className="text-btn"
                              onClick={() => {
                                setSeiProcess(p.id);
                                setView('sei');
                              }}
                            >
                              Ver textos <ArrowRight size={13} />
                            </button>
                          )}
                          {p.installation.trim().toLowerCase() === 'anatel' && (
                            <button className="text-btn" onClick={() => setTramitacao(p.id)}>
                              Tramitação <ArrowRight size={13} />
                            </button>
                          )}
                          <button
                            className="text-btn"
                            onClick={() => {
                              setSubjectProcess(p.id);
                              setView('subjects');
                            }}
                          >
                            Assunto <ArrowRight size={13} />
                          </button>
                          <button
                            className="text-btn"
                            onClick={() => {
                              setActors({ ...emptyAtores, filter: p.id, processId: p.id });
                              setView('actors');
                            }}
                          >
                            Atores <ArrowRight size={13} />
                          </button>
                          <button
                            className="text-btn"
                            onClick={() => {
                              setProcessFilter(p.id);
                              setOffset(0);
                              setView('documents');
                            }}
                          >
                            Ver PDFs <ArrowRight size={13} />
                          </button>
                        </div>
                      </article>
                    );
                  })
                ) : (
                  <Empty
                    icon={<FolderOpen size={28} />}
                    title="Reúna os processos do seu trabalho"
                    text="Cadastre o número e o objeto de cada processo. Ao importar um PDF, escolha a qual processo ele pertence."
                    action={
                      <button className="secondary" onClick={() => setModal('process')}>
                        <Plus size={17} />
                        Cadastrar processo
                      </button>
                    }
                  />
                )}
              </section>
            )}
            {view === 'coverage' && (
              <>
                <div className="info">
                  <CircleAlert size={18} />
                  <span>
                    A íntegra do processo não é presumida. Os números abaixo descrevem apenas os
                    PDFs que você importou.
                  </span>
                </div>
                <section className="coverage-list">
                  {sources.length ? (
                    sources.map((s) => (
                      <article className="coverage-card" key={s.id}>
                        <div className="coverage-title">
                          <span className="file-icon">
                            <FileText size={20} />
                          </span>
                          <div>
                            <button className="text-btn file-title" onClick={() => open(s)}>
                              {s.filename}
                            </button>
                            <small>
                              {s.process_number || 'Sem vínculo com processo'} ·{' '}
                              {bytes(s.byte_count)}
                            </small>
                          </div>
                          <Status source={s} />
                        </div>
                        <progress max={s.page_count} value={s.job.processed_pages} />
                        <div className="coverage-footer">
                          <span>
                            {s.job.readable_pages} com texto útil · {s.job.processed_pages}/
                            {s.page_count} processadas
                          </span>
                          <div className="source-actions">
                            <button
                              className="text-btn"
                              disabled={
                                Boolean(deleting) || ['queued', 'running'].includes(s.job.status)
                              }
                              onClick={async () => {
                                try {
                                  await api(`${base}/sources/${s.id}/retry`, { method: 'POST' });
                                  await refresh();
                                } catch (e) {
                                  setError(errorText(e));
                                }
                              }}
                            >
                              Tentar leitura novamente
                            </button>
                            <button
                              type="button"
                              className="text-btn danger"
                              disabled={Boolean(deleting)}
                              onClick={() => deletePdf(s)}
                            >
                              {deleting === s.id ? (
                                <LoaderCircle className="spin" size={15} />
                              ) : (
                                <Trash2 size={15} />
                              )}
                              {deleting === s.id ? 'Excluindo…' : 'Excluir PDF'}
                            </button>
                          </div>
                        </div>
                        <p>{s.job.message}</p>
                      </article>
                    ))
                  ) : (
                    <Empty
                      icon={<UploadCloud size={28} />}
                      title="Nenhuma importação ainda"
                      text="Os resultados da leitura aparecerão aqui depois de importar seus PDFs."
                    />
                  )}
                </section>
              </>
            )}
          </div>
        )}
      </main>

      {tramitacao && (
        <TramitacaoDialog base={base} processId={tramitacao} close={() => setTramitacao('')} />
      )}
      {modal === 'analysis' && (
        <AnalysisModal
          close={() => setModal(null)}
          created={(a) => {
            setAnalyses((rows) => [a, ...rows]);
            setAnalysisId(a.id);
            setModal(null);
          }}
        />
      )}
      {modal === 'process' && (
        <ProcessModal
          base={base}
          close={() => setModal(null)}
          created={async () => {
            await refresh();
            setModal(null);
          }}
        />
      )}
      {modal === 'import' && (
        <ImportModal
          base={base}
          processes={processes}
          close={() => setModal(null)}
          imported={refresh}
        />
      )}
    </div>
  );
}

function Stat({
  icon,
  label,
  value,
  sub,
}: {
  icon: ReactNode;
  label: string;
  value: number;
  sub: string;
}) {
  return (
    <article className="stat">
      <div>
        <span>{label}</span>
        {icon}
      </div>
      <strong>{value.toLocaleString('pt-BR')}</strong>
      <small>{sub}</small>
    </article>
  );
}

function Empty({
  icon,
  title,
  text,
  action,
}: {
  icon: ReactNode;
  title: string;
  text: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <span className="large-icon">{icon}</span>
      <h2>{title}</h2>
      <p>{text}</p>
      {action}
    </div>
  );
}

function AnalysisModal({ close, created }: { close: () => void; created: (a: Analysis) => void }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError('');
    try {
      created(
        await api<Analysis>(
          '/analyses',
          json('POST', { name: form.get('name'), objective: form.get('objective') }),
        ),
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Nova área de análise"
      caption="Um espaço para reunir os processos de um mesmo trabalho."
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <label>
          Nome da análise
          <input
            autoFocus
            name="name"
            required
            maxLength={160}
            placeholder="Ex.: Contratação de conectividade escolar"
          />
        </label>
        <label>
          Objetivo <span className="muted">(opcional)</span>
          <textarea
            name="objective"
            maxLength={5000}
            rows={3}
            placeholder="O que você pretende examinar neste conjunto de processos?"
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-footer">
          <button type="button" className="secondary" onClick={close} disabled={busy}>
            Cancelar
          </button>
          <button className="primary" disabled={busy}>
            {busy ? <LoaderCircle className="spin" size={17} /> : <Plus size={17} />}Criar análise
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ProcessModal({
  base,
  close,
  created,
}: {
  base: string;
  close: () => void;
  created: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError('');
    try {
      await api(`${base}/processes`, json('POST', Object.fromEntries(f.entries())));
      await created();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Adicionar processo"
      caption="Cadastre a identificação para organizar os PDFs importados."
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <label>
          Órgão ou instalação SEI
          <input name="installation" defaultValue="Anatel" required maxLength={120} />
        </label>
        <label>
          Número do processo
          <input name="number" required maxLength={30} placeholder="53500.000000/2026-00" />
        </label>
        <label>
          Objeto <span className="muted">(opcional)</span>
          <input name="subject" maxLength={240} placeholder="Descreva o objeto do processo" />
        </label>
        <div className="info">
          <CircleAlert size={17} />
          <span>
            Depois do cadastro, use Inventário SEI para consultar a listagem pública da Anatel. Os
            documentos são abertos somente quando você solicitar.
          </span>
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-footer">
          <button type="button" className="secondary" disabled={busy} onClick={close}>
            Cancelar
          </button>
          <button className="primary" disabled={busy}>
            {busy && <LoaderCircle className="spin" size={17} />}Cadastrar processo
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ImportModal({
  base,
  processes,
  close,
  imported,
}: {
  base: string;
  processes: Process[];
  close: () => void;
  imported: () => Promise<void>;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [processId, setProcessId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [items, setItems] = useState<ImportItem[]>([]);
  async function deletePrevious(item: ImportItem) {
    if (!item.source_id || !confirmDeletePdf(item.filename)) return;
    setBusy(true);
    setError('');
    try {
      await api(`${base}/sources/${item.source_id}`, { method: 'DELETE' });
      setItems((rows) =>
        rows.map((row) =>
          row.source_id === item.source_id
            ? {
                ...row,
                status: 'deleted',
                message: 'PDF antigo excluído. Selecione o arquivo para importar novamente.',
              }
            : row,
        ),
      );
      await imported();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!files.length) return;
    setBusy(true);
    setError('');
    const body = new FormData();
    files.forEach((f) => body.append('files', f));
    body.append('process_id', processId);
    try {
      const result = await api<{ items: ImportItem[] }>(`${base}/imports`, {
        method: 'POST',
        body,
      });
      setItems(result.items);
      setFiles([]);
      await imported();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Importar PDFs"
      caption="Adicione um ou vários arquivos. Os originais serão preservados."
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <label>
          Vincular ao processo
          <select value={processId} onChange={(e) => setProcessId(e.target.value)} disabled={busy}>
            <option value="">Definir depois</option>
            {processes.map((p) => (
              <option key={p.id} value={p.id}>
                {p.number} · {p.installation}
              </option>
            ))}
          </select>
        </label>
        <label
          className={`dropzone ${busy ? 'disabled' : ''}`}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (!busy) {
              setFiles(Array.from(e.dataTransfer.files));
              setItems([]);
            }
          }}
        >
          <UploadCloud size={30} />
          <strong>Selecione ou arraste os PDFs</strong>
          <span>Até 20 arquivos por lote · 50 MB e 1.000 páginas por arquivo</span>
          <input
            aria-label="Selecionar arquivos PDF"
            type="file"
            accept="application/pdf,.pdf"
            multiple
            disabled={busy}
            onChange={(e) => {
              setFiles(Array.from(e.target.files || []));
              e.target.value = '';
              setItems([]);
            }}
          />
        </label>
        {files.length > 0 && (
          <ul className="file-list">
            {files.map((f, i) => (
              <li key={i}>
                <FileText size={16} />
                <span>{f.name}</span>
                <small>{bytes(f.size)}</small>
              </li>
            ))}
          </ul>
        )}
        {items.length > 0 && (
          <ul className="import-results" aria-live="polite">
            {items.map((item, i) => (
              <li key={i} className={item.status === 'rejected' ? 'rejected' : ''}>
                {['accepted', 'deleted'].includes(item.status) ? (
                  <Check size={17} />
                ) : (
                  <CircleAlert size={17} />
                )}
                <div>
                  <strong>{item.filename}</strong>
                  <span>
                    {item.message || 'Recebido. Acompanhe a leitura em Importações e cobertura.'}
                  </span>
                  {item.status === 'duplicate' && item.source_id && (
                    <button
                      type="button"
                      className="text-btn danger"
                      disabled={busy}
                      onClick={() => deletePrevious(item)}
                    >
                      <Trash2 size={15} />
                      Excluir PDF antigo
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-footer">
          <button className="secondary" type="button" disabled={busy} onClick={close}>
            {items.length ? 'Concluir' : 'Cancelar'}
          </button>
          <button className="primary" disabled={busy || !files.length || files.length > 20}>
            {busy ? <LoaderCircle className="spin" size={17} /> : <UploadCloud size={17} />}
            {busy
              ? 'Enviando arquivos…'
              : `Importar${files.length ? ` ${files.length} PDF${files.length > 1 ? 's' : ''}` : ''}`}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Reader({
  source,
  base,
  page,
  setPage,
  processes,
  back,
  updated,
}: {
  source: Source;
  base: string;
  page: number;
  setPage: (p: number) => void;
  processes: Process[];
  back: () => void;
  updated: () => Promise<void>;
}) {
  const [zoom, setZoom] = useState(1);
  const [tab, setTab] = useState<'notes' | 'text' | 'source'>('notes');
  const [text, setText] = useState<Page | null>(null);
  const [notes, setNotes] = useState<Note[]>([]);
  const [draft, setDraft] = useState('');
  const [notePage, setNotePage] = useState(page);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [splitting, setSplitting] = useState(false);
  const prefix = `${base}/sources/${source.id}`;
  const url = `/api/v1${prefix}/file`;
  useEffect(() => {
    let active = true;
    setText(null);
    api<Page>(`${prefix}/pages/${page}`)
      .then((p) => {
        if (active) setText(p);
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      });
    return () => {
      active = false;
    };
  }, [prefix, page, source.job.processed_pages]);
  useEffect(() => {
    let active = true;
    api<Note[]>(`${prefix}/notes`)
      .then((rows) => {
        if (active) setNotes(rows);
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      });
    return () => {
      active = false;
    };
  }, [prefix]);
  async function saveNote(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const note = await api<Note>(
        `${prefix}/notes`,
        json('POST', { page: notePage, body: draft }),
      );
      setNotes((rows) => [note, ...rows]);
      setDraft('');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="reader">
      <div className="reader-heading">
        <button className="text-btn" onClick={back}>
          <ArrowLeft size={17} />
          Voltar ao catálogo
        </button>
        <div>
          <h2>{source.filename}</h2>
          <span>
            {source.process_number || 'Processo ainda não vinculado'} · <Status source={source} />
          </span>
        </div>
        <button className="secondary" onClick={() => setSplitting(true)}>
          <Split size={16} />
          Separar documentos
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="reader-layout">
        <section className="viewer">
          <div className="viewer-tools">
            <div>
              <button
                className="icon-btn"
                aria-label="Página anterior"
                disabled={page === 1}
                onClick={() => setPage(page - 1)}
              >
                <ChevronLeft size={19} />
              </button>
              <label className="page-control">
                <input
                  aria-label="Página do PDF"
                  type="number"
                  min={1}
                  max={source.page_count}
                  value={page}
                  onChange={(e) => {
                    const n = Number(e.target.value);
                    if (n >= 1 && n <= source.page_count) setPage(n);
                  }}
                />
                <span>/ {source.page_count}</span>
              </label>
              <button
                className="icon-btn"
                aria-label="Próxima página"
                disabled={page === source.page_count}
                onClick={() => setPage(page + 1)}
              >
                <ChevronRight size={19} />
              </button>
            </div>
            <div>
              <button
                className="icon-btn"
                aria-label="Diminuir zoom"
                disabled={zoom <= 0.6}
                onClick={() => setZoom((z) => z - 0.2)}
              >
                <ZoomOut size={18} />
              </button>
              <span>{Math.round(zoom * 100)}%</span>
              <button
                className="icon-btn"
                aria-label="Aumentar zoom"
                disabled={zoom >= 2}
                onClick={() => setZoom((z) => z + 0.2)}
              >
                <ZoomIn size={18} />
              </button>
              <a
                className="icon-btn"
                href={`${url}#page=${page}`}
                target="_blank"
                rel="noreferrer"
                aria-label="Abrir original em outra aba"
              >
                <ArrowDownToLine size={18} />
              </a>
            </div>
          </div>
          <div className="pdf-stage">
            <PdfReader url={url} page={page} zoom={zoom} />
          </div>
          <footer className="viewer-footer">
            <ShieldCheck size={15} />
            Página física {page} do PDF original · arquivo preservado
          </footer>
        </section>
        <aside className="reader-panel">
          <div className="tabs" role="tablist" aria-label="Informações do documento">
            {(['notes', 'text', 'source'] as const).map((value) => (
              <button
                role="tab"
                aria-selected={tab === value}
                key={value}
                className={tab === value ? 'active' : ''}
                onClick={() => setTab(value)}
              >
                {value === 'notes' ? 'Observações' : value === 'text' ? 'Texto' : 'Origem'}
              </button>
            ))}
          </div>
          {tab === 'notes' && (
            <div className="panel-content">
              <span className="eyebrow">SUAS OBSERVAÇÕES</span>
              <p>Registre sua análise com referência à página consultada.</p>
              <form onSubmit={saveNote}>
                <label>
                  Observação sobre a página {draft ? notePage : page}
                  <textarea
                    aria-label="Observação sobre a página"
                    rows={5}
                    maxLength={10000}
                    placeholder="O que você identificou neste trecho?"
                    value={draft}
                    onChange={(e) => {
                      if (!draft) setNotePage(page);
                      setDraft(e.target.value);
                    }}
                  />
                </label>
                <button className="primary full" disabled={busy || !draft.trim()}>
                  {busy ? <LoaderCircle size={15} className="spin" /> : <Plus size={15} />}Salvar
                  observação
                </button>
              </form>
              <div className="notes-list">
                {notes.map((note) => (
                  <article className="note" key={note.id}>
                    <button className="page-link" onClick={() => setPage(note.page)}>
                      <BookOpen size={13} />
                      Página {note.page}
                    </button>
                    <p>{note.body}</p>
                    <small>{date(note.created_at)} · Registro do analista</small>
                  </article>
                ))}
              </div>
            </div>
          )}
          {tab === 'text' && (
            <div className="panel-content">
              <span className="eyebrow">PÁGINA {page}</span>
              <p>
                {text?.method === 'ocr'
                  ? 'Texto reconhecido por OCR. Confira a imagem original.'
                  : text?.method === 'text'
                    ? 'Texto extraído do PDF.'
                    : 'Texto ainda não disponível.'}
              </p>
              {text?.warning && <div className="info">{text.warning}</div>}
              <pre className="extracted-text">{text?.text || 'Sem texto para esta página.'}</pre>
            </div>
          )}
          {tab === 'source' && (
            <div className="panel-content">
              <span className="eyebrow">ORIGEM PRESERVADA</span>
              <dl>
                <dt>Entrada</dt>
                <dd>PDF fornecido pelo usuário</dd>
                <dt>Arquivo</dt>
                <dd>{source.filename}</dd>
                <dt>Recebido em</dt>
                <dd>{date(source.created_at)}</dd>
                <dt>Tamanho</dt>
                <dd>{bytes(source.byte_count)}</dd>
                <dt>Cobertura do arquivo</dt>
                <dd>
                  {source.job.readable_pages} de {source.page_count} páginas com texto útil
                </dd>
                <dt>SHA-256 do original</dt>
                <dd className="hash">{source.sha256}</dd>
              </dl>
              <label>
                Processo vinculado
                <select
                  aria-label="Alterar processo vinculado"
                  value={source.process_id || ''}
                  disabled={busy}
                  onChange={async (e) => {
                    setBusy(true);
                    try {
                      await api(
                        `${prefix}/process`,
                        json('PATCH', {
                          revision: source.revision,
                          process_id: e.target.value || null,
                        }),
                      );
                      await updated();
                    } catch (e) {
                      setError(errorText(e));
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  <option value="">Sem vínculo</option>
                  {processes.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.number}
                    </option>
                  ))}
                </select>
              </label>
              <p className="hint">Este arquivo pode representar somente parte do processo SEI.</p>
            </div>
          )}
        </aside>
      </div>
      {splitting && (
        <SegmentsModal
          prefix={prefix}
          count={source.page_count}
          close={() => setSplitting(false)}
          saved={async () => {
            await updated();
            setSplitting(false);
          }}
        />
      )}
    </div>
  );
}

function SegmentsModal({
  prefix,
  count,
  close,
  saved,
}: {
  prefix: string;
  count: number;
  close: () => void;
  saved: () => Promise<void>;
}) {
  const [rows, setRows] = useState<Segment[]>([]);
  const [suggestions, setSuggestions] = useState<Segment[]>([]);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    api<{ revision: number; documents: Segment[]; suggestions: Segment[] }>(`${prefix}/segments`)
      .then((r) => {
        if (active) {
          setRows(r.documents);
          setSuggestions(r.suggestions);
          setRevision(r.revision);
        }
      })
      .catch((e) => {
        if (active) setError(errorText(e));
      });
    return () => {
      active = false;
    };
  }, [prefix]);
  function change(index: number, key: keyof Segment, value: string) {
    setRows((current) =>
      current.map((r, i) =>
        i === index ? { ...r, [key]: key.includes('page') ? Number(value) : value } : r,
      ),
    );
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const result = await api<{ revision: number }>(
        `${prefix}/segments`,
        json('PUT', {
          revision,
          documents: rows.map(({ title, sei_number, start_page, end_page }) => ({
            title,
            sei_number,
            start_page,
            end_page,
          })),
        }),
      );
      setRevision(result.revision);
      await saved();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Separar documentos"
      caption={`Identifique os documentos contidos nas ${count} páginas deste PDF.`}
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <div className="info">
          Cubra todas as páginas, sem lacunas ou sobreposição. As observações continuam vinculadas
          ao original.
        </div>
        {suggestions.length > 0 && (
          <button type="button" className="secondary full" onClick={() => setRows(suggestions)}>
            Usar sugestão dos rodapés SEI · conferir antes de salvar
          </button>
        )}
        <div className="segment-list">
          {rows.map((row, i) => (
            <fieldset key={i}>
              <legend>Documento {i + 1}</legend>
              <label>
                Título
                <input
                  required
                  maxLength={240}
                  value={row.title}
                  onChange={(e) => change(i, 'title', e.target.value)}
                />
              </label>
              <div className="segment-grid">
                <label>
                  Número SEI
                  <input
                    value={row.sei_number}
                    maxLength={40}
                    pattern="[0-9]*"
                    onChange={(e) => change(i, 'sei_number', e.target.value)}
                  />
                </label>
                <label>
                  Primeira página
                  <input
                    required
                    type="number"
                    min={1}
                    max={count}
                    value={row.start_page}
                    onChange={(e) => change(i, 'start_page', e.target.value)}
                  />
                </label>
                <label>
                  Última página
                  <input
                    required
                    type="number"
                    min={1}
                    max={count}
                    value={row.end_page}
                    onChange={(e) => change(i, 'end_page', e.target.value)}
                  />
                </label>
              </div>
              {rows.length > 1 && (
                <button
                  type="button"
                  className="text-btn danger"
                  onClick={() => setRows((current) => current.filter((_, n) => n !== i))}
                >
                  Remover documento
                </button>
              )}
            </fieldset>
          ))}
        </div>
        <button
          type="button"
          className="secondary"
          disabled={!revision || busy}
          onClick={() =>
            setRows((current) => [
              ...current,
              {
                title: '',
                sei_number: '',
                start_page: Math.min((current.at(-1)?.end_page || 0) + 1, count),
                end_page: count,
              },
            ])
          }
        >
          <Plus size={16} />
          Adicionar documento
        </button>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-footer">
          <button className="secondary" type="button" disabled={busy} onClick={close}>
            Cancelar
          </button>
          <button className="primary" disabled={busy || !revision}>
            {busy && <LoaderCircle className="spin" size={16} />}Salvar separação
          </button>
        </div>
      </form>
    </Modal>
  );
}
