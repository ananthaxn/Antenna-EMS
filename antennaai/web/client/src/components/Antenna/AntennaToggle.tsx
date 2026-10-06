/** ANTENNA (not LibreChat): the header button that shows or hides the antenna panel. */
import { useAtom } from 'jotai';
import { Antenna as AntennaIcon } from 'lucide-react';
import { TooltipAnchor } from '@librechat/client';
import { cn } from '~/utils';
import { antennaPanelOpen } from './state';

export default function AntennaToggle() {
  const [open, setOpen] = useAtom(antennaPanelOpen);
  const label = open ? 'Hide the antenna' : 'Show the antenna';
  return (
    <TooltipAnchor
      description={label}
      render={
        <button
          type="button"
          aria-label={label}
          aria-pressed={open}
          onClick={() => setOpen(!open)}
          className={cn(
            'inline-flex size-10 items-center justify-center rounded-xl border border-border-light text-text-primary transition-colors hover:bg-surface-hover',
            open ? 'bg-surface-active-alt' : 'bg-presentation',
          )}
        >
          <AntennaIcon className="size-5" aria-hidden="true" />
        </button>
      }
    />
  );
}
