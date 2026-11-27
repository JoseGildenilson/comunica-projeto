import React, { useEffect, useState } from 'react';
import { useAuth } from '../hooks/useAuth';
import { SideMenu } from '../components/SideMenu';
import { AnimatedCounter } from '../components/AnimatedCounter';
import { AlertBanner } from '../components/AlertBanner';
import { dashboardApi } from '../api/dashboardApi';
import { DashboardMetrics } from '../types/dashboard';
import { formatApiError } from '../utils/errorUtils';
import {
  HardDrive,
  ArrowRight,
  Shield,
  Activity,
  Wrench,
  CheckCircle,
  Clock,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const navigate = useNavigate();

  const isTecnico = user?.role === 'tecnico';

  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchMetrics = async () => {
    if (!isTecnico) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await dashboardApi.getMetrics();
      setMetrics(data);
    } catch (err) {
      setError(formatApiError(err, 'Erro ao carregar métricas do painel.'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!isTecnico) {
      setLoading(false);
      return;
    }
    fetchMetrics();
  }, [isTecnico]);

  return (
    <div className="min-h-screen bg-[#121212] text-[#E0E0E0] font-sans antialiased flex flex-col selection:bg-zinc-800 selection:text-white">
      {/* Header do Dashboard */}
      <header className="border-b border-[#333333] bg-[#1E1E1E] px-6 py-4 flex items-center justify-between sticky top-0 z-20">
        <div className="flex items-center gap-4">
          <SideMenu />
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-[#121212] border border-[#333333] flex items-center justify-center text-white shrink-0">
              <HardDrive className="w-4 h-4" />
            </div>
            <div>
              <h1 className="text-sm font-bold text-white leading-tight tracking-tight">Gestão de Patrimônio</h1>
              <p className="text-[10px] text-[#9E9E9E] font-mono uppercase tracking-wider">Dashboard de Controle</p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {isTecnico && (
            <button
              onClick={fetchMetrics}
              disabled={loading}
              aria-label="Atualizar métricas"
              className="p-1.5 rounded-lg bg-[#121212] border border-[#333333] text-[#9E9E9E] hover:text-white hover:bg-[#2A2A2A] transition-colors disabled:opacity-50 cursor-pointer"
              title="Recarregar indicadores"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          )}
          <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 bg-[#121212] border border-[#333333] rounded-lg text-xs">
            <span className="text-[#E0E0E0] font-medium font-mono">
              {user?.email ? user.email.split('@')[0] : 'Usuário'}
            </span>
            <span className="px-1.5 py-0.2 rounded bg-[#2A2A2A] text-[#9E9E9E] font-semibold uppercase text-[9px] tracking-wider font-mono">
              {user?.role}
            </span>
          </div>
        </div>
      </header>

      {/* Conteúdo Principal */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-6 py-8 space-y-8">
        {error && (
          <AlertBanner
            type="error"
            message={error}
            onClose={() => setError(null)}
          />
        )}

        {/* Banner de Boas-Vindas */}
        <div className="p-6 rounded-xl bg-[#1E1E1E] border border-[#333333] shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4 animate-fade-in">
          <div>
            <h2 className="text-lg md:text-xl font-bold text-white tracking-tight">
              Visão Geral do Sistema
            </h2>
            <p className="text-xs text-[#9E9E9E] mt-1">
              {isTecnico
                ? 'Painel central de controle de patrimônio e inventário de equipamentos corporativos.'
                : 'Acompanhamento do inventário e recursos corporativos.'}
            </p>
          </div>
          <div className="shrink-0">
            <span className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#121212] border border-[#333333] text-xs text-[#E0E0E0] font-medium">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              Sistema Operacional
            </span>
          </div>
        </div>

        {/* Indicadores / KPIs (Apenas para Técnicos) */}
        {isTecnico && (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 animate-fade-in" data-testid="dashboard-kpis">
            {/* Total de Equipamentos */}
            <div className="bg-[#1E1E1E] border border-[#333333] p-5 rounded-xl shadow-sm flex flex-col justify-between space-y-3">
              <div className="flex items-center justify-between text-[#9E9E9E]">
                <span className="text-[11px] font-mono uppercase tracking-wider font-semibold">Total de Ativos</span>
                <div className="p-2 rounded-lg bg-[#121212] border border-[#333333] text-blue-400">
                  <HardDrive className="w-4 h-4" />
                </div>
              </div>
              <div>
                <div className="text-3xl font-extrabold text-white font-mono" data-testid="kpi-total">
                  {loading ? (
                    <Loader2 className="w-6 h-6 animate-spin text-zinc-500" />
                  ) : (
                    <AnimatedCounter value={metrics?.equipments_total ?? 0} />
                  )}
                </div>
                <p className="text-[11px] text-[#757575] mt-1">Equipamentos catalogados</p>
              </div>
            </div>

            {/* Em Uso */}
            <div className="bg-[#1E1E1E] border border-[#333333] p-5 rounded-xl shadow-sm flex flex-col justify-between space-y-3">
              <div className="flex items-center justify-between text-[#9E9E9E]">
                <span className="text-[11px] font-mono uppercase tracking-wider font-semibold">Em Operação</span>
                <div className="p-2 rounded-lg bg-[#121212] border border-[#333333] text-emerald-400">
                  <CheckCircle className="w-4 h-4" />
                </div>
              </div>
              <div>
                <div className="text-3xl font-extrabold text-emerald-400 font-mono" data-testid="kpi-in-use">
                  {loading ? (
                    <Loader2 className="w-6 h-6 animate-spin text-zinc-500" />
                  ) : (
                    <AnimatedCounter value={metrics?.equipments_in_use ?? 0} />
                  )}
                </div>
                <p className="text-[11px] text-[#757575] mt-1">Alocados e em uso</p>
              </div>
            </div>

            {/* Em Manutenção */}
            <div className="bg-[#1E1E1E] border border-[#333333] p-5 rounded-xl shadow-sm flex flex-col justify-between space-y-3">
              <div className="flex items-center justify-between text-[#9E9E9E]">
                <span className="text-[11px] font-mono uppercase tracking-wider font-semibold">Em Manutenção</span>
                <div className="p-2 rounded-lg bg-[#121212] border border-[#333333] text-amber-400">
                  <Wrench className="w-4 h-4" />
                </div>
              </div>
              <div>
                <div className="text-3xl font-extrabold text-amber-400 font-mono" data-testid="kpi-in-maintenance">
                  {loading ? (
                    <Loader2 className="w-6 h-6 animate-spin text-zinc-500" />
                  ) : (
                    <AnimatedCounter value={metrics?.equipments_in_maintenance ?? 0} />
                  )}
                </div>
                <p className="text-[11px] text-[#757575] mt-1">Intervenções abertas</p>
              </div>
            </div>

            {/* Ocioso */}
            <div className="bg-[#1E1E1E] border border-[#333333] p-5 rounded-xl shadow-sm flex flex-col justify-between space-y-3">
              <div className="flex items-center justify-between text-[#9E9E9E]">
                <span className="text-[11px] font-mono uppercase tracking-wider font-semibold">Ociosos</span>
                <div className="p-2 rounded-lg bg-[#121212] border border-[#333333] text-purple-400">
                  <Clock className="w-4 h-4" />
                </div>
              </div>
              <div>
                <div className="text-3xl font-extrabold text-purple-400 font-mono" data-testid="kpi-idle">
                  {loading ? (
                    <Loader2 className="w-6 h-6 animate-spin text-zinc-500" />
                  ) : (
                    <AnimatedCounter value={metrics?.equipments_idle ?? 0} />
                  )}
                </div>
                <p className="text-[11px] text-[#757575] mt-1">Disponíveis em estoque</p>
              </div>
            </div>
          </div>
        )}

        {/* Módulos do Sistema */}
        {isTecnico ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 animate-fade-in">
            {/* Card Principal: Gestão de Equipamentos */}
            <div
              onClick={() => navigate('/equipamentos')}
              data-testid="equipamentos-card"
              className="p-6 rounded-xl bg-[#1E1E1E] border border-[#333333] hover:border-gray-500 transition-colors shadow-sm flex flex-col justify-between cursor-pointer group space-y-6"
            >
              <div className="flex items-start justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="flex items-center gap-2">
                    <span className="text-[11px] font-bold text-[#9E9E9E] uppercase tracking-wider font-mono">
                      Módulo Principal
                    </span>
                  </div>
                  <h3 className="text-lg font-bold text-white group-hover:text-gray-100 transition-colors">
                    Equipamentos
                  </h3>
                  <p className="text-xs text-[#9E9E9E] leading-relaxed">
                    Controle de inventário de equipamentos, consulta de patrimônio, registros de movimentação e históricos de intervenção técnica.
                  </p>
                </div>

                <div className="w-10 h-10 rounded-lg bg-[#121212] border border-[#333333] flex items-center justify-center text-[#E0E0E0] group-hover:text-white group-hover:border-gray-400 transition-colors shrink-0">
                  <HardDrive className="w-5 h-5" />
                </div>
              </div>

              <div className="pt-4 border-t border-[#333333] flex items-center justify-between text-xs text-[#E0E0E0] font-medium group-hover:text-white transition-colors">
                <span>Acessar Inventário</span>
                <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
              </div>
            </div>

            {/* Card Secundário: Segurança & Rastreabilidade */}
            <div className="p-6 rounded-xl bg-[#1E1E1E] border border-[#333333] shadow-sm flex flex-col justify-between space-y-6">
              <div className="flex items-start justify-between gap-4">
                <div className="space-y-1.5">
                  <span className="text-[11px] font-bold text-[#9E9E9E] uppercase tracking-wider font-mono">
                    Auditoria Técnica
                  </span>
                  <h3 className="text-lg font-bold text-white">
                    Rastreabilidade &amp; Conformidade
                  </h3>
                  <p className="text-xs text-[#9E9E9E] leading-relaxed">
                    Preservação de registros com histórico imutável de movimentações, trocas de peças e manutenções preventivas e corretivas.
                  </p>
                </div>

                <div className="w-10 h-10 rounded-lg bg-[#121212] border border-[#333333] flex items-center justify-center text-[#E0E0E0] shrink-0">
                  <Shield className="w-5 h-5" />
                </div>
              </div>

              <div className="pt-4 border-t border-[#333333] flex items-center justify-between text-xs text-[#9E9E9E] font-mono">
                <span>Controle Ativo</span>
                <span className="text-emerald-400">Verificado</span>
              </div>
            </div>
          </div>
        ) : (
          /* Visão do Colaborador */
          <div className="p-8 rounded-xl bg-[#1E1E1E] border border-[#333333] text-center space-y-3">
            <div className="w-12 h-12 rounded-full bg-[#121212] border border-[#333333] flex items-center justify-center text-[#E0E0E0] mx-auto">
              <Activity className="w-6 h-6" />
            </div>
            <h3 className="text-base font-bold text-white">Portal de Ativos Corporativos</h3>
            <p className="text-xs text-[#9E9E9E] max-w-md mx-auto leading-relaxed">
              Você está conectado como colaborador. Consulte os recursos corporativos ou contate o suporte técnico para alterações de patrimônio.
            </p>
          </div>
        )}
      </main>
    </div>
  );
};
