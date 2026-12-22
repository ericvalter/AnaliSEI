import { useEffect, useRef, useState } from 'react';
import { getDocument, GlobalWorkerOptions, type PDFDocumentProxy } from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import { LoaderCircle } from 'lucide-react';

GlobalWorkerOptions.workerSrc = workerUrl;

export function PdfReader({ url, page, zoom }: { url: string; page: number; zoom: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setPdf(null);
    setError('');
    setLoading(true);
    const task = getDocument({ url });
    let active = true;
    task.promise
      .then((value) => {
        if (active) setPdf(value);
      })
      .catch(() => {
        if (active) {
          setError('Não foi possível exibir o PDF. Abra o original para conferir.');
          setLoading(false);
        }
      });
    return () => {
      active = false;
      void task.destroy();
    };
  }, [url]);

  useEffect(() => {
    if (!pdf || !canvas.current) return;
    let active = true;
    let renderTask:
      ReturnType<Awaited<ReturnType<PDFDocumentProxy['getPage']>>['render']> | undefined;
    setLoading(true);
    setError('');
    pdf
      .getPage(page)
      .then((p) => {
        if (!active || !canvas.current) return;
        const viewport = p.getViewport({ scale: 1.15 * zoom });
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const element = canvas.current;
        element.width = Math.floor(viewport.width * ratio);
        element.height = Math.floor(viewport.height * ratio);
        element.style.width = `${viewport.width}px`;
        element.style.height = `${viewport.height}px`;
        renderTask = p.render({ canvas: element, viewport, transform: [ratio, 0, 0, ratio, 0, 0] });
        return renderTask.promise;
      })
      .then(() => {
        if (active) setLoading(false);
      })
      .catch((error) => {
        if (active && error?.name !== 'RenderingCancelledException') {
          setError('Não foi possível renderizar esta página.');
          setLoading(false);
        }
      });
    return () => {
      active = false;
      renderTask?.cancel();
    };
  }, [pdf, page, zoom]);

  return (
    <div className="pdf-sheet-wrap">
      {loading && (
        <div className="pdf-loading" role="status">
          <LoaderCircle className="spin" size={20} /> Carregando página…
        </div>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <canvas
        ref={canvas}
        className="pdf-sheet"
        aria-label={`Original do documento, página ${page}`}
      />
    </div>
  );
}
