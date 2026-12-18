import { useEffect, useState } from 'react';
import { HardDrive } from 'lucide-react';
import { api } from './api';

type Storage = {
  database_bytes: number;
  sei_saved_bytes: number;
  sei_cache_bytes: number;
  sei_saved_count: number;
  originals_bytes: number;
  total_bytes: number;
  free_bytes: number;
};

export const formatBytes = (bytes: number) => {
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
      <small>Textos ficam no banco de dados; o total inclui o banco inteiro e os PDFs.</small>
    </section>
  );
}
