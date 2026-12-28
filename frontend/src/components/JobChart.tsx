import { useState } from 'react';
import { createPortal } from 'react-dom';
import type { Step } from '../functions/jobLog';

type Props = { steps: Step[]; started: number; select: (index: number) => void };

// Draw directly into a blank frame. No log text is parsed as HTML or script.
export default function JobChart({ steps, started, select }: Props) {
  const [body, setBody] = useState<HTMLElement | null>(null);
  const [hover, setHover] = useState<number>();
  const focus = hover === undefined ? undefined : steps[hover];
  const lengths = steps.map(({ entries }) => Math.max(0, entries.at(-1)!.at - entries[0].at));
  const max = Math.max(1, ...lengths, ...steps.map(s => s.entries.at(-1)?.seconds ?? 0));
  return (
    <div className="cv-job-chart">
      <small>
        {focus
          ? '+' + (focus.entries[0].at - started) + 's · ' + focus.name + ' · ' + focus.result
          : 'Step times · Teal shows scheduled pauses · Amber marks issues'}
      </small>
      <iframe
        srcDoc="<!doctype html><body></body>"
        title="Interactive job steps"
        sandbox="allow-same-origin"
        onLoad={e => setBody(e.currentTarget.contentDocument?.body ?? null)}
      />
      {body &&
        createPortal(
          <>
            <style>{`
       html,body{margin:0;background:transparent;color-scheme:dark light}
       div{display:flex;gap:3px;height:38px;align-items:end;overflow-x:auto;scrollbar-width:thin}
       button{flex:1 0 5px;height:100%;display:flex;align-items:end;padding:0;border:0;cursor:pointer;background:transparent}
       span{width:100%;border-radius:3px 3px 0 0;background:#9386f4}
       .issue{background:#ed9857}
       .pause{background:#41b9ac}
       button:hover span,button:focus span{box-shadow:inset 0 0 0 2px #fff9;filter:brightness(1.15)}
     `}</style>
            <div>
              {steps.map((step, i) => {
                const pause = step.entries.at(-1)?.seconds;
                return (
                  <button
                    key={i}
                    aria-label={step.name + ' ' + step.result}
                    onFocus={() => setHover(i)}
                    onBlur={() => setHover(undefined)}
                    onMouseEnter={() => setHover(i)}
                    onMouseLeave={() => setHover(undefined)}
                    onClick={() => select(i)}
                  >
                    <span
                      className={step.problem ? 'issue' : pause ? 'pause' : ''}
                      style={{ height: 28 + (62 * (pause ?? lengths[i])) / max + '%' }}
                    />
                  </button>
                );
              })}
            </div>
          </>,
          body,
        )}
    </div>
  );
}
