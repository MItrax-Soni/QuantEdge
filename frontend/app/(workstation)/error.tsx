"use client";

import { ErrorNote, PageHeader } from "@/components/qe/common";

export default function WorkstationError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="space-y-4">
      <PageHeader title="This view failed to render" description="The error has not been hidden; retry, or navigate to another section." />
      <ErrorNote error={error} onRetry={reset} />
    </div>
  );
}
