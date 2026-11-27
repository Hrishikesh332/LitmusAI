"use client";

import { useState } from "react";
import { ApiError, cancelRun } from "@/lib/api";

export default function CancelRun({ runId }: { runId: string }) {
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function cancel() {
    if (cancelling) return;
    setCancelling(true);
    setError(null);
    try {
      await cancelRun(runId);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "The agent isn’t answering. Try again.");
      setCancelling(false);
    }
  }

  return (
    <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2">
      <button
        type="button"
        onClick={() => void cancel()}
        disabled={cancelling}
        className="inline-flex h-10 cursor-pointer items-center rounded-md border border-line/20 bg-card px-4 text-sm font-medium text-ink transition-colors duration-200 hover:border-rust hover:text-rust disabled:cursor-default disabled:opacity-60"
      >
        {cancelling ? "Cancelling" : "Cancel run"}
      </button>
      <p role="alert" className="text-sm text-rust">
        {error}
      </p>
    </div>
  );
}
