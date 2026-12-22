import { useEffect, useState } from 'react';
import { FolderOpen, HardDrive } from 'lucide-react';
import { json } from './api';
import { api } from './api';

type Storage = {
  database_bytes: number;
  sei_saved_bytes: number;
  sei_cache_bytes: number;
  sei_saved_count: number;
  originals_bytes: number;
  total_bytes: number;
  free_bytes: number;
  data_dir: string;
  relocatable: boolean;
  pending_move: string;
};
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'Não foi possível concluir a operação.';

export const formatBytes = (bytes: number) => {
  if (bytes > 0 && bytes < 1024) return '1 KB';
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  const digits = value < 10 && unit > 0 ? 1 : 0;
  return `${value.toLocaleString('pt-BR', { maximumFractionDigits: digits })} ${units[unit]}`;
};

// Current disk use of the local data folder: what is already stored, not download progress.
export function DiskUsage() {
  const [storage, setStorage] = useState<Storage | null>(null);
  const [editing, setEditing] = useState(false);
  const [target, setTarget] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function send(init: RequestInit, path = '/storage/move') {
    setBusy(true);
    setError('');
    try {
      const result = await api<Storage | { opened: boolean }>(path, init);
      if ('data_dir' in result) setStorage(result);
      setEditing(false);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    let alive = true;
    const load = () =>
      api<Storage>('/storage')
        .then((value) => alive && setStorage(value))
        .catch(() => undefined);
    load();
    const timer = window.setInterval(load, 15000);
    window.addEventListener('focus', load);
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener('focus', load);
    };
  }, []);
  if (!storage) return null;
  const rows: [string, number][] = [
    [
      `Textos SEI salvos (${storage.sei_saved_count.toLocaleString('pt-BR')})`,
      storage.sei_saved_bytes,
    ],
    ['PDFs importados', storage.originals_bytes],
  ];
  if (storage.sei_cache_bytes) rows.push(['Cache temporário', storage.sei_cache_bytes]);
  return (
    <section className="disk-usage" aria-label="Espaço em disco">
      <div className="disk-usage-head">
        <HardDrive size={15} />
        <span>Espaço em disco</span>
        <strong>{formatBytes(storage.total_bytes)}</strong>
      </div>
      <dl>
        {rows.map(([label, bytes]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{formatBytes(bytes)}</dd>
          </div>
        ))}
        <div className="disk-usage-free">
          <dt>Livre no disco</dt>
          <dd>{formatBytes(storage.free_bytes)}</dd>
        </div>
      </dl>
      <div className="disk-usage-folder">
        <span>Pasta dos dados</span>
        <code title={storage.data_dir}>{storage.data_dir}</code>
        <div className="disk-usage-actions">
          <button
            className="text-btn"
            onClick={() => {
              navigator.clipboard?.writeText(storage.data_dir).catch(() => undefined);
              send({ method: 'POST' }, '/storage/open');
            }}
            title="Abre a pasta no Explorador de Arquivos e copia o caminho"
          >
            <FolderOpen size={13} /> Abrir pasta
          </button>
          {storage.relocatable && !storage.pending_move && (
            <button className="text-btn" onClick={() => setEditing(!editing)}>
              Mudar local
            </button>
          )}
        </div>
        {editing && (
          <form
            className="disk-usage-move"
            onSubmit={(e) => {
              e.preventDefault();
              send(json('POST', { path: target }));
            }}
          >
            <input
              aria-label="Nova pasta dos dados"
              placeholder="Ex.: D:\AnaliSEI-dados"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              disabled={busy}
              autoFocus
            />
            <small>
              Use uma pasta nova ou vazia. A cópia é feita ao fechar e abrir de novo o iniciar.bat;
              a pasta atual é mantida até você conferir.
            </small>
            <button className="secondary" disabled={busy || !target.trim()}>
              Agendar mudança
            </button>
          </form>
        )}
        {storage.pending_move && (
          <p className="disk-usage-pending" role="status">
            Mudança agendada para <code>{storage.pending_move}</code>. Feche a janela do iniciar.bat
            e abra de novo para copiar.{' '}
            <button className="text-btn" disabled={busy} onClick={() => send({ method: 'DELETE' })}>
              Cancelar
            </button>
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <small>Textos ficam no banco de dados; o total inclui o banco inteiro e os PDFs.</small>
    </section>
  );
}
