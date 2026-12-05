import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { useAppData } from '../state/AppDataContext';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import { fmtDate } from '../utils/format';
import { DemoDataRibbon, ImageBoxOverlay, ModelStatusBadge, VerdictChip } from '../components/ModelInsightsUI';
import { PBadge } from '../components/Badges';
import stats from '../data/modelStats.json';

const qaDataset = stats.quality.dataset;
const totalDatasetImages =
  qaDataset.splits.train.images + qaDataset.splits.valid.images + qaDataset.splits.test.images;
const totalDatasetBoxes =
  qaDataset.splits.train.bad + qaDataset.splits.train.good + qaDataset.splits.train.defect +
  qaDataset.splits.valid.bad + qaDataset.splits.valid.good + qaDataset.splits.valid.defect +
  qaDataset.splits.test.bad + qaDataset.splits.test.good + qaDataset.splits.test.defect;

export default function WeldScreening({ onNavigate, navParams }) {
  const { weldScreenings, loadWeldScreenings, loadLogs } = useAppData();
  const { hasPerm } = useAuth();
  const toast = useToast();

  const [tab, setTab] = useState('screenings'); // screenings | library
  const [statusFilter, setStatusFilter] = useState('');
  const [selectedId, setSelectedId] = useState(navParams?.screeningId || null);
  const [detail, setDetail] = useState(null);
  const [imgIdx, setImgIdx] = useState(0);
  const [showBoxes, setShowBoxes] = useState(true);
  const [revealGT, setRevealGT] = useState(false);
  const [comment, setComment] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [libraryImages, setLibraryImages] = useState([]);
  const [libIdx, setLibIdx] = useState(0);
  const [weldStats, setWeldStats] = useState(null);
  const [policyOpen, setPolicyOpen] = useState(false);

  const canReview = hasPerm('qcai:review');

  const fetchDetail = useCallback(async (id) => {
    if (!id) return;
    try {
      const d = await api(`/weld-screenings/${id}`);
      setDetail(d);
      setImgIdx(0);
      setComment('');
    } catch (err) {
      toast(err.message, 'error');
    }
  }, [toast]);

  const fetchExtras = useCallback(async () => {
    try {
      const [st, lib] = await Promise.all([
        api('/weld-screenings/stats'),
        api('/weld-library'),
      ]);
      setWeldStats(st);
      setLibraryImages(lib || []);
    } catch {
      // ignore if user lacks perm
    }
  }, []);

  useEffect(() => {
    fetchExtras();
  }, [fetchExtras]);

  useEffect(() => {
    if (navParams?.screeningId) {
      setTab('screenings');
      setSelectedId(navParams.screeningId);
      fetchDetail(navParams.screeningId);
    } else if (!selectedId && weldScreenings.length > 0) {
      setSelectedId(weldScreenings[0].id);
      fetchDetail(weldScreenings[0].id);
    }
  }, [navParams, weldScreenings, selectedId, fetchDetail]);

  const filteredScreenings = useMemo(() => {
    return (weldScreenings || []).filter((s) => !statusFilter || s.status === statusFilter);
  }, [weldScreenings, statusFilter]);

  const images = detail?.images || [];
  const currentImg = images[imgIdx] || null;
  const currentPred = currentImg?.prediction || null;
  const currentRev = currentImg?.review || null;

  useEffect(() => {
    if (currentRev) setComment(currentRev.comment || '');
    else setComment('');
  }, [imgIdx, currentRev]);

  const handleVerdict = useCallback(async (humanVerdict) => {
    if (!detail || !currentImg || !canReview || detail.status === 'REVIEWED') return;
    setSubmitting(true);
    try {
      await api(`/weld-screenings/${detail.id}/images/${currentImg.image_id}/review`, {
        method: 'PUT',
        body: JSON.stringify({ human_verdict: humanVerdict, comment: comment.trim() || undefined }),
      });
      toast(`Marked ${humanVerdict}`);
      const updated = await api(`/weld-screenings/${detail.id}`);
      setDetail(updated);
      await loadWeldScreenings();
      fetchExtras();
      if (imgIdx < (updated.images?.length || 1) - 1) {
        setImgIdx((i) => i + 1);
      }
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setSubmitting(false);
    }
  }, [detail, currentImg, canReview, comment, imgIdx, toast, loadWeldScreenings, fetchExtras]);

  // Keyboard shortcuts: J/K next/prev, O = OK, N = NOT_OK (when not typing in inputs)
  useEffect(() => {
    if (tab !== 'screenings' || !detail) return;
    const onKey = (e) => {
      const tag = (e.target?.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const k = e.key.toLowerCase();
      if (k === 'j') setImgIdx((i) => Math.min(images.length - 1, i + 1));
      else if (k === 'k') setImgIdx((i) => Math.max(0, i - 1));
      else if (k === 'o') handleVerdict('OK');
      else if (k === 'n') handleVerdict('NOT_OK');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [tab, detail, images.length, handleVerdict]);

  const completeScreening = async () => {
    if (!detail) return;
    setSubmitting(true);
    try {
      await api(`/weld-screenings/${detail.id}/complete`, { method: 'POST' });
      toast(`Screening ${detail.ws_number} completed.`);
      const updated = await api(`/weld-screenings/${detail.id}`);
      setDetail(updated);
      await Promise.all([loadWeldScreenings(), loadLogs()]);
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const pol = weldStats?.policy?.policy?.[weldStats?.policy?.selected || 'P2_filt'] || {};
  const cfg = weldStats?.policy?.cfg || {};

  return (
    <section className="page active">
      <div className="page-header">
        <div>
          <h1>Weld screening</h1>
          <p>AI-assisted weld image triage between Goods Receipt and Quality Inspection. Models suggest; humans decide.</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => { loadWeldScreenings(); fetchExtras(); }}>⟳ Refresh</button>
          {canReview && (
            <a className="btn btn-secondary" href="/api/v1/weld-screenings/feedback.jsonl" download="weld_feedback.jsonl">
              Export feedback JSONL
            </a>
          )}
        </div>
      </div>

      <DemoDataRibbon
        isSimulated={detail ? detail.is_simulated : true}
        modelStatus="partial"
        text={`Dataset: ${totalDatasetImages} images, ${totalDatasetBoxes} labelled welds (no offline accuracy quoted).`}
        modelId="qa-weld"
        onOpenDocs={onNavigate}
      />

      {/* Model strip + Policy popover + Live agreement stats */}
      <div className="p3-strip-grid">
        <div className="card p3-mini-card">
          <div className="p3-mini-head">
            <strong>qa-weld · Weld defect inspection</strong>
            <ModelStatusBadge status="partial" />
          </div>
          <p className="hint-text">
            Policy thresholds are design targets, not measured performance.
          </p>
          <div className="p3-mini-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPolicyOpen((v) => !v)}>
              {policyOpen ? 'Hide policy targets' : 'View policy targets'}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('model-docs', { modelId: 'qa-weld' })}>
              Model Docs →
            </button>
          </div>
          {policyOpen && (
            <div className="p3-policy-box mono">
              <div>t_pass ≤ {pol.t_pass ?? 0.25} · t_reject ≥ {pol.t_reject ?? 0.80} · t_any ≥ {pol.t_any ?? 0.35}</div>
              <div>Design targets: ≤ {Math.round((cfg.FN_TARGET ?? 0.02) * 100)}% miss rate · ≥ {Math.round((cfg.REJECT_PREC_TARGET ?? 0.90) * 100)}% auto-reject precision</div>
            </div>
          )}
        </div>

        <div className="card p3-mini-card">
          <div className="p3-mini-head">
            <strong>Live human-review agreement</strong>
            <span className="mono hint-text">n = {weldStats?.total_reviews ?? 0}</span>
          </div>
          <div className="p3-stats-inline">
            <div><span className="stat-label">Agreed</span><strong className="mono">{weldStats?.agreement_count ?? 0}</strong></div>
            <div>
              <span className="stat-label">AI PASS → Human NOT_OK</span>
              <strong className="mono p3-fn-highlight">{weldStats?.ai_pass_human_not_ok_count ?? 0}</strong>
            </div>
            <div><span className="stat-label">AI REVIEW imgs</span><strong className="mono">{weldStats?.review_verdict_count ?? 0}</strong></div>
            <div>
              <span className="stat-label">Agreement rate</span>
              <strong className="mono">
                {weldStats?.agreement_rate != null ? `${(weldStats.agreement_rate * 100).toFixed(1)}%` : 'Counts only (n < 30)'}
              </strong>
            </div>
          </div>
        </div>
      </div>

      <div className="tabs-row">
        <button className={`tab-btn${tab === 'screenings' ? ' active' : ''}`} onClick={() => setTab('screenings')}>
          GRN Screenings ({weldScreenings.length})
        </button>
        <button className={`tab-btn${tab === 'library' ? ' active' : ''}`} onClick={() => setTab('library')}>
          Weld Library ({libraryImages.length})
        </button>
      </div>

      {tab === 'screenings' ? (
        <div className="p3-split-layout">
          {/* Left screening list */}
          <div className="card p3-list-pane">
            <div className="toolbar" style={{ marginBottom: '0.8rem' }}>
              <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} style={{ width: '100%' }}>
                <option value="">All statuses</option>
                <option value="PENDING_REVIEW">Pending review</option>
                <option value="IN_REVIEW">In review</option>
                <option value="REVIEWED">Reviewed</option>
              </select>
            </div>
            {filteredScreenings.length === 0 ? (
              <div className="empty-state"><p>No weld screenings ingested yet.</p></div>
            ) : (
              <div className="p3-screening-list">
                {filteredScreenings.map((s) => {
                  const tot = Math.max(1, s.total_images);
                  return (
                    <button
                      key={s.id}
                      type="button"
                      className={`p3-screening-card${detail?.id === s.id ? ' active' : ''}`}
                      onClick={() => { setSelectedId(s.id); fetchDetail(s.id); }}
                    >
                      <div className="p3-sc-top">
                        <span className="mono">{s.ws_number}</span>
                        <PBadge status={s.status} />
                      </div>
                      <div className="p3-sc-meta">
                        <span>{s.grn_number || `GRN #${s.grn_id}`}</span>
                        <span>{s.product_code || ''} {s.product_name || ''}</span>
                      </div>
                      <div className="p3-mix-bar" title={`PASS ${s.pass_count} · REVIEW ${s.review_count} · REJECT ${s.reject_count}`}>
                        <span style={{ width: `${(s.pass_count / tot) * 100}%`, background: 'var(--accent)' }} />
                        <span style={{ width: `${(s.review_count / tot) * 100}%`, background: 'var(--warning)' }} />
                        <span style={{ width: `${(s.reject_count / tot) * 100}%`, background: 'var(--danger)' }} />
                      </div>
                      <div className="p3-sc-counts mono">
                        {s.total_images} imgs · {s.reviewed_count} reviewed
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right image viewer */}
          <div className="card p3-viewer-pane">
            {!detail ? (
              <div className="empty-state"><p>Select a weld screening to inspect its images.</p></div>
            ) : (
              <>
                <div className="p3-viewer-head">
                  <div>
                    <h2 className="mono">{detail.ws_number} — {detail.grn_number}</h2>
                    <p className="hint-text">
                      {detail.product_code} {detail.product_name} · Run {detail.run_id} · Spot-checks: {detail.spot_check_image_ids?.length || 0}
                    </p>
                  </div>
                  <div className="p3-viewer-actions">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setShowBoxes((v) => !v)}
                    >
                      {showBoxes ? 'Hide boxes' : 'Show boxes'}
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setRevealGT((v) => !v)}
                    >
                      {revealGT ? 'Hide ground truth' : 'Reveal ground truth'}
                    </button>
                    {detail.status !== 'REVIEWED' && canReview && (
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={submitting}
                        onClick={completeScreening}
                      >
                        Complete screening
                      </button>
                    )}
                    {detail.status === 'REVIEWED' && (
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={() => onNavigate('quality-inspections', { grnId: detail.grn_id })}
                      >
                        Record QC →
                      </button>
                    )}
                  </div>
                </div>

                {/* Thumbnail strip (risk-sorted) */}
                <div className="p3-thumb-strip">
                  {images.map((im, i) => (
                    <button
                      key={im.image_id}
                      type="button"
                      className={`p3-thumb-btn${i === imgIdx ? ' active' : ''}${im.review ? ' reviewed' : ''}`}
                      onClick={() => setImgIdx(i)}
                    >
                      <span className="mono">#{i + 1}</span>
                      <VerdictChip verdict={im.prediction?.verdict} />
                      {im.is_spot_check && <span className="p3-spot-tag">Spot</span>}
                      {im.review && <span className="p3-done-dot" title={`Human: ${im.review.human_verdict}`}>✓</span>}
                    </button>
                  ))}
                </div>

                {currentImg && (
                  <div className="p3-viewer-grid">
                    <div>
                      <ImageBoxOverlay
                        src={`/api/v1/weld-images/${currentImg.image_id}/file`}
                        alt={currentImg.file_ref}
                        boxes={currentPred?.boxes || []}
                        showBoxes={showBoxes}
                      />
                      <div className="p3-img-caption mono">
                        <span>{currentImg.file_ref}</span>
                        <span>{currentImg.width}×{currentImg.height}</span>
                      </div>
                    </div>

                    <div className="p3-review-panel">
                      <div className="p3-kv">
                        <span>AI Verdict</span>
                        <VerdictChip verdict={currentPred?.verdict} />
                      </div>
                      <div className="p3-kv">
                        <span>P(Not-OK)</span>
                        <span className="mono">{((currentPred?.p_notok || 0) * 100).toFixed(1)}%</span>
                      </div>
                      <div className="p3-gauge">
                        <div
                          className="p3-gauge-fill"
                          style={{
                            width: `${Math.round((currentPred?.p_notok || 0) * 100)}%`,
                            background: currentPred?.verdict === 'REJECT' ? 'var(--danger)' : currentPred?.verdict === 'REVIEW' ? 'var(--warning)' : 'var(--accent)',
                          }}
                        />
                      </div>
                      {currentImg.is_spot_check && (
                        <div className="pbadge pbadge-info" style={{ alignSelf: 'flex-start' }}>
                          Auto-PASS random spot-check
                        </div>
                      )}
                      {revealGT && currentImg.gt_label && (
                        <div className="p3-kv">
                          <span>Demo ground truth</span>
                          <VerdictChip verdict={currentImg.gt_label} />
                        </div>
                      )}
                      {currentRev && (
                        <div className="p3-rev-banner">
                          <span>Human verdict: <VerdictChip verdict={currentRev.human_verdict} /></span>
                          <span className="hint-text">{currentRev.reviewer} · {fmtDate(currentRev.reviewed_at)}</span>
                        </div>
                      )}

                      {canReview && detail.status !== 'REVIEWED' && (
                        <div className="p3-review-controls">
                          <label htmlFor="weld-comment">
                            Comment {(currentPred?.verdict === 'REVIEW') ? '(required for REVIEW)' : '(required if disagreeing with AI)'}
                          </label>
                          <textarea
                            id="weld-comment"
                            rows={2}
                            value={comment}
                            onChange={(e) => setComment(e.target.value)}
                            placeholder="Note defect observation or override reason…"
                          />
                          <div className="p3-touch-btns">
                            <button
                              type="button"
                              className="btn btn-primary p3-touch-btn"
                              disabled={submitting}
                              onClick={() => handleVerdict('OK')}
                            >
                              ✓ Mark OK (O)
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger p3-touch-btn"
                              disabled={submitting}
                              onClick={() => handleVerdict('NOT_OK')}
                            >
                              ✕ Mark NOT_OK (N)
                            </button>
                          </div>
                          <div className="p3-nav-btns">
                            <button type="button" className="btn btn-secondary p3-touch-btn" disabled={imgIdx <= 0} onClick={() => setImgIdx((i) => i - 1)}>
                              ← Prev (K)
                            </button>
                            <button type="button" className="btn btn-secondary p3-touch-btn" disabled={imgIdx >= images.length - 1} onClick={() => setImgIdx((i) => i + 1)}>
                              Next (J) →
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      ) : (
        <div className="card">
          {libraryImages.length === 0 ? (
            <div className="empty-state"><p>No standalone Weld Library images loaded.</p></div>
          ) : (
            <div className="p3-viewer-grid">
              <div>
                <ImageBoxOverlay
                  src={`/api/v1/weld-images/${libraryImages[libIdx]?.image_id}/file`}
                  alt={libraryImages[libIdx]?.file_ref}
                  boxes={libraryImages[libIdx]?.prediction?.boxes || []}
                  showBoxes={showBoxes}
                />
              </div>
              <div className="p3-review-panel">
                <h3>Weld Library ({libIdx + 1} / {libraryImages.length})</h3>
                <p className="hint-text mono">{libraryImages[libIdx]?.file_ref}</p>
                <div className="p3-kv"><span>AI Verdict</span><VerdictChip verdict={libraryImages[libIdx]?.prediction?.verdict} /></div>
                <div className="p3-kv"><span>P(Not-OK)</span><span className="mono">{((libraryImages[libIdx]?.prediction?.p_notok || 0) * 100).toFixed(1)}%</span></div>
                <div className="p3-nav-btns">
                  <button type="button" className="btn btn-secondary" disabled={libIdx <= 0} onClick={() => setLibIdx((i) => i - 1)}>← Prev</button>
                  <button type="button" className="btn btn-secondary" disabled={libIdx >= libraryImages.length - 1} onClick={() => setLibIdx((i) => i + 1)}>Next →</button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
