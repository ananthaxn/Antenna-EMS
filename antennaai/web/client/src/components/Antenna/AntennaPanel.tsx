/**
 * ANTENNA (not LibreChat): the antenna panel on the right of a chat.
 *
 * It opens in the same resizable slot LibreChat uses for artifacts and
 * shows the chat's design: pick or create a design, zoom and pan the
 * drawing of its build, see the last run's metrics, and (in a project)
 * see and add the project's documents. The drawing refreshes by itself
 * when a reply finishes.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useRecoilValue } from 'recoil';
import { useSetAtom } from 'jotai';
import {
  Antenna as AntennaIcon,
  FileText,
  Maximize2,
  Plus,
  RefreshCw,
  Trash2,
  Upload,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { cn } from '~/utils';
import store from '~/store';
import {
  DESIGN_TYPES,
  isRealConversation,
  previewUrl,
  type DesignState,
  type DesignType,
  useAntennaState,
  useCreateDesign,
  useDeleteDocument,
  useDesignState,
  usePickDesign,
  useUploadDocuments,
} from './api';
import { antennaPanelOpen } from './state';

const iconButton =
  'inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-text-secondary transition-colors hover:bg-surface-hover hover:text-text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-text-primary disabled:opacity-40';

/** The first non-null value of the metric pair, or null. */
const firstMetric = (
  metrics: Record<string, number | null> | null | undefined,
  keys: [string, string],
): number | null => {
  if (!metrics) return null;
  for (const key of keys) {
    const value = metrics[key];
    if (value != null) return value;
  }
  return null;
};

const fmtMetric = (value: number | null, digits: number, unit: string) =>
  value == null || Number.isNaN(value) ? '—' : `${value.toFixed(digits)}${unit ? ` ${unit}` : ''}`;

export default function AntennaPanel() {
  const conversation = useRecoilValue(store.conversationByIndex(0));
  const isSubmitting = useRecoilValue(store.isSubmittingFamily(0));
  const setOpen = useSetAtom(antennaPanelOpen);
  const conversationId = conversation?.conversationId ?? null;
  const projectId = (conversation as { chatProjectId?: string | null } | null)?.chatProjectId ?? null;

  const state = useAntennaState(conversationId, projectId);
  const design = state.data?.design ?? null;

  /** redraw after every reply: the agent may have changed the design */
  const [version, setVersion] = useState(0);
  const wasSubmitting = useRef(isSubmitting);
  useEffect(() => {
    if (wasSubmitting.current && !isSubmitting) {
      setVersion((v) => v + 1);
      state.refetch();
    }
    wasSubmitting.current = isSubmitting;
  }, [isSubmitting, state]);

  const designState = useDesignState(design, version).data ?? state.data?.designState ?? null;

  const pick = usePickDesign();
  const create = useCreateDesign();
  const [naming, setNaming] = useState(false);
  const [newName, setNewName] = useState('');
  const [newType, setNewType] = useState<DesignType>('patch');

  const chooseDesign = useCallback(
    (name: string | null) =>
      pick.mutate({ design: name, conversationId, projectId: state.data?.project?.id ?? projectId }),
    [pick, conversationId, projectId, state.data?.project?.id],
  );

  const submitNewDesign = async () => {
    const name = newName.trim();
    if (!name) return;
    try {
      const made = await create.mutateAsync({ name, type: newType });
      setNaming(false);
      setNewName('');
      chooseDesign(made.name);
    } catch {
      /* the error is shown below the field */
    }
  };

  const designs = state.data?.designs ?? [];
  const projectDesigns = state.data?.project?.designs ?? [];
  const ordered = [...projectDesigns, ...designs.filter((d) => !projectDesigns.includes(d))];

  return (
    <div className="flex h-full flex-col bg-surface-primary text-text-primary">
      <div className="flex items-center gap-2 border-b border-border-light px-3 py-2">
        <AntennaIcon className="size-4 shrink-0 text-text-secondary" aria-hidden="true" />
        <span className="text-sm font-semibold">Antenna</span>
        <select
          aria-label="Design for this chat"
          className="ml-1 h-8 min-w-0 flex-1 truncate rounded-lg border border-border-light bg-surface-secondary px-2 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-text-primary"
          value={design ?? ''}
          onChange={(e) => chooseDesign(e.target.value || null)}
          disabled={pick.isLoading}
        >
          <option value="">No design (quick chat)</option>
          {projectDesigns.length > 0 && (
            <optgroup label="This project">
              {projectDesigns.map((d) => (
                <option key={`p-${d}`} value={d}>
                  {d}
                </option>
              ))}
            </optgroup>
          )}
          <optgroup label={projectDesigns.length > 0 ? 'Other designs' : 'Designs'}>
            {ordered
              .filter((d) => !projectDesigns.includes(d))
              .map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
          </optgroup>
        </select>
        <button
          type="button"
          className={iconButton}
          aria-label="New design"
          title="New design"
          onClick={() => setNaming((v) => !v)}
        >
          <Plus className="size-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          className={iconButton}
          aria-label="Redraw the antenna"
          title="Redraw"
          onClick={() => {
            setVersion((v) => v + 1);
            state.refetch();
          }}
          disabled={!design}
        >
          <RefreshCw className="size-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          className={iconButton}
          aria-label="Close the antenna panel"
          title="Close"
          onClick={() => setOpen(false)}
        >
          <X className="size-4" aria-hidden="true" />
        </button>
      </div>

      {naming && (
        <form
          className="flex items-center gap-2 border-b border-border-light px-3 py-2"
          onSubmit={(e) => {
            e.preventDefault();
            submitNewDesign();
          }}
        >
          <input
            autoFocus
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="New design name, e.g. 10 GHz patch"
            aria-label="New design name"
            className="h-8 min-w-0 flex-1 rounded-lg border border-border-light bg-surface-secondary px-2 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-text-primary"
          />
          <select
            value={newType}
            onChange={(e) => setNewType(e.target.value as DesignType)}
            aria-label="New design type"
            className="h-8 shrink-0 rounded-lg border border-border-light bg-surface-secondary px-1.5 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-text-primary"
          >
            {DESIGN_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
          <button
            type="submit"
            className="h-8 rounded-lg bg-surface-submit px-3 text-sm font-medium text-white disabled:opacity-50"
            disabled={!newName.trim() || create.isLoading}
          >
            Create
          </button>
          {create.isError && (
            <span role="alert" className="text-xs text-text-destructive">
              {(create.error as Error).message}
            </span>
          )}
        </form>
      )}

      <div className="relative min-h-0 flex-1">
        {design ? (
          <Drawing src={previewUrl(design, version)} resetKey={design} />
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-8 text-center">
            <AntennaIcon className="size-8 text-text-tertiary" aria-hidden="true" />
            <p className="text-sm text-text-secondary">
              This chat has no design. Pick one above, or create a new one, to design an antenna.
              Or just ask in chat — ask for a patch antenna and it will be drawn here.
            </p>
          </div>
        )}
      </div>

      {design && <MetricsStrip state={designState} />}

      {state.data?.project && (
        <Documents projectId={state.data.project.id} documents={state.data.documents} />
      )}
      {!isRealConversation(conversationId) && design && (
        <p className="border-t border-border-light px-3 py-1.5 text-xs text-text-tertiary">
          Your next new chat will work on {design}.
        </p>
      )}
    </div>
  );
}

/** A compact read of the design's state: what it is, what it aims at,
 *  and what the last run measured. Absent numbers show as “—”. */
function MetricsStrip({ state }: { state: DesignState | null }) {
  if (!state) {
    return null;
  }
  const metrics = state.last_metrics ?? null;
  const target = (state.target ?? {}) as { freq_ghz?: number | string | null };
  const targetFreq =
    target.freq_ghz == null
      ? '—'
      : typeof target.freq_ghz === 'number'
        ? `${target.freq_ghz} GHz`
        : String(target.freq_ghz);
  const paramCount = state.params ? Object.keys(state.params).length : 0;
  const cells: Array<[string, string]> = [
    ['Type', state.type || '—'],
    ['Params', String(paramCount)],
    ['Target', targetFreq],
    ['Runs', String(state.runs ?? 0)],
    ['S11', fmtMetric(firstMetric(metrics, ['min_s11_dB', 'best_s11_dB']), 1, 'dB')],
    ['Gain', fmtMetric(firstMetric(metrics, ['realized_gain_dBi', 'realized_gain_dBi_midband']), 1, 'dBi')],
    ['VSWR', fmtMetric(firstMetric(metrics, ['vswr', 'vswr_at_res']), 2, '')],
    ['f_res', fmtMetric(firstMetric(metrics, ['resonance_ghz', 'best_s11_freq_ghz']), 2, 'GHz')],
  ];
  return (
    <div
      className="flex flex-wrap items-center gap-x-4 gap-y-0.5 border-b border-border-light px-3 py-1.5 text-xs text-text-secondary"
      aria-label="Antenna metrics"
    >
      {cells.map(([label, value]) => (
        <span key={label} className="whitespace-nowrap">
          <span className="text-text-tertiary">{label}</span>{' '}
          <span className="font-medium tabular-nums text-text-primary">{value}</span>
        </span>
      ))}
    </div>
  );
}

/** The rendered build view: wheel to zoom, drag to pan, double-click to fit. */
function Drawing({ src, resetKey }: { src: string; resetKey: string }) {
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const drag = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    setScale(1);
    setOffset({ x: 0, y: 0 });
  }, [resetKey]);
  useEffect(() => setStatus('loading'), [src]);

  const zoom = (factor: number) => setScale((s) => Math.min(20, Math.max(0.2, s * factor)));

  return (
    <div
      className="absolute inset-0 cursor-grab overflow-hidden bg-white active:cursor-grabbing dark:bg-surface-secondary"
      onWheel={(e) => zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15)}
      onMouseDown={(e) => {
        drag.current = { x: e.clientX - offset.x, y: e.clientY - offset.y };
      }}
      onMouseMove={(e) => {
        if (drag.current) setOffset({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y });
      }}
      onMouseUp={() => (drag.current = null)}
      onMouseLeave={() => (drag.current = null)}
      onDoubleClick={() => {
        setScale(1);
        setOffset({ x: 0, y: 0 });
      }}
    >
      <img
        src={src}
        alt="Antenna build view"
        draggable={false}
        onLoad={() => setStatus('ready')}
        onError={() => setStatus('error')}
        className={cn('h-full w-full select-none object-contain', status === 'error' && 'invisible')}
        style={{
          transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})`,
          transformOrigin: 'center',
        }}
      />
      {status === 'loading' && (
        <p className="absolute inset-x-0 top-3 text-center text-xs text-text-secondary">
          Drawing the antenna…
        </p>
      )}
      {status === 'error' && (
        <p className="absolute inset-x-6 top-1/3 text-center text-sm text-text-secondary">
          The antenna could not be drawn. Ask for it to be rendered again in chat; the design
          itself is fine.
        </p>
      )}
      <div className="absolute bottom-3 right-3 flex gap-1 rounded-lg border border-border-light bg-surface-primary p-1 shadow-sm">
        <button type="button" className={iconButton} aria-label="Zoom in" onClick={() => zoom(1.25)}>
          <ZoomIn className="size-4" aria-hidden="true" />
        </button>
        <button type="button" className={iconButton} aria-label="Zoom out" onClick={() => zoom(0.8)}>
          <ZoomOut className="size-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          className={iconButton}
          aria-label="Fit the view"
          onClick={() => {
            setScale(1);
            setOffset({ x: 0, y: 0 });
          }}
        >
          <Maximize2 className="size-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

function Documents({
  projectId,
  documents,
}: {
  projectId: string;
  documents: Array<{ id: string; filename: string; kind: string }>;
}) {
  const upload = useUploadDocuments(projectId);
  const remove = useDeleteDocument();
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="max-h-[35%] shrink-0 overflow-y-auto border-t border-border-light px-3 py-2">
      <div className="mb-1 flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-text-secondary">
          Project documents ({documents.length})
        </span>
        <button
          type="button"
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-text-secondary hover:bg-surface-hover hover:text-text-primary"
          onClick={() => input.current?.click()}
          disabled={upload.isLoading}
        >
          <Upload className="size-3.5" aria-hidden="true" /> {upload.isLoading ? 'Adding…' : 'Add'}
        </button>
        <input
          ref={input}
          type="file"
          multiple
          className="hidden"
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            if (files.length) upload.mutate(files);
            e.target.value = '';
          }}
        />
      </div>
      {documents.length === 0 ? (
        <p className="text-xs text-text-tertiary">
          None yet. Files you attach to chats in this project are added here too.
        </p>
      ) : (
        <ul className="flex flex-col gap-0.5">
          {documents.map((d) => (
            <li key={d.id} className="group flex items-center gap-2 rounded-md px-1 py-1 text-sm hover:bg-surface-hover">
              <FileText className="size-4 shrink-0 text-text-secondary" aria-hidden="true" />
              <span className="min-w-0 flex-1 truncate" title={d.filename}>
                {d.filename}
              </span>
              <span className="text-xs text-text-tertiary">{d.kind}</span>
              <button
                type="button"
                aria-label={`Remove ${d.filename}`}
                className="hidden rounded p-0.5 text-text-tertiary hover:text-text-destructive group-hover:block"
                onClick={() => remove.mutate(d.id)}
              >
                <Trash2 className="size-3.5" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {upload.isError && (
        <p role="alert" className="mt-1 text-xs text-text-destructive">
          {(upload.error as Error).message}
        </p>
      )}
    </div>
  );
}
