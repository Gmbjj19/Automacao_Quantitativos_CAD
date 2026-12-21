import React, { useState } from 'react';
import { Cpu, Lock, ShieldCheck, ArrowRight } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export function LoginPage() {
  const { login, register } = useAuth();
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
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
    <div className="min-h-screen bg-graphite-950 flex items-center justify-center p-6">
      <div className="w-full max-w-5xl grid md:grid-cols-2 border border-graphite-700/80 rounded-2xl overflow-hidden bg-graphite-900 shadow-2xl">
        {/* Left Engineering Positioning */}
        <div className="p-10 bg-gradient-to-br from-graphite-900 via-graphite-900 to-graphite-850 border-r border-graphite-700/60 flex flex-col justify-between">
          <div>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-techblue-500/15 border border-techblue-500/30 text-techblue-400 text-xs font-medium mb-6">
              <Cpu className="h-3.5 w-3.5" /> AI Structural Quantity Intelligence
            </div>
            <h1 className="text-3xl font-semibold text-white tracking-tight leading-tight">
              Engenharia de Precisão para Quantitativos Estruturais
            </h1>
            <p className="mt-4 text-sm text-silver-400 leading-relaxed">
              Importe plantas técnicas DXF, reconheça pilares automaticamente, audite inconsistências
              geométricas, inspecione a memória de cálculo determinística e exporte planilhas
              Enterprise com rastreabilidade integral.
            </p>
          </div>

          <div className="space-y-3 mt-10">
            {[
              'Motor matemático 100% determinístico e independente da IA',
              'Isolamento multi-empresa (SaaS) com RBAC validado no backend',
              'Visualizador técnico vetorial vinculado à origem DXF (Layer + Handle)',
            ].map((item) => (
              <div key={item} className="flex items-start gap-2.5 text-xs text-silver-300">
                <ShieldCheck className="h-4 w-4 text-techblue-400 shrink-0 mt-0.5" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Right Auth Panel */}
        <div className="p-10 bg-graphite-900">
          <div className="flex gap-2 p-1 rounded-lg bg-graphite-950 border border-graphite-700/70 mb-6">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError('');
              }}
              className={`flex-1 py-2 text-xs font-medium rounded-md transition-colors ${
                mode === 'login' ? 'bg-techblue-500 text-white' : 'text-silver-400 hover:text-white'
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
              className={`flex-1 py-2 text-xs font-medium rounded-md transition-colors ${
                mode === 'register' ? 'bg-techblue-500 text-white' : 'text-silver-400 hover:text-white'
              }`}
            >
              Criar Organização
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === 'register' && (
              <>
                <div>
                  <label className="block text-xs font-medium text-silver-300 mb-1">
                    Nome do Responsável Técnico
                  </label>
                  <input
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Eng. Marco Silva"
                    className="w-full px-3 py-2.5 rounded-lg bg-graphite-950 border border-graphite-700 text-sm text-white focus:outline-none focus:border-techblue-500"
                  />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-silver-300 mb-1">
                      Empresa de Engenharia
                    </label>
                    <input
                      required
                      value={companyName}
                      onChange={(e) => setCompanyName(e.target.value)}
                      placeholder="Marcon Estruturas"
                      className="w-full px-3 py-2.5 rounded-lg bg-graphite-950 border border-graphite-700 text-sm text-white focus:outline-none focus:border-techblue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-silver-300 mb-1">
                      CNPJ (opcional)
                    </label>
                    <input
                      value={companyCnpj}
                      onChange={(e) => setCompanyCnpj(e.target.value)}
                      placeholder="00.000.000/0001-00"
                      className="w-full px-3 py-2.5 rounded-lg bg-graphite-950 border border-graphite-700 text-sm text-white font-mono focus:outline-none focus:border-techblue-500"
                    />
                  </div>
                </div>
              </>
            )}

            <div>
              <label className="block text-xs font-medium text-silver-300 mb-1">E-mail Corporativo</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="engenharia@empresa.com.br"
                className="w-full px-3 py-2.5 rounded-lg bg-graphite-950 border border-graphite-700 text-sm text-white focus:outline-none focus:border-techblue-500"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-silver-300 mb-1">Senha</label>
              <div className="relative">
                <Lock className="h-4 w-4 text-silver-500 absolute left-3 top-3" />
                <input
                  type="password"
                  required
                  minLength={mode === 'register' ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full pl-9 pr-3 py-2.5 rounded-lg bg-graphite-950 border border-graphite-700 text-sm text-white focus:outline-none focus:border-techblue-500"
                />
              </div>
              {mode === 'register' && (
                <p className="mt-1 text-[11px] text-silver-500">Mínimo 8 caracteres. Protegida com Argon2id.</p>
              )}
            </div>

            {error && (
              <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 px-4 rounded-lg bg-techblue-500 hover:bg-techblue-600 disabled:opacity-60 text-white text-sm font-semibold flex items-center justify-center gap-2 transition-colors"
            >
              {submitting
                ? 'Autenticando...'
                : mode === 'login'
                ? 'Acessar Plataforma'
                : 'Criar Conta e Organização'}
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
