/**
 * ANTENNA (not LibreChat): calls to Antenna Studio's own routes, /api/antenna/*.
 * The antenna panel and the project page's designs and documents use them.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiBaseUrl } from 'librechat-data-provider';

export interface AntennaDocument {
  id: string;
  filename: string;
  kind: string;
}

export interface AntennaState {
  conversationId: string | null;
  project: { id: string; slug?: string; name: string; designs: string[] } | null;
  design: string | null;
  designs: string[];
  documents: AntennaDocument[];
  designState?: DesignState | null;
}

export interface DesignState {
  name: string;
  type: string;
  params: Record<string, unknown>;
  target: Record<string, unknown>;
  runs: number;
  render_version?: number;
  last_metrics?: Record<string, number | null> | null;
  last_run_tag?: string | null;
}

export type DesignType = 'patch' | 'dipole' | 'vivaldi' | 'horn';

export const DESIGN_TYPES: DesignType[] = ['patch', 'dipole', 'vivaldi', 'horn'];

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`, {
    credentials: 'include',
    ...init,
    headers: init?.body instanceof FormData ? init?.headers : {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let message = `${response.status}`;
    try {
      const body = await response.json();
      message = body.detail ?? body.message ?? message;
    } catch {
      /* the status is the message */
    }
    throw new Error(String(message));
  }
  return (await response.json()) as T;
}

export const isRealConversation = (id?: string | null) =>
  id != null && id !== '' && id !== 'new' && id !== 'NEW_CONVO';

export function useAntennaState(conversationId?: string | null, projectId?: string | null) {
  const convo = isRealConversation(conversationId) ? conversationId : null;
  const params = new URLSearchParams();
  if (convo) params.set('conversationId', convo);
  if (projectId) params.set('projectId', projectId);
  return useQuery<AntennaState>({
    queryKey: ['antenna', 'state', convo ?? '', projectId ?? ''],
    queryFn: () => call<AntennaState>(`/api/antenna/state?${params.toString()}`),
    refetchOnWindowFocus: false,
  });
}

export function useDesignState(design: string | null, version: number) {
  return useQuery<DesignState>({
    queryKey: ['antenna', 'design', design ?? '', version],
    queryFn: () =>
      call<DesignState>(`/api/antenna/designs/${encodeURIComponent(design ?? '')}/state`),
    enabled: design != null && design !== '',
    refetchOnWindowFocus: false,
  });
}

export function usePickDesign() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { design: string | null; conversationId?: string | null; projectId?: string | null }) =>
      call<AntennaState>('/api/antenna/design', {
        method: 'POST',
        body: JSON.stringify({
          ...body,
          conversationId: isRealConversation(body.conversationId) ? body.conversationId : null,
        }),
      }),
    onSuccess: () => queryClient.invalidateQueries(['antenna']),
  });
}

export function useCreateDesign() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; type: DesignType }) =>
      call<{ name: string; type: string; path: string }>('/api/antenna/designs', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: () => queryClient.invalidateQueries(['antenna']),
  });
}

export function useUploadDocuments(projectId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (files: File[]) => {
      const form = new FormData();
      files.forEach((file) => form.append('files', file));
      return call<AntennaDocument[]>(
        `/api/antenna/projects/${encodeURIComponent(projectId ?? '')}/documents`,
        { method: 'POST', body: form },
      );
    },
    onSuccess: () => queryClient.invalidateQueries(['antenna']),
  });
}

export function useDeleteDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (documentId: string) =>
      call<{ ok: boolean }>(`/api/antenna/documents/${encodeURIComponent(documentId)}`, {
        method: 'DELETE',
      }),
    onSuccess: () => queryClient.invalidateQueries(['antenna']),
  });
}

/** The drawing is the design's rendered build view; `version` only busts
 *  the image cache after each reply (the render itself is deterministic). */
export const previewUrl = (design: string, version: number) =>
  `${apiBaseUrl()}/api/antenna/designs/${encodeURIComponent(design)}/preview.svg?v=${version}`;
