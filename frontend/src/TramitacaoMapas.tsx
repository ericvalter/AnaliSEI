import { useMemo, useState } from 'react';

export interface MapUnit {
  unit: string;
  unit_name: string;
  passages: number;
  total_days: number;
  open_now: boolean;
}
export interface MapPassage {
  unit: string;
  start: string;
  end: string | null;
  days: number;
  open: boolean;
}

type Mode = 'route' | 'network' | 'lanes';
const MODES: [Mode, string, string][] = [
  ['route', 'Percurso', 'Cada parada é uma passagem, na ordem em que aconteceu.'],
  ['network', 'Rede', 'Cada unidade aparece uma vez; as setas numeradas contam a sequência.'],
  ['lanes', 'Raias', 'Uma raia por unidade; o processo sobe e desce a cada remessa.'],
];
// Cores fixas por ordem de chegada; da 9ª unidade em diante, cinza (sem repetir cores).
const PALETTE = [
  '#257de0',
  '#f47230',
  '#00b894',
  '#f2a600',
  '#ee7fac',
  '#008a17',
  '#6a4ce2',
  '#ec4647',
];
const OTHER = '#8a948e';
const LONG_DAYS = 30;

const toDate = (value: string) => new Date(value + ':00');
const day = (value: string) =>
  toDate(value).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit' });
const daysText = (value: number) =>
  `${value.toLocaleString('pt-BR', { maximumFractionDigits: 0 })} ${
    Math.round(value) === 1 ? 'dia' : 'dias'
  }`;
const clip = (value: string, size: number) =>
  value.length > size ? value.slice(0, size - 1) + '…' : value;

interface Step extends MapPassage {
  index: number;
  back: boolean;
  color: string;
}

export function TramitacaoMapas({ units, passages }: { units: MapUnit[]; passages: MapPassage[] }) {
  const [mode, setMode] = useState<Mode>('route');
  const { order, steps, colors } = useMemo(() => {
    const order: string[] = [];
    for (const p of passages) if (!order.includes(p.unit)) order.push(p.unit);
    const colors = new Map(order.map((u, i) => [u, PALETTE[i] || OTHER]));
    const seen = new Set<string>();
    const steps: Step[] = passages.map((p, index) => {
      const back = seen.has(p.unit);
      seen.add(p.unit);
      return { ...p, index, back, color: colors.get(p.unit)! };
    });
    return { order, steps, colors };
  }, [passages]);
  const byUnit = new Map(units.map((u) => [u.unit, u]));
  const returns = steps.filter((s) => s.back).length;
  return (
    <div>
      <div className="map-modes" role="radiogroup" aria-label="Forma do mapa">
        {MODES.map(([key, label]) => (
          <button
            key={key}
            role="radio"
            aria-checked={mode === key}
            className={mode === key ? 'active' : ''}
            onClick={() => setMode(key)}
          >
            {label}
          </button>
        ))}
        <span className="map-stats">
          {steps.length} {steps.length === 1 ? 'etapa' : 'etapas'} · {order.length}{' '}
          {order.length === 1 ? 'unidade' : 'unidades'} · {returns}{' '}
          {returns === 1 ? 'retorno' : 'retornos'}
        </span>
      </div>
      <p className="tramitacao-legend map-caption">{MODES.find((m) => m[0] === mode)![2]}</p>
      {mode === 'route' && <Route steps={steps} byUnit={byUnit} />}
      {mode === 'network' && (
        <Network steps={steps} order={order} byUnit={byUnit} colors={colors} />
      )}
      {mode === 'lanes' && <Lanes steps={steps} order={order} byUnit={byUnit} />}
    </div>
  );
}

function Route({ steps, byUnit }: { steps: Step[]; byUnit: Map<string, MapUnit> }) {
  return (
    <ol className="route">
      {steps.map((s, i) => (
        <li
          key={i}
          className="route-stop"
          title={`${s.unit}${byUnit.get(s.unit)?.unit_name ? ' – ' + byUnit.get(s.unit)!.unit_name : ''}`}
        >
          {i < steps.length - 1 && <span className="route-line" />}
          <span className="route-badge">{s.back ? '↩ volta' : ''}</span>
          <span
            className={s.open ? 'route-dot open' : 'route-dot'}
            style={s.open ? { borderColor: s.color, color: s.color } : { background: s.color }}
          >
            {i + 1}
          </span>
          <strong>{s.unit}</strong>
          <span className="route-name">{byUnit.get(s.unit)?.unit_name || '\u00a0'}</span>
          <span className="route-dates">
            {day(s.start)} → {s.end ? day(s.end) : 'agora'}
          </span>
          <span className={s.days >= LONG_DAYS ? 'route-days long' : 'route-days'}>
            {daysText(s.days)}
          </span>
          {s.open && <span className="route-now">está aqui agora</span>}
          {i === 0 && <span className="route-origin">início</span>}
        </li>
      ))}
    </ol>
  );
}

function Network({
  steps,
  order,
  byUnit,
  colors,
}: {
  steps: Step[];
  order: string[];
  byUnit: Map<string, MapUnit>;
  colors: Map<string, string>;
}) {
  const width = 760;
  const height = Math.max(360, Math.min(560, 200 + order.length * 30));
  const cx = width / 2;
  const cy = height / 2;
  const maxDays = Math.max(...order.map((u) => byUnit.get(u)?.total_days || 0), 1);
  const radius = (u: string) => 22 + Math.sqrt((byUnit.get(u)?.total_days || 0) / maxDays) * 26;
  const pos = new Map(
    order.map((u, i) => {
      const angle = Math.PI + (i / order.length) * Math.PI * 2;
      const rx = order.length < 3 ? cx - 140 : cx - 80;
      return [u, [cx + rx * Math.cos(angle), cy + (cy - 60) * Math.sin(angle)] as const];
    }),
  );
  // Uma seta por sentido, rotulada com os números das remessas.
  const edges = new Map<string, number[]>();
  for (let i = 1; i < steps.length; i++) {
    if (steps[i - 1].unit === steps[i].unit) continue;
    const key = steps[i - 1].unit + '\u0000' + steps[i].unit;
    edges.set(key, [...(edges.get(key) || []), i]);
  }
  const label = (numbers: number[]) =>
    numbers.length <= 3 ? numbers.join(', ') : `${numbers.length}×`;
  return (
    <div>
      <div className="network">
        <svg
          width={width}
          height={height}
          role="img"
          aria-label="Rede de unidades por onde o processo passou"
        >
          <defs>
            <marker
              id="network-arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="11"
              markerHeight="11"
              markerUnits="userSpaceOnUse"
              orient="auto"
            >
              <path d="M0 0 L10 5 L0 10 z" fill="#7d8b83" />
            </marker>
          </defs>
          {[...edges.entries()].map(([key, numbers]) => {
            const [a, b] = key.split('\u0000');
            const [x1, y1] = pos.get(a)!;
            const [x2, y2] = pos.get(b)!;
            const length = Math.hypot(x2 - x1, y2 - y1) || 1;
            const ux = (x2 - x1) / length;
            const uy = (y2 - y1) / length;
            const sx = x1 + ux * radius(a);
            const sy = y1 + uy * radius(a);
            const ex = x2 - ux * (radius(b) + 3);
            const ey = y2 - uy * (radius(b) + 3);
            // Curva sempre para o mesmo lado de quem envia: ida e volta não se sobrepõem.
            const bend = 34;
            const mx = (sx + ex) / 2 - uy * bend;
            const my = (sy + ey) / 2 + ux * bend;
            const lx = (sx + 2 * mx + ex) / 4;
            const ly = (sy + 2 * my + ey) / 4;
            const text = label(numbers);
            const w = Math.max(22, text.length * 7 + 12);
            return (
              <g key={key}>
                <title>{`${a} → ${b}: ${numbers.length} ${
                  numbers.length === 1 ? 'remessa' : 'remessas'
                } (nº ${numbers.join(', ')})`}</title>
                <path
                  d={`M${sx} ${sy} Q${mx} ${my} ${ex} ${ey}`}
                  fill="none"
                  stroke="#9aa69e"
                  strokeWidth={Math.min(1.5 + numbers.length, 6)}
                  markerEnd="url(#network-arrow)"
                />
                <rect x={lx - w / 2} y={ly - 10} width={w} height={20} rx={10} fill="#243c38" />
                <text x={lx} y={ly + 4} textAnchor="middle" className="network-step">
                  {text}
                </text>
              </g>
            );
          })}
          {order.map((u) => {
            const [x, y] = pos.get(u)!;
            const info = byUnit.get(u);
            const color = colors.get(u)!;
            return (
              <g key={u}>
                <title>{`${u}${info?.unit_name ? ' – ' + info.unit_name : ''}\n${
                  info?.passages
                } ${info?.passages === 1 ? 'passagem' : 'passagens'} · ${daysText(
                  info?.total_days || 0,
                )}`}</title>
                <circle
                  cx={x}
                  cy={y}
                  r={radius(u)}
                  fill={color}
                  fillOpacity={0.16}
                  stroke={color}
                  strokeWidth={info?.open_now ? 4 : 2}
                  strokeDasharray={info?.open_now ? '6 3' : undefined}
                />
                <text x={x} y={y - 2} textAnchor="middle" className="network-unit">
                  {clip(u, 12)}
                </text>
                <text x={x} y={y + 13} textAnchor="middle" className="network-sub">
                  {daysText(info?.total_days || 0)} · {info?.passages}×
                </text>
              </g>
            );
          })}
        </svg>
        <ol className="network-list">
          {steps.slice(1).map((s, i) => (
            <li key={i} className={s.back ? 'back' : ''}>
              <span>{i + 1}</span> {steps[i].unit} → {s.unit}{' '}
              <em>
                {day(s.start)}
                {s.back ? ' ↩' : ''}
              </em>
            </li>
          ))}
        </ol>
      </div>
      <p className="tramitacao-legend">
        Círculo maior = mais tempo na unidade. Contorno tracejado: o processo está lá agora. Em
        laranja na lista: retornos a uma unidade por onde já tinha passado.
      </p>
    </div>
  );
}

function Lanes({
  steps,
  order,
  byUnit,
}: {
  steps: Step[];
  order: string[];
  byUnit: Map<string, MapUnit>;
}) {
  const labelW = 150;
  const col = 124;
  const pill = 96;
  const lane = 52;
  const top = 22;
  const width = labelW + steps.length * col + 20;
  const height = top + order.length * lane + 6;
  const mid = (u: string) => top + order.indexOf(u) * lane + (lane - 6) / 2;
  return (
    <div className="tramitacao-scroll">
      <svg width={width} height={height} role="img" aria-label="Raias por unidade">
        <defs>
          {['#7d8b83', '#c0603a'].map((c, i) => (
            <marker
              key={c}
              id={`lane-arrow-${i}`}
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="9"
              markerHeight="9"
              markerUnits="userSpaceOnUse"
              orient="auto"
            >
              <path d="M0 0 L10 5 L0 10 z" fill={c} />
            </marker>
          ))}
        </defs>
        {order.map((u, i) => (
          <g key={u}>
            <rect
              x={labelW - 8}
              y={top + i * lane}
              width={width - labelW}
              height={lane - 6}
              rx={6}
              fill={i % 2 ? '#fbfcf9' : '#f4f7f2'}
            />
            <text x={labelW - 18} y={top + i * lane + 20} textAnchor="end" className="lane-unit">
              {clip(u, 16)}
            </text>
            <text x={labelW - 18} y={top + i * lane + 34} textAnchor="end" className="lane-name">
              {clip(byUnit.get(u)?.unit_name || '', 24)}
            </text>
          </g>
        ))}
        {steps.map((s, i) => {
          const x = labelW + 4 + i * col;
          const y = mid(s.unit);
          const next = steps[i + 1];
          const up = next ? mid(next.unit) < y : false;
          return (
            <g key={i}>
              <title>{`${i + 1}. ${s.unit}: ${day(s.start)} → ${
                s.end ? day(s.end) : 'agora'
              } (${daysText(s.days)})${s.back ? ' · retorno' : ''}`}</title>
              <text x={x + pill / 2} y={y - 19} textAnchor="middle" className="lane-date">
                {day(s.start)}
              </text>
              <rect
                x={x}
                y={y - 14}
                width={pill}
                height={28}
                rx={14}
                fill={s.open ? '#fff' : s.color}
                stroke={s.color}
                strokeWidth={2}
                strokeDasharray={s.open ? '5 3' : undefined}
              />
              <text
                x={x + pill / 2}
                y={y + 4}
                textAnchor="middle"
                className="lane-days"
                fill={s.open ? s.color : '#fff'}
              >
                {daysText(s.days)}
              </text>
              {next && (
                <path
                  d={`M${x + pill} ${y} C ${x + pill + 18} ${y}, ${x + col - 18} ${mid(
                    next.unit,
                  )}, ${x + col - 2} ${mid(next.unit)}`}
                  fill="none"
                  stroke={up ? '#c0603a' : '#7d8b83'}
                  strokeWidth={2}
                  markerEnd={`url(#lane-arrow-${up ? 1 : 0})`}
                />
              )}
            </g>
          );
        })}
      </svg>
      <p className="tramitacao-legend">
        Setas laranja para cima: o processo voltou a uma unidade de cima. Contorno tracejado: está
        lá agora.
      </p>
    </div>
  );
}
