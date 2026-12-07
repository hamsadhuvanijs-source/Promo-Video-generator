"use client";

import { useCallback, useEffect, useState } from "react";

const API_URL = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

type BatchProduct = {
  id: string;
  sno: string;
  product_name: string;
  product: Record<string, unknown>;
  image_files: string[];
  status: string;
  stage: string;
  progress: number;
  error?: string | null;
  storyboard?: Record<string, unknown> | null;
  palette?: Record<string, unknown> | null;
  history_id?: string | null;
  video_filename?: string | null;
};

type BatchData = {
  id: string;
  name: string;
  status: string;
  products: BatchProduct[];
  summary: {
    total: number;
    queued: number;
    generating_storyboards: number;
    ready_for_review: number;
    rendering: number;
    completed: number;
    failed: number;
  };
};

type ReviewItem = {
  id: string;
  sno: string;
  product: Record<string, unknown>;
  storyboard: Record<string, unknown>;
  palette: Record<string, unknown>;
};

export default function BatchWorkspace({
  batchId,
  onReview,
  onNewBatch,
  onFinishBatch,
  onHistoryRefresh,
  onOpenVideo,
}: {
  batchId: string;
  onReview: (item: ReviewItem) => void;
  onNewBatch: () => void;
  onFinishBatch: () => void;
  onHistoryRefresh: () => void;
  onOpenVideo: (historyId: string) => void;
}) {
  const [batch, setBatch] = useState<BatchData | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [lastCompletedCount, setLastCompletedCount] = useState(0);

  const refreshBatch = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/batches/${encodeURIComponent(batchId)}`, { cache: "no-store" });
      if (!response.ok) {
        const result = await response.json().catch(() => ({}));
        throw new Error(result.detail || "Could not refresh this batch.");
      }
      const result = await response.json();
      setBatch(result.batch);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not refresh this batch.");
    } finally {
      setLoading(false);
    }
  }, [batchId]);

  useEffect(() => {
    void refreshBatch();
    const timer = window.setInterval(() => { void refreshBatch(); }, 1800);
    return () => window.clearInterval(timer);
  }, [refreshBatch]);

  useEffect(() => {
    if (batch && batch.summary.completed > lastCompletedCount) {
      setLastCompletedCount(batch.summary.completed);
      onHistoryRefresh();
    }
  }, [batch, lastCompletedCount, onHistoryRefresh]);

  const statusLabel = (status: string) => ({
    queued: "Queued",
    generating_storyboard: "Generating storyboard",
    storyboard_ready: "Ready for review",
    rendering: "Rendering video",
    completed: "Video ready",
    failed: "Failed",
  }[status] || status.replace(/_/g, " "));

  const statusClass = (status: string) => ({
    queued: "queued",
    generating_storyboard: "working",
    storyboard_ready: "ready",
    rendering: "working",
    completed: "complete",
    failed: "failed",
  }[status] || "queued");

  const batchProgress = batch && batch.products.length
    ? Math.round(batch.products.reduce((sum, item) => {
        if (item.status === "completed") return sum + 100;
        if (item.status === "failed") return sum + 100;
        if (item.status === "storyboard_ready") return sum + 50;
        if (item.status === "rendering") return sum + 50 + Math.max(0, Math.min(100, item.progress)) * 0.5;
        if (item.status === "generating_storyboard") return sum + Math.max(0, Math.min(100, item.progress)) * 0.5;
        return sum;
      }, 0) / batch.products.length)
    : 0;

  return (
    <div className="batch-workspace">
      <div className="batch-workspace-heading">
        <div>
          <span className="topbar-eyebrow">BATCH PROJECT</span>
          <h2>{batch?.name || "Product batch"}</h2>
        </div>
        <div className="batch-heading-actions">
          <button className="topbar-new-button" type="button" onClick={onNewBatch}>＋ New batch</button>
          {batch && batch.products.length > 0 && batch.products.every((item) => item.status === "completed" || item.status === "failed") && (
            <button className="batch-finish-button" type="button" onClick={onFinishBatch}>Finish batch</button>
          )}
        </div>
      </div>

      {error && <div className="studio-error">{error}</div>}
      {loading && !batch && <p className="batch-muted">Loading batch progress…</p>}

      {batch && (
        <>
          <section className="batch-overall-progress" aria-label="Overall batch progress">
            <div className="batch-overall-progress-heading">
              <strong>Overall batch progress</strong>
              <strong>{batchProgress}%</strong>
            </div>
            <div className="batch-progress-track batch-overall-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={batchProgress}>
              <span style={{ width: `${batchProgress}%` }} />
            </div>
            <p>{batch.summary.completed} of {batch.summary.total} videos completed</p>
          </section>

          <div className="batch-summary-grid">
            <div><strong>{batch.summary.total}</strong><span>Products</span></div>
            <div><strong>{batch.summary.generating_storyboards + batch.summary.queued}</strong><span>Storyboards processing</span></div>
            <div><strong>{batch.summary.ready_for_review}</strong><span>Ready for review</span></div>
            <div><strong>{batch.summary.rendering}</strong><span>Rendering</span></div>
            <div><strong>{batch.summary.completed}</strong><span>Videos ready</span></div>
            <div><strong>{batch.summary.failed}</strong><span>Failed</span></div>
          </div>

          <div className="batch-product-list">
            {batch.products.map((item) => (
              <article className="batch-product-card" key={item.id}>
                <div className="batch-product-main">
                  <div className="batch-product-number">{item.sno}</div>
                  <div className="batch-product-copy">
                    <h3>{item.product_name}</h3>
                    <span className={`batch-status ${statusClass(item.status)}`}>{statusLabel(item.status)}</span>
                    <p>{item.stage}</p>
                    {(item.status === "generating_storyboard" || item.status === "rendering") && (
                      <div className="batch-individual-progress">
                        <div className="batch-individual-progress-label">
                          <span>{item.stage}</span>
                          <strong>{Math.max(0, Math.min(100, item.progress))}%</strong>
                        </div>
                        <div className="batch-progress-track" role="progressbar" aria-label={`${item.product_name} progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={item.progress}>
                          <span style={{ width: `${Math.max(0, Math.min(100, item.progress))}%` }} />
                        </div>
                      </div>
                    )}
                    {item.error && <p className="batch-product-error">{item.error}</p>}
                  </div>
                </div>
                <div className="batch-product-actions">
                  {item.status === "completed" && item.history_id && (
                    <button className="generate-video-button" type="button" onClick={() => onOpenVideo(item.history_id!)}>
                      Open video
                    </button>
                  )}
                  {(item.status === "storyboard_ready" || item.status === "failed") && item.storyboard && (
                    <button
                      className="generate-video-button"
                      type="button"
                      onClick={() => onReview({
                        id: item.id,
                        sno: item.sno,
                        product: item.product,
                        storyboard: item.storyboard!,
                        palette: item.palette || {},
                      })}
                    >
                      {item.status === "failed" ? "Review & retry" : "Review storyboard"}
                    </button>
                  )}
                  {item.status === "rendering" && <span className="batch-action-note">Rendering…</span>}
                  {item.video_filename && (
                    <a className="detail-download-button" href={`${API_URL}/videos/${encodeURIComponent(item.video_filename)}`} download>
                      ↓ Download video
                    </a>
                  )}
                </div>

              </article>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
