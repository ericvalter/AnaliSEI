export interface Analysis {
  id: string;
  name: string;
  objective: string;
  created_at: number;
}
export interface Process {
  id: string;
  number: string;
  installation: string;
  subject: string;
}
export interface ProcessPace {
  process_id: string;
  start: string;
  end: string;
  ongoing: boolean;
  days: number;
  movements: number;
  units: number;
  activities: number;
}
export interface Job {
  id: string;
  status: string;
  processed_pages: number;
  readable_pages: number;
  message: string;
  attempts: number;
}
export interface Source {
  id: string;
  analysis_id: string;
  process_id: string | null;
  filename: string;
  page_count: number;
  byte_count: number;
  revision: number;
  sha256: string;
  created_at: number;
  process_number: string | null;
  job: Job;
}
export interface Segment {
  title: string;
  sei_number: string;
  start_page: number;
  end_page: number;
}
export interface Document extends Segment {
  id: string;
  reviewed: number;
  source_id: string;
  source: Source;
  match_page: number;
  snippet: string;
}
export interface Note {
  id: string;
  page: number;
  body: string;
  created_at: number;
}
export interface Page {
  number: number;
  text: string;
  method: string;
  warning: string;
}
export interface ImportItem {
  filename: string;
  status: string;
  source_id?: string;
  message?: string;
}

export interface SeiCollection {
  id: string;
  process_id: string;
  process_number: string;
  status: string;
  message: string;
  item_count: number;
  new_count: number;
  changed_count: number;
  created_at: number;
  updated_at: number;
  source_url: string;
}

export interface SeiItem {
  id: string;
  process_id: string;
  process_number: string;
  number: string;
  kind: string;
  title: string;
  document_date: string;
  included_date: string;
  unit: string;
  url: string;
  access: string;
  restriction: string;
  change: string;
  present: number;
  last_seen: number;
  storage: string;
  saved_versions: { id: string; fetched_at: number; sha256: string }[];
  pdf_matches: { source_id: string; page: number; title: string }[];
}

export interface TextSnippet {
  page: number | null;
  text: string;
  marks: [number, number][];
}

export interface TextHit {
  kind: 'pdf' | 'sei';
  key: string;
  process_id: string | null;
  process_number: string;
  title: string;
  sei_number: string;
  occurrences: number;
  snippets: TextSnippet[];
  words: string[];
  // PDF
  source_id?: string;
  filename?: string;
  page?: number;
  pages?: number[];
  // Texto SEI
  item_id?: string;
  content_id?: string;
  url?: string;
  saved?: boolean;
  fetched_at?: number;
  document_date?: string;
}

export interface TextSearchResult {
  items: TextHit[];
  total: number;
  terms: string[];
  coverage: { pdf_pages: number; sei_texts: number; sei_without_text: number };
}

export interface SeiText {
  id: string;
  item_id: string;
  html: string;
  text: string;
  sha256: string;
  source_url: string;
  fetched_at: number;
  expires_at: number;
  saved: boolean;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, init);
  } catch {
    throw new Error(
      'Não foi possível conectar ao servidor. Verifique se a aplicação está em execução.',
    );
  }
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* handled below */
    }
    if (Array.isArray(detail))
      detail = detail.map((d: { msg?: string }) => d.msg || 'Campo inválido.').join(' ');
    throw new Error(
      typeof detail === 'string'
        ? detail
        : `Não foi possível concluir a operação (${response.status}).`,
    );
  }
  return response.json();
}

export function json(method: string, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
}

export const statusName: Record<string, string> = {
  queued: 'Na fila',
  running: 'Em leitura',
  completed: 'Leitura concluída',
  partial: 'Leitura parcial',
  failed: 'Falha de leitura',
};
