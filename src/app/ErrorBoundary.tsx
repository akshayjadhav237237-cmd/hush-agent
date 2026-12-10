import React from 'react';

interface State {
  error: Error | null;
}

/** Shows a readable message instead of a blank page if a view throws while rendering. */
export class ErrorBoundary extends React.Component<React.PropsWithChildren, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  render(): React.ReactNode {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="mx-auto mt-24 max-w-xl rounded-[28px] border border-danger/40 bg-surface p-6 text-sm">
        <p className="section-label mb-2 !text-danger">[ SOMETHING WENT WRONG ]</p>
        <p className="text-text">The control panel hit an unexpected error: {this.state.error.message}</p>
        <button
          className="mt-4 rounded-full border border-white/15 bg-white/5 px-4 py-2 hover:bg-white/10"
          onClick={() => window.location.reload()}
        >
          Reload
        </button>
      </div>
    );
  }
}
