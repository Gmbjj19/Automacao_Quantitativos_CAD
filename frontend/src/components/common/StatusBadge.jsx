import React from 'react';

const STYLES = {
  VALIDATED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  PENDING_VALIDATION: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  CRITICAL_BLOCKED: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
  CRITICAL: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
  WARNING: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
  INFO: 'bg-slate-500/15 text-silver-300 border-slate-500/30',
  COMPLETED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  COMPLETED_WITH_WARNINGS: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  RUNNING: 'bg-techblue-500/20 text-techblue-400 border-techblue-500/40',
  QUEUED: 'bg-slate-500/20 text-silver-300 border-slate-500/30',
  FAILED: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
  OPEN: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  RESOLVED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  ACKNOWLEDGED: 'bg-slate-500/20 text-silver-300 border-slate-500/30',
  PROCESSED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  UPLOADED: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  REJECTED: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
  DRAFT: 'bg-slate-500/20 text-silver-300 border-slate-500/30',
};

const LABELS = {
  VALIDATED: 'Validado',
  PENDING_VALIDATION: 'Pendente Validação',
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
  const cls = STYLES[value] || 'bg-slate-500/15 text-silver-300 border-slate-500/30';
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border tracking-wide ${cls} ${className}`}
    >
      {LABELS[value] || value}
    </span>
  );
}
