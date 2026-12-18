import { Component, lazy, Suspense, type ComponentPropsWithRef, type ReactNode } from 'react';
import type { VideoChapter } from '../pages/Home';

const EnhancedPlayer = lazy(() => import('./EnhancedPlayer'));

class PlayerBoundary extends Component<{ children: ReactNode; fallback: ReactNode }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <>
        <p role="status">Using browser controls because the enhanced player could not load.</p>
        {this.props.fallback}
      </>
    );
  }
}

type Props = ComponentPropsWithRef<'video'> & { chapters?: VideoChapter[]; preview?: string };

export default function PlaybackSurface({ chapters, preview, ...media }: Props) {
  const native = <video {...media} controls />;
  if (localStorage.getItem('channelvault.player') === 'native') return native;

  return (
    <PlayerBoundary fallback={native}>
      <Suspense fallback={<p role="status">Loading player…</p>}>
        <EnhancedPlayer chapters={chapters} preview={preview} {...media} />
      </Suspense>
    </PlayerBoundary>
  );
}
