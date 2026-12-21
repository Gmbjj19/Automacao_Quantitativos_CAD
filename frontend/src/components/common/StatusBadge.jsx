import React from 'react';

const STYLES = {
  VALIDATED: {
    pill: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    dot: 'bg-emerald-400',
  },
  PENDING_VALIDATION: {
    pill: 'bg-sky-500/15 text-sky-300 border-sky-400/30',
    dot: 'bg-sky-400',
  },
  CRITICAL_BLOCKED: {
    pill: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
    dot: 'bg-rose-400',
  },
  CRITICAL: {
    pill: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
    dot: 'bg-rose-400',
  },
  WARNING: {
    pill: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
    dot: 'bg-amber-400',
  },
  INFO: {
    pill: 'bg-slate-500/15 text-silver-300 border-white/10',
    dot: 'bg-silver-400',
  },
  COMPLETED: {
    pill: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    dot: 'bg-emerald-400',
  },
  COMPLETED_WITH_WARNINGS: {
    pill: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
    dot: 'bg-amber-400',
  },
  RUNNING: {
    pill: 'bg-techblue-500/20 text-techblue-300 border-techblue-400/40',
    dot: 'bg-techblue-400 animate-pulse',
  },
  QUEUED: {
    pill: 'bg-slate-500/15 text-silver-300 border-white/10',
    dot: 'bg-silver-400',
  },
  FAILED: {
    pill: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
    dot: 'bg-rose-400',
  },
  OPEN: {
    pill: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    dot: 'bg-rose-400',
  },
  RESOLVED: {
    pill: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    dot: 'bg-emerald-400',
  },
  ACKNOWLEDGED: {
    pill: 'bg-slate-500/15 text-silver-300 border-white/10',
    dot: 'bg-silver-400',
  },
  PROCESSED: {
    pill: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    dot: 'bg-emerald-400',
  },
  UPLOADED: {
    pill: 'bg-sky-500/15 text-sky-300 border-sky-400/30',
    dot: 'bg-sky-400',
  },
  REJECTED: {
    pill: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
    dot: 'bg-rose-400',
  },
  DRAFT: {
    pill: 'bg-slate-500/15 text-silver-300 border-white/10',
    dot: 'bg-silver-400',
  },
};

const LABELS = {
  VALIDATED: 'Validado',
  PENDING_VALIDATION: 'Pendente',
  CRITICAL_BLOCKED: 'Crítico Bloqueado',
  CRITICAL: 'Crítico',
  WARNING: 'Atenção',
  INFO: 'Informativo',
  COMPLETED: 'Concluído',
  COMPLETED_WITH_WARNINGS: 'Concluído c/ Alertas',
  RUNNING: 'Processando',
  QUEUED: 'Na Fila',
  FAILED: 'Falhou',
  OPEN: 'Aberta',
  RESOLVED: 'Resolvida',
  ACKNOWLEDGED: 'Reconhecida',
  PROCESSED: 'Processado',
  UPLOADED: 'Importado',
  REJECTED: 'Rejeitado',
  DRAFT: 'Rascunho',
};

export function StatusBadge({ value, className = '' }) {
  const cfg = STYLES[value] || {
    pill: 'bg-slate-500/15 text-silver-300 border-white/10',
    dot: 'bg-silver-400',
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border tracking-wide whitespace-nowrap ${cfg.pill} ${className}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${cfg.dot}`} />
      {LABELS[value] || value}
    </span>
  );
}
