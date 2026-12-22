import { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  CircleAlert,
  LoaderCircle,
  Search,
  Tags,
  X,
} from 'lucide-react';
import { TextReader } from './SeiInventory';

interface SubjectSource {
  kind: 'sei' | 'pdf';
  origin: string;
  title: string;
  excerpt: string;
  words: string;
  process_number: string;
  date: string;
  sei_number: string;
  item_id?: string;
  content_id?: string;
  url?: string;
  source_id?: string;
  page?: number;
}
interface Subject {
  text: string;
  documents: number;
  types: { type: string; count: number }[];
  source_count: number;
  sources: SubjectSource[];
}
export interface ProcessSubject {
  id: string;
  number: string;
  subject: string;
  registered_type: string;
  main: Subject | null;
  close: boolean;
  demand: { text: string; source: SubjectSource } | null;
  others: Subject[];
  themes: { label: string; documents: number }[];
  terms: { text: string; documents: number }[];
  coverage: { sei_texts: number; sei_without_text: number; pdf_pages: number };
}

const plain = (value: string) =>
  value
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
const count = (value: number, one: string, many: string) =>
  `${value.toLocaleString('pt-BR')} ${value === 1 ? one : many}`;
const support = (subject: Subject) =>
  `${count(subject.documents, 'documento', 'documentos')}: ${subject.types
    .map((t) => `${t.type} (${t.count})`)
    .join(', ')}`;

export function Assuntos({
  base,
  rows,
  failed,
  open,
  setOpen,
  openPdf,
  searchText,
}: {
  base: string;
  rows: ProcessSubject[] | null;
  failed: boolean;
  open: string;
  setOpen: (processId: string) => void;
  openPdf: (sourceId: string, page: number) => void;
  searchText: (text: string, processId: string) => void;
}) {
  const [q, setQ] = useState('');
  const [theme, setTheme] = useState('');
  const [reader, setReader] = useState<{ source: SubjectSource; words: string[] } | null>(null);
  const openSource = (source: SubjectSource) =>
    source.kind === 'pdf'
      ? openPdf(source.source_id!, source.page || 1)
      : setReader({ source, words: [source.words] });

  if (!rows)
    return failed ? null : (
      <div className="empty">
        <LoaderCircle className="spin" size={25} />
        <p>Lendo os textos para identificar os assuntos. A primeira vez pode demorar.</p>
      </div>
    );

  const themes = [...new Set(rows.flatMap((r) => r.themes.map((t) => t.label)))].sort((a, b) =>
    a.localeCompare(b, 'pt-BR'),
  );
  const words = plain(q).split(/\s+/).filter(Boolean);
  const shown = rows.filter((row) => {
    if (theme && !row.themes.some((t) => t.label === theme)) return false;
    const text = plain(
      [
        row.number,
        row.subject,
        row.registered_type,
        row.main?.text,
        row.demand?.text,
        ...row.others.map((s) => s.text),
        ...row.themes.map((t) => t.label),
        ...row.terms.map((t) => t.text),
      ].join(' '),
    );
    return words.every((word) => text.includes(word));
  });

  return (
    <>
      <div className="catalogue-toolbar text-search-toolbar">
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label="Filtrar assuntos"
            placeholder="Assunto, tema, expressão ou número"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          {q && (
            <button className="icon-btn" aria-label="Limpar filtro" onClick={() => setQ('')}>
              <X size={15} />
            </button>
          )}
        </label>
        <select
          className="filter-select"
          aria-label="Tema"
          value={theme}
          onChange={(e) => setTheme(e.target.value)}
        >
          <option value="">Todos os temas</option>
          {themes.map((label) => (
            <option key={label}>{label}</option>
          ))}
        </select>
      </div>
      {shown.length === 0 && (
        <div className="empty">
          <Tags size={26} />
          <h2>{rows.length ? 'Nenhum processo encontrado' : 'Nenhum processo nesta análise'}</h2>
          <p>
            {rows.length
              ? 'Mude os filtros para ver os demais.'
              : 'Cadastre um processo para identificar o assunto.'}
          </p>
        </div>
      )}
      {shown.map((row) => {
        const title = row.number || 'PDFs sem processo vinculado';
        const expanded = open === row.id;
        const read = row.coverage.sei_texts + row.coverage.pdf_pages > 0;
        return (
          <section className="process-actors" key={row.id} aria-label={`Assunto de ${title}`}>
            <button
              className="process-actors-head"
              aria-expanded={expanded}
              onClick={() => setOpen(expanded ? '' : row.id)}
            >
              {expanded ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
              <strong>{title}</strong>
              <span>{row.registered_type}</span>
              <small>
                {row.main && `Indicado em ${count(row.main.documents, 'documento', 'documentos')}`}
              </small>
            </button>
            <div className="process-subject">
              {row.main ? (
                <p className="subject-main">{row.main.text}</p>
              ) : (
                <p className="subject-missing">
                  {read
                    ? 'Nenhum texto lido declara o assunto. Veja os temas e as expressões do processo.'
                    : 'Ainda não há textos deste processo. Consulte-o no Inventário SEI ou importe os PDFs.'}
                </p>
              )}
              {row.themes.length > 0 && (
                <div className="subject-themes">
                  {row.themes.map((t) => (
                    <span className="actor-role" key={t.label}>
                      {t.label}
                    </span>
                  ))}
                </div>
              )}
            </div>
            {expanded && (
              <div className="subject-detail">
                {row.close && (
                  <div className="info actors-notice">
                    <CircleAlert size={16} />
                    <span>
                      Outro assunto aparece com peso parecido. Confira a lista antes de concluir.
                    </span>
                  </div>
                )}
                {row.coverage.sei_without_text > 0 && (
                  <div className="info actors-notice">
                    <CircleAlert size={16} />
                    <span>
                      {count(
                        row.coverage.sei_without_text,
                        'documento ainda está sem texto baixado e ficou',
                        'documentos ainda estão sem texto baixado e ficaram',
                      )}{' '}
                      fora desta análise.
                    </span>
                  </div>
                )}
                {row.subject && (
                  <p>
                    <b>Objeto informado por você:</b> {row.subject}
                  </p>
                )}
                {row.demand && (
                  <section aria-label="Demanda">
                    <h3>Como a demanda é descrita</h3>
                    <p>{row.demand.text}</p>
                    <SourceList sources={[row.demand.source]} openSource={openSource} />
                  </section>
                )}
                {row.main && (
                  <section aria-label="Documentos que indicam o assunto">
                    <h3>Documentos que indicam o assunto principal</h3>
                    <p>
                      {support(row.main)}
                      {row.main.source_count > row.main.sources.length &&
                        `. Mostrando ${row.main.sources.length} de ${row.main.source_count} trechos`}
                    </p>
                    <SourceList sources={row.main.sources} openSource={openSource} />
                  </section>
                )}
                {row.others.length > 0 && (
                  <section aria-label="Outros assuntos">
                    <h3>Outros assuntos no processo</h3>
                    <ul>
                      {row.others.map((subject) => (
                        <li key={subject.text}>
                          <details>
                            <summary>
                              {subject.text} <small>{support(subject)}</small>
                            </summary>
                            <SourceList sources={subject.sources} openSource={openSource} />
                          </details>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {row.terms.length > 0 && (
                  <section aria-label="Expressões recorrentes">
                    <h3>Expressões recorrentes nos textos</h3>
                    <p>Clique em uma expressão para pesquisá-la.</p>
                    <div className="subject-themes">
                      {row.terms.map((term) => (
                        <button
                          className="subject-term"
                          key={term.text}
                          title={`Em ${count(term.documents, 'documento', 'documentos')}`}
                          onClick={() => searchText(term.text, row.number ? row.id : '')}
                        >
                          {term.text} <small>{term.documents}</small>
                        </button>
                      ))}
                    </div>
                  </section>
                )}
                <p className="subject-read">
                  Lidos: {count(row.coverage.sei_texts, 'texto SEI', 'textos SEI')} e{' '}
                  {count(row.coverage.pdf_pages, 'página de PDF', 'páginas de PDF')}.
                </p>
              </div>
            )}
          </section>
        );
      })}
      {shown.length > 0 && (
        <p className="search-help actors-note">
          Identificação automática, por regras, a partir do campo Assunto, das ementas e das frases
          que apresentam o caso. Confira os trechos antes de usar o resultado.
        </p>
      )}
      {reader && (
        <TextReader
          key={reader.source.item_id}
          base={base}
          item={{
            id: reader.source.item_id!,
            number: reader.source.sei_number,
            title: reader.source.title,
            process_number: reader.source.process_number,
            url: reader.source.url || '',
          }}
          version={reader.source.content_id}
          words={reader.words}
          backLabel="Voltar aos assuntos"
          close={() => setReader(null)}
          updated={async () => {}}
        />
      )}
    </>
  );
}

function SourceList({
  sources,
  openSource,
}: {
  sources: SubjectSource[];
  openSource: (source: SubjectSource) => void;
}) {
  return (
    <ol>
      {sources.map((source, index) => (
        <li key={index}>
          <span className="actor-role">{source.origin}</span>
          <button className="text-btn" onClick={() => openSource(source)}>
            {source.title}
            {source.page ? `, página ${source.page}` : ''}
          </button>
          <small>
            {[source.sei_number && `SEI nº ${source.sei_number}`, source.date]
              .filter(Boolean)
              .join(' · ')}
          </small>
          <q>{source.excerpt}</q>
        </li>
      ))}
    </ol>
  );
}
