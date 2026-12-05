import { useEffect, useRef, useState } from 'react';
import { STATUS } from '../data/modelDocs';

export function ModelStatusBadge({ status }) {
  const s = STATUS[status] || STATUS.pending;
  return (
    <span className={`pbadge pbadge-${s.tone}`} title={s.blurb}>
      <span className="md-dot" />{s.label}
    </span>
  );
}

export function DemoDataRibbon({ isSimulated = true, modelStatus, text, modelId, onOpenDocs }) {
  if (!isSimulated && !text) return null;
  return (
    <div className="p3-demo-ribbon" role="note">
      <div className="p3-demo-ribbon-left">
        {isSimulated && <span className="pbadge pbadge-progress">Demo data, pre-run output</span>}
        {modelStatus && <ModelStatusBadge status={modelStatus} />}
        {text && <span className="p3-demo-ribbon-text">{text}</span>}
      </div>
      {modelId && onOpenDocs && (
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => onOpenDocs('model-docs', { modelId })}
        >
          Model Docs →
        </button>
      )}
    </div>
  );
}

const CONF_TONE = { HIGH: 'good', MEDIUM: 'progress', LOW: 'bad' };
export function ConfidenceChip({ confidence }) {
  if (!confidence) return null;
  const tone = CONF_TONE[confidence] || 'neutral';
  return <span className={`pbadge pbadge-${tone}`}>Conf: {confidence}</span>;
}

const TIER_TONE = { LOW: 'good', MODERATE: 'info', HIGH: 'progress', CRITICAL: 'bad' };
export function TierBadge({ tier }) {
  if (!tier) return null;
  const tone = TIER_TONE[tier] || 'neutral';
  return <span className={`pbadge pbadge-${tone}`}>{tier}</span>;
}

const VERDICT_TONE = {
  PASS: 'good',
  OK: 'good',
  REJECT: 'bad',
  NOT_OK: 'bad',
  REVIEW: 'progress',
};
export function VerdictChip({ verdict }) {
  if (!verdict) return null;
  const tone = VERDICT_TONE[verdict] || 'neutral';
  return <span className={`pbadge pbadge-${tone}`}>{verdict}</span>;
}

const BOX_COLORS = {
  'Good Weld': '#1DCD9F',
  'Bad Weld': '#e5484d',
  Defect: '#e8a93e',
};

export function ImageBoxOverlay({ src, alt, boxes = [], showBoxes = true }) {
  const imgRef = useRef(null);
  const canvasRef = useRef(null);
  const [dims, setDims] = useState({ w: 640, h: 640 });

  const draw = () => {
    const canvas = canvasRef.current;
    const img = imgRef.current;
    if (!canvas || !img) return;
    const w = img.clientWidth || 640;
    const h = img.clientHeight || 640;
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    if (!showBoxes || !boxes?.length) return;

    boxes.forEach((b) => {
      const [x1, y1, x2, y2] = b.xyxy_n || [0, 0, 0, 0];
      const rx = x1 * w;
      const ry = y1 * h;
      const rw = Math.max(4, (x2 - x1) * w);
      const rh = Math.max(4, (y2 - y1) * h);
      const color = BOX_COLORS[b.cls] || '#1DCD9F';
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.strokeRect(rx, ry, rw, rh);

      const label = `${b.cls} ${Math.round((b.conf || 0) * 100)}%`;
      ctx.font = '12px Inter, sans-serif';
      const tw = ctx.measureText(label).width + 10;
      const ly = Math.max(18, ry);
      ctx.fillStyle = color;
      ctx.fillRect(rx, ly - 18, tw, 18);
      ctx.fillStyle = '#090909';
      ctx.fillText(label, rx + 5, ly - 5);
    });
  };

  useEffect(() => {
    draw();
  }, [boxes, showBoxes, dims]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="p3-img-wrap">
      <img
        ref={imgRef}
        src={src}
        alt={alt}
        className="p3-weld-img"
        onLoad={(e) => {
          setDims({ w: e.target.clientWidth, h: e.target.clientHeight });
          draw();
        }}
      />
      <canvas ref={canvasRef} className="p3-weld-canvas" />
    </div>
  );
}
