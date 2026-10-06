/** ANTENNA (not LibreChat): whether the antenna panel is open (kept in the browser). */
import { createStorageAtom } from '~/store/jotai-utils';

export const antennaPanelOpen = createStorageAtom<boolean>('antenna:antennaPanelOpen', true);
