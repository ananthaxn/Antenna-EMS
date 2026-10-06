/**
 * ANTENNA (not LibreChat): a project's designs and documents, shown on the
 * project page under LibreChat's "New chat in …" button.
 *
 * Designs: the antennas this project works on; the one marked "used by
 * new chats" is where a new chat in the project starts. Documents:
 * datasheets and notes every chat in the project can read; they are
 * indexed into the project's knowledge graph, and datasheets also go into
 * the parts inbox so the agent can place them.
 */
import { useRef, useState } from 'react';
import { Antenna as AntennaIcon, FileText, Plus, Trash2, Upload } from 'lucide-react';
import { cn } from '~/utils';
import {
  DESIGN_TYPES,
  type DesignType,
  useAntennaState,
  useCreateDesign,
  useDeleteDocument,
  usePickDesign,
  useUploadDocuments,
} from './api';

export default function ProjectResources({ projectId }: { projectId: string }) {
  const state = useAntennaState(null, projectId);
  const pick = usePickDesign();
  const create = useCreateDesign();
  const upload = useUploadDocuments(projectId);
  const remove = useDeleteDocument();
  const input = useRef<HTMLInputElement>(null);
  const [newName, setNewName] = useState('');
  const [newType, setNewType] = useState<DesignType>('patch');
  const [linking, setLinking] = useState('');

  const project = state.data?.project;
  const projectDesigns = project?.designs ?? [];
  const active = state.data?.design ?? null;
  const others = (state.data?.designs ?? []).filter((d) => !projectDesigns.includes(d));
  const documents = state.data?.documents ?? [];

  const addDesign = async () => {
    const name = newName.trim();
    if (!name) return;
    try {
      await create.mutateAsync({ name, type: newType });
      setNewName('');
      pick.mutate({ design: name, projectId });
    } catch {
      /* shown below */
    }
  };

  return (
    <div className="mt-6 grid gap-4 md:grid-cols-2">
      <section className="rounded-2xl border border-border-light bg-surface-secondary p-4">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-medium text-text-primary">
          <AntennaIcon className="size-4 text-text-secondary" aria-hidden="true" />
          Designs <span className="tabular-nums text-text-secondary">{projectDesigns.length}</span>
        </h2>
        {projectDesigns.length === 0 ? (
          <p className="mb-3 text-sm text-text-secondary">
            No design yet. Create one, or add an existing design, so chats in this project can draw
            an antenna.
          </p>
        ) : (
          <ul className="mb-3 flex flex-col gap-1">
            {projectDesigns.map((d) => (
              <li key={d} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-surface-hover">
                <span className="min-w-0 flex-1 truncate">{d}</span>
                {d === active ? (
                  <span className="text-xs text-text-secondary">used by new chats</span>
                ) : (
                  <button
                    type="button"
                    className="text-xs text-text-secondary underline-offset-2 hover:text-text-primary hover:underline"
                    onClick={() => pick.mutate({ design: d, projectId })}
                  >
                    Use for new chats
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            addDesign();
          }}
        >
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="New design name"
            aria-label="New design name"
            className="h-9 min-w-0 flex-1 rounded-lg border border-border-light bg-surface-primary px-2.5 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-text-primary"
          />
          <select
            value={newType}
            onChange={(e) => setNewType(e.target.value as DesignType)}
            aria-label="New design type"
            className="h-9 rounded-lg border border-border-light bg-surface-primary px-2 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-text-primary"
          >
            {DESIGN_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={!newName.trim() || create.isLoading}
            className="inline-flex h-9 items-center gap-1 rounded-lg border border-border-light px-3 text-sm text-text-primary hover:bg-surface-hover disabled:opacity-50"
          >
            <Plus className="size-4" aria-hidden="true" /> Create
          </button>
        </form>
        {others.length > 0 && (
          <div className="mt-2 flex gap-2">
            <select
              value={linking}
              onChange={(e) => setLinking(e.target.value)}
              aria-label="Add an existing design"
              className="h-9 min-w-0 flex-1 rounded-lg border border-border-light bg-surface-primary px-2 text-sm text-text-primary"
            >
              <option value="">Add an existing design…</option>
              {others.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!linking}
              onClick={() => {
                pick.mutate({ design: linking, projectId });
                setLinking('');
              }}
              className="h-9 rounded-lg border border-border-light px-3 text-sm text-text-primary hover:bg-surface-hover disabled:opacity-50"
            >
              Add
            </button>
          </div>
        )}
        {create.isError && (
          <p role="alert" className="mt-2 text-xs text-text-destructive">
            {(create.error as Error).message}
          </p>
        )}
      </section>

      <section className="rounded-2xl border border-border-light bg-surface-secondary p-4">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-medium text-text-primary">
            <FileText className="size-4 text-text-secondary" aria-hidden="true" />
            Documents <span className="tabular-nums text-text-secondary">{documents.length}</span>
          </h2>
          <button
            type="button"
            onClick={() => input.current?.click()}
            disabled={upload.isLoading}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-border-light px-2.5 text-sm text-text-primary hover:bg-surface-hover disabled:opacity-50"
          >
            <Upload className="size-4" aria-hidden="true" /> {upload.isLoading ? 'Adding…' : 'Add files'}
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
          <p className="text-sm text-text-secondary">
            Datasheets, pin files and notes for this project. Every chat in the project can read
            them.
          </p>
        ) : (
          <ul className="flex max-h-64 flex-col gap-0.5 overflow-y-auto">
            {documents.map((d) => (
              <li
                key={d.id}
                className={cn('group flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-surface-hover')}
              >
                <FileText className="size-4 shrink-0 text-text-secondary" aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate" title={d.filename}>
                  {d.filename}
                </span>
                <span className="text-xs text-text-tertiary">{d.kind}</span>
                <button
                  type="button"
                  aria-label={`Remove ${d.filename}`}
                  onClick={() => remove.mutate(d.id)}
                  className="rounded p-0.5 text-text-tertiary opacity-0 hover:text-text-destructive group-hover:opacity-100"
                >
                  <Trash2 className="size-3.5" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
        {upload.isError && (
          <p role="alert" className="mt-2 text-xs text-text-destructive">
            {(upload.error as Error).message}
          </p>
        )}
      </section>
    </div>
  );
}
