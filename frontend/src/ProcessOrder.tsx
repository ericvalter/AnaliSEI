import type { Process, ProcessPace } from './api';

export type ProcessOrder = 'number' | 'days' | 'movements';
export type Paces = Record<string, ProcessPace>;

const OPTIONS: [ProcessOrder, string][] = [
  ['number', 'Número'],
  ['days', 'Mais longos'],
  ['movements', 'Mais movimentados'],
];

const date = (value: string) => new Date(value + ':00').toLocaleDateString('pt-BR');
const count = (value: number, one: string, many: string) =>
  `${value.toLocaleString('pt-BR')} ${value === 1 ? one : many}`;

/** Do maior para o menor; o outro critério desempata e quem não tem andamentos vai para o fim. */
export function sortProcesses(processes: Process[], paces: Paces, order: ProcessOrder) {
  if (order === 'number') return processes;
  const other = order === 'days' ? 'movements' : 'days';
  return [...processes].sort((a, b) => {
    const x = paces[a.id];
    const y = paces[b.id];
    if (!x || !y) return Number(!x) - Number(!y);
    return y[order] - x[order] || y[other] - x[other];
  });
}

export function ProcessOrderBar({
  order,
  setOrder,
  missing,
}: {
  order: ProcessOrder;
  setOrder: (order: ProcessOrder) => void;
  missing: number;
}) {
  return (
    <div className="process-order">
      <span id="process-order-label">Ordenar por</span>
      <div className="process-order-options" role="group" aria-labelledby="process-order-label">
        {OPTIONS.map(([value, label]) => (
          <button
            type="button"
            key={value}
            className={order === value ? 'active' : ''}
            aria-pressed={order === value}
            onClick={() => setOrder(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {order !== 'number' && missing > 0 && (
        <small>
          {count(
            missing,
            'processo sem andamentos lidos fica',
            'processos sem andamentos lidos ficam',
          )}{' '}
          no fim da lista.
        </small>
      )}
    </div>
  );
}

export function ProcessPaceCells({ pace, order }: { pace?: ProcessPace; order: ProcessOrder }) {
  if (!pace)
    return (
      <>
        <span className="process-row-pace muted" title="Sem andamentos lidos do SEI">
          —
        </span>
        <span className="process-row-pace muted" title="Sem andamentos lidos do SEI">
          —
        </span>
      </>
    );
  return (
    <>
      <span
        className={order === 'days' ? 'process-row-pace active' : 'process-row-pace'}
        title={
          pace.ongoing
            ? `Desde ${date(pace.start)}, ainda aberto em alguma unidade`
            : `De ${date(pace.start)} a ${date(pace.end)}, concluído nas unidades`
        }
      >
        {count(Math.floor(pace.days), 'dia', 'dias')}
      </span>
      <span
        className={order === 'movements' ? 'process-row-pace active' : 'process-row-pace'}
        title={`${count(pace.movements, 'envio', 'envios')} entre unidades · ${count(
          pace.units,
          'unidade',
          'unidades',
        )} · ${count(pace.activities, 'andamento', 'andamentos')}`}
      >
        {count(pace.movements, 'envio', 'envios')}
      </span>
    </>
  );
}
