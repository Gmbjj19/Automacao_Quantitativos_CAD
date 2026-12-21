import React, { useState } from 'react';
import { ArrowRight, CheckCircle2, Cpu, Eye, EyeOff, Lock, Mail, ShieldCheck, Sparkles } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export function LoginPage() {
  const { login, register } = useAuth();
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPass, setShowPass] = useState(false);
  const [fullName, setFullName] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [companyCnpj, setCompanyCnpj] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login(email, password);
      } else {
        await register({
          full_name: fullName,
          email,
          password,
          company_name: companyName,
          company_cnpj: companyCnpj || null,
        });
      }
    } catch (err) {
      setError(err.message || 'Falha na autenticação.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-graphite-950 blueprint-ambient flex items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-[1060px] grid lg:grid-cols-12 rounded-3xl overflow-hidden border border-white/[0.09] bg-graphite-900/90 backdrop-blur-xl shadow-surface">
        {/* Left Precision Engineering Showcase */}
        <div className="lg:col-span-7 relative p-8 sm:p-11 border-b lg:border-b-0 lg:border-r border-white/[0.07] flex flex-col justify-between overflow-hidden bg-gradient-to-br from-graphite-900 via-graphite-900/95 to-graphite-850">
          {/* Subtle Decorative Structural Wireframe SVG */}
          <svg
            aria-hidden="true"
            viewBox="0 0 420 260"
            className="pointer-events-none absolute -right-10 -bottom-10 w-[360px] h-[220px] opacity-[0.14]"
          >
            <g stroke="#38BDF8" strokeWidth="1" fill="none">
              <rect x="40" y="40" width="320" height="170" strokeDasharray="4 4" />
              <line x1="40" y1="125" x2="360" y2="125" />
              <line x1="150" y1="40" x2="150" y2="210" />
              <line x1="260" y1="40" x2="260" y2="210" />
              <rect x="34" y="34" width="12" height="22" fill="#2563EB" fillOpacity="0.45" />
              <rect x="144" y="34" width="12" height="22" fill="#2563EB" fillOpacity="0.45" />
              <rect x="254" y="34" width="12" height="22" fill="#2563EB" fillOpacity="0.45" />
              <rect x="354" y="34" width="12" height="22" fill="#2563EB" fillOpacity="0.45" />
              <rect x="144" y="116" width="12" height="18" fill="#10B981" fillOpacity="0.55" />
              <rect x="254" y="116" width="12" height="18" fill="#F59E0B" fillOpacity="0.55" />
            </g>
          </svg>

          <div className="relative z-10">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-techblue-500/15 border border-techblue-400/30 text-techblue-300 text-xs font-semibold tracking-wide mb-7">
              <Cpu className="h-3.5 w-3.5" /> AI Structural Quantity Intelligence
            </div>

            <h1 className="text-3xl sm:text-[34px] font-display font-bold text-white leading-[1.15]">
              Engenharia de Precisão para{' '}
              <span className="bg-gradient-to-r from-techblue-300 via-sky-300 to-blue-400 bg-clip-text text-transparent">
                Quantitativos Estruturais
              </span>
            </h1>

            <p className="mt-4 text-sm text-silver-400 leading-relaxed max-w-lg">
              Interprete plantas executivas <span className="font-mono text-silver-200">.DXF</span> e{' '}
              <span className="font-mono text-silver-200">.DWG</span> em segundos: reconheça pilares, vigas, lajes
              e rampas inclinadas, audite inconsistências geométricas e exporte memórias de cálculo auditáveis.
            </p>

            {/* Engineering Pillars Strip */}
            <div className="mt-7 grid grid-cols-3 gap-2.5 max-w-lg">
              {[
                ['Pilares & Núcleos', 'Ret., Circ., L & Reduções'],
                ['Vigas & Lajes', 'Vãos livres + Aberturas'],
                ['Lajes Rampa', 'Cálculo real √(1 + i²)'],
              ].map(([title, sub]) => (
                <div
                  key={title}
                  className="p-3 rounded-xl bg-graphite-950/70 border border-white/[0.07]"
                >
                  <div className="text-xs font-semibold text-white">{title}</div>
                  <div className="text-[10px] text-silver-400 mt-0.5 font-mono">{sub}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="relative z-10 space-y-2.5 mt-9 pt-6 border-t border-white/[0.07]">
            {[
              'Motor matemático 100% determinístico e rastreável por fórmula',
              'Isolamento multi-empresa (SaaS) com controle RBAC em 5 perfis',
              'Visualizador técnico vetorial 1:1 com Layer, Handle e Memória',
            ].map((item) => (
              <div key={item} className="flex items-center gap-2.5 text-xs text-silver-300">
                <CheckCircle2 className="h-4 w-4 text-techblue-400 shrink-0" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Right Auth Panel */}
        <div className="lg:col-span-5 p-8 sm:p-10 bg-graphite-900 flex flex-col justify-center">
          <div className="mb-6">
            <h2 className="text-lg font-display font-bold text-white">
              {mode === 'login' ? 'Acessar Workspace' : 'Nova Organização'}
            </h2>
            <p className="text-xs text-silver-400 mt-1">
              {mode === 'login'
                ? 'Entre com suas credenciais corporativas.'
                : 'Crie seu ambiente isolado de engenharia em segundos.'}
            </p>
          </div>

          {/* Mode Toggle Pill */}
          <div className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-graphite-950 border border-white/[0.08] mb-6">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError('');
              }}
              className={`py-2 text-xs font-semibold rounded-lg transition-all ${
                mode === 'login'
                  ? 'bg-gradient-to-b from-techblue-500 to-techblue-600 text-white shadow-glow'
                  : 'text-silver-400 hover:text-white'
              }`}
            >
              Entrar
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setError('');
              }}
              className={`py-2 text-xs font-semibold rounded-lg transition-all ${
                mode === 'register'
                  ? 'bg-gradient-to-b from-techblue-500 to-techblue-600 text-white shadow-glow'
                  : 'text-silver-400 hover:text-white'
              }`}
            >
              Criar Organização
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === 'register' && (
              <>
                <div>
                  <label className="block text-xs font-medium text-silver-300 mb-1.5">
                    Responsável Técnico
                  </label>
                  <input
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Eng. Marco Silva"
                    className="sqi-input"
                  />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-silver-300 mb-1.5">
                      Empresa
                    </label>
                    <input
                      required
                      value={companyName}
                      onChange={(e) => setCompanyName(e.target.value)}
                      placeholder="Marcon Estruturas"
                      className="sqi-input"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-silver-300 mb-1.5">
                      CNPJ (opcional)
                    </label>
                    <input
                      value={companyCnpj}
                      onChange={(e) => setCompanyCnpj(e.target.value)}
                      placeholder="00.000.000/0001-00"
                      className="sqi-input font-mono"
                    />
                  </div>
                </div>
              </>
            )}

            <div>
              <label className="block text-xs font-medium text-silver-300 mb-1.5">
                E-mail Corporativo
              </label>
              <div className="relative">
                <Mail className="h-4 w-4 text-silver-500 absolute left-3.5 top-3" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="engenharia@empresa.com.br"
                  className="sqi-input pl-10"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-silver-300 mb-1.5">Senha</label>
              <div className="relative">
                <Lock className="h-4 w-4 text-silver-500 absolute left-3.5 top-3" />
                <input
                  type={showPass ? 'text' : 'password'}
                  required
                  minLength={mode === 'register' ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="sqi-input pl-10 pr-10"
                />
                <button
                  type="button"
                  onClick={() => setShowPass((v) => !v)}
                  className="absolute right-3 top-3 text-silver-500 hover:text-silver-200"
                  tabIndex={-1}
                >
                  {showPass ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {mode === 'register' && (
                <p className="mt-1.5 text-[11px] text-silver-500 flex items-center gap-1">
                  <ShieldCheck className="h-3 w-3 text-techblue-400" />
                  Mínimo 8 caracteres • Criptografia Argon2id
                </p>
              )}
            </div>

            {error && (
              <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full sqi-btn-primary text-sm py-3"
            >
              {submitting
                ? 'Autenticando...'
                : mode === 'login'
                ? 'Acessar Plataforma'
                : 'Criar Conta e Organização'}
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          <div className="mt-6 pt-4 border-t border-white/[0.06] flex items-center justify-between text-[11px] text-silver-500">
            <span className="inline-flex items-center gap-1">
              <Sparkles className="h-3 w-3 text-techblue-400" /> Enterprise SaaS Ready
            </span>
            <span className="font-mono">ABNT NBR 6118 / 7480</span>
          </div>
        </div>
      </div>
    </div>
  );
}
