import { useEffect, useMemo, useRef, useState } from 'react';
import { CircleAlert, LoaderCircle, X } from 'lucide-react';
import { api } from './api';
import { TramitacaoMapas } from './TramitacaoMapas';

interface Activity {
  at: string;
  unit: string;
  unit_name: string;
  description: string;
  open: boolean;
}
interface UnitSummary {
  unit: string;
  unit_name: string;
  passages: number;
  activities: number;
  total_days: number;
  longest_days: number;
  first_at: string;
  last_at: string;
  open_now: boolean;
}
interface Passage {
  unit: string;
  start: string;
  end: string | null;
  from: string | null;
  days: number;
  open: boolean;
  activities: number;
}
interface Flow {
  from: string;
  to: string;
  count: number;
}
interface Tramitacao {
  status: 'ok' | 'not_collected' | 'unavailable';
  message?: string;
  process_number: string;
  collected_at?: number;
  activities?: Activity[];
  units?: UnitSummary[];
  passages?: Passage[];
  flows?: Flow[];
  start?: string;
  end?: string;
  now?: string;
  note?: string;
}

type Tab = 'summary' | 'map' | 'timeline' | 'activities';
const TABS: [Tab, string][] = [
  ['summary', 'Resumo por unidade'],
  ['map', 'Mapa'],
  ['timeline', 'Linha do tempo'],
  ['activities', 'Andamentos'],
];

const toDate = (value: string) => new Date(value + ':00');
const shortDate = (value: string) => toDate(value).toLocaleDateString('pt-BR');
const dateTime = (value: string) =>
  toDate(value).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
const daysText = (value: number) =>
  `${value.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} ${value === 1 ? 'dia' : 'dias'}`;

export function TramitacaoDialog({
  base,
  processId,
  close,
}: {
  base: string;
  processId: string;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<Tramitacao | null>(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState<Tab>('summary');
  const [unitFilter, setUnitFilter] = useState('');

  useEffect(() => {
    dialog.current?.showModal();
    return () => dialog.current?.close();
  }, []);
  useEffect(() => {
    api<Tramitacao>(`${base}/processes/${processId}/tramitacao`)
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : 'Falha ao carregar.'));
  }, [base, processId]);

  const ready = data?.status === 'ok';
  return (
    <dialog
      className="tramitacao-dialog"
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      aria-label="Tramitação do processo"
    >
      <div className="modal-header">
        <div>
          <span className="eyebrow">Tramitação</span>
          <h2>{data?.process_number || 'Processo'}</h2>
          <p>
            {ready && data.start
              ? `${data.activities!.length} andamentos de ${shortDate(data.start)} a ${shortDate(
                  data.end!,
                )} · ${data.units!.length} unidades`
              : 'Andamentos lidos da listagem pública do SEI'}
          </p>
        </div>
        <button className="icon-btn" aria-label="Fechar tramitação" onClick={close}>
          <X size={20} />
        </button>
      </div>
      <div className="tramitacao-body">
        {error && (
          <div className="info">
            <CircleAlert size={16} />
            {error}
          </div>
        )}
        {!data && !error && (
          <div className="tramitacao-loading">
            <LoaderCircle className="spin" size={18} /> Carregando andamentos…
          </div>
        )}
        {data && !ready && (
          <div className="info">
            <CircleAlert size={16} />
            {data.message}
          </div>
        )}
        {ready && (
          <>
            <div className="tramitacao-tabs" role="tablist">
              {TABS.map(([key, label]) => (
                <button
                  key={key}
                  role="tab"
                  aria-selected={tab === key}
                  className={tab === key ? 'active' : ''}
                  onClick={() => setTab(key)}
                >
                  {label}
                </button>
              ))}
            </div>
            {tab === 'summary' && (
              <Summary
                units={data.units!}
                pick={(unit) => {
                  setUnitFilter(unit);
                  setTab('activities');
                }}
              />
            )}
            {tab === 'map' && <TramitacaoMapas units={data.units!} passages={data.passages!} />}
            {tab === 'timeline' && <Timeline data={data} />}
            {tab === 'activities' && (
              <Activities
                activities={data.activities!}
                units={data.units!}
                unit={unitFilter}
                setUnit={setUnitFilter}
              />
            )}
            <p className="tramitacao-note">{data.note}</p>
          </>
        )}
      </div>
    </dialog>
  );
}

function Summary({ units, pick }: { units: UnitSummary[]; pick: (unit: string) => void }) {
  const max = Math.max(...units.map((u) => u.total_days), 1);
  return (
    <div className="tramitacao-scroll">
      <table className="tramitacao-table">
        <thead>
          <tr>
            <th>Unidade</th>
            <th>Passagens</th>
            <th>Tempo total</th>
            <th>Maior permanência</th>
            <th>Primeiro andamento</th>
            <th>Último andamento</th>
            <th>Situação</th>
          </tr>
        </thead>
        <tbody>
          {units.map((u) => (
            <tr key={u.unit}>
              <td>
                <button
                  className="text-btn"
                  title={u.unit_name || undefined}
                  onClick={() => pick(u.unit)}
                >
                  <strong>{u.unit}</strong>
                </button>
                {u.unit_name && <span className="tramitacao-unit-name">{u.unit_name}</span>}
              </td>
              <td>{u.passages}</td>
              <td>
                <div className="tramitacao-bar-cell">
                  <span
                    className="tramitacao-bar"
                    style={{ width: `${Math.max((u.total_days / max) * 90, 2)}px` }}
                  />
                  {daysText(u.total_days)}
                </div>
              </td>
              <td>{daysText(u.longest_days)}</td>
              <td>{dateTime(u.first_at)}</td>
              <td>{dateTime(u.last_at)}</td>
              <td>{u.open_now ? <span className="tramitacao-open">Aberto</span> : 'Concluído'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Timeline({ data }: { data: Tramitacao }) {
  const units = useMemo(() => {
    const seen: string[] = [];
    for (const p of data.passages!) if (!seen.includes(p.unit)) seen.push(p.unit);
    return seen;
  }, [data]);
  const start = toDate(data.start!).getTime();
  const lastOpen = data.passages!.some((p) => p.open);
  const end = Math.max(toDate(lastOpen ? data.now! : data.end!).getTime(), start + 86400000);
  const labelW = 120;
  const plotW = 860;
  const row = 30;
  const top = 26;
  const height = top + units.length * row + 10;
  const px = (value: string) =>
    labelW + ((toDate(value).getTime() - start) / (end - start)) * plotW;
  const ticks = useMemo(() => {
    const result: { x: number; label: string }[] = [];
    const span = end - start;
    const months = span / (30 * 86400000);
    const step = months > 36 ? 12 : months > 12 ? 3 : months > 3 ? 1 : 0;
    const first = new Date(start);
    if (step) {
      const d = new Date(first.getFullYear(), first.getMonth() + 1, 1);
      while (d.getTime() < end) {
        result.push({
          x: labelW + ((d.getTime() - start) / span) * plotW,
          label: d.toLocaleDateString('pt-BR', { month: 'short', year: '2-digit' }),
        });
        d.setMonth(d.getMonth() + step);
      }
    } else {
      const days = Math.max(1, Math.round(span / 86400000 / 8));
      for (let t = start; t < end; t += days * 86400000)
        result.push({
          x: labelW + ((t - start) / span) * plotW,
          label: new Date(t).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' }),
        });
    }
    return result;
  }, [start, end]);
  return (
    <div className="tramitacao-scroll">
      <svg
        width={labelW + plotW + 20}
        height={height}
        className="tramitacao-timeline"
        role="img"
        aria-label="Linha do tempo por unidade"
      >
        {ticks.map((t) => (
          <g key={t.x}>
            <line x1={t.x} x2={t.x} y1={top - 6} y2={height - 6} className="tick" />
            <text x={t.x + 3} y={top - 10} className="tick-label">
              {t.label}
            </text>
          </g>
        ))}
        {units.map((unit, i) => {
          const y = top + i * row;
          return (
            <g key={unit}>
              <text x={labelW - 10} y={y + row / 2 + 4} textAnchor="end" className="lane-label">
                {unit.length > 15 ? unit.slice(0, 14) + '…' : unit}
              </text>
              <line
                x1={labelW}
                x2={labelW + plotW}
                y1={y + row / 2}
                y2={y + row / 2}
                className="lane"
              />
              {data
                .passages!.filter((p) => p.unit === unit)
                .map((p) => {
                  const a = px(p.start);
                  const b = Math.max(px(p.end || data.now!), a + 4);
                  return (
                    <rect
                      key={p.start}
                      x={a}
                      y={y + 7}
                      width={b - a}
                      height={row - 14}
                      rx={4}
                      className={p.open ? 'passage open' : 'passage'}
                    >
                      <title>{`${unit}: ${dateTime(p.start)} → ${
                        p.end ? dateTime(p.end) : 'em aberto'
                      } (${daysText(p.days)})${p.from ? `\nVeio de ${p.from}` : ''}`}</title>
                    </rect>
                  );
                })}
              {data
                .activities!.filter((a) => a.unit === unit)
                .map((a, j) => (
                  <circle key={j} cx={px(a.at)} cy={y + row / 2} r={2.5} className="activity-dot">
                    <title>{`${dateTime(a.at)} · ${a.description}`}</title>
                  </circle>
                ))}
            </g>
          );
        })}
      </svg>
      <p className="tramitacao-legend">
        Cada faixa é uma unidade; as barras mostram quando o processo esteve nela (barras tracejadas
        seguem em aberto) e os pontos marcam cada andamento. Passe o mouse para ver os detalhes.
      </p>
    </div>
  );
}

function Activities({
  activities,
  units,
  unit,
  setUnit,
}: {
  activities: Activity[];
  units: UnitSummary[];
  unit: string;
  setUnit: (value: string) => void;
}) {
  const rows = activities
    .filter((a) => !unit || a.unit === unit)
    .slice()
    .reverse();
  return (
    <>
      <label className="tramitacao-filter">
        Unidade
        <select value={unit} onChange={(e) => setUnit(e.target.value)}>
          <option value="">Todas</option>
          {units.map((u) => (
            <option key={u.unit} value={u.unit}>
              {u.unit}
            </option>
          ))}
        </select>
      </label>
      <div className="tramitacao-scroll">
        <table className="tramitacao-table tramitacao-activities">
          <thead>
            <tr>
              <th>Data/Hora</th>
              <th>Unidade</th>
              <th>Descrição</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a, i) => (
              <tr key={i}>
                <td>{dateTime(a.at)}</td>
                <td title={a.unit_name || undefined}>{a.unit}</td>
                <td>{a.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
