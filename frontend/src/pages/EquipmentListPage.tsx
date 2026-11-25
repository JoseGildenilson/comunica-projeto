import React, { useState, useEffect, useMemo, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  HardDrive,
  Plus,
  Search,
  RotateCcw,
  SlidersHorizontal,
  ChevronLeft,
  ChevronRight,
  ArrowLeft,
  Monitor,
  Laptop,
  Smartphone,
  Printer,
  Calendar,
  MapPin,
  Tag,
  FileSpreadsheet,
  Loader2,
  AlertCircle,
} from 'lucide-react';
import { equipmentApi } from '../api/equipmentApi';
import { Equipment, EquipmentFilterParams, EquipmentTag } from '../types/equipment';
import { SideMenu } from '../components/SideMenu';
import { NewEquipmentModal } from '../components/NewEquipmentModal';
import { ManageTagsModal } from '../components/ManageTagsModal';
import { MultiSelectFilterDropdown } from '../components/MultiSelectFilterDropdown';
import { AutocompleteFilterInput } from '../components/AutocompleteFilterInput';
import { formatApiError } from '../utils/errorUtils';

export const EquipmentListPage: React.FC = () => {
  const navigate = useNavigate();

  // Data states
  const [equipments, setEquipments] = useState<Equipment[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Tag filter options
  const [types, setTypes] = useState<EquipmentTag[]>([]);
  const [locations, setLocations] = useState<EquipmentTag[]>([]);
  const [statuses, setStatuses] = useState<EquipmentTag[]>([]);

  // Multi-select filter states (by name in state, mapped to ID on request)
  const [filterTypes, setFilterTypes] = useState<string[]>([]);
  const [filterLocations, setFilterLocations] = useState<string[]>([]);
  const [filterStatuses, setFilterStatuses] = useState<string[]>([]);
  const [filterPatrimonies, setFilterPatrimonies] = useState<string[]>([]);
  const [filterSerials, setFilterSerials] = useState<string[]>([]);
  const [filterProducts, setFilterProducts] = useState<string[]>([]);
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [sortBy, setSortBy] = useState('created_at');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  // Modals & Actions
  const [isNewModalOpen, setIsNewModalOpen] = useState(false);
  const [isTagsModalOpen, setIsTagsModalOpen] = useState(false);
  const [isExporting, setIsExporting] = useState(false);

  // Debounce para busca global (~300ms) - Bug #24
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search);
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  // Carrega catálogos e escuta evento 'tags-updated' (Bug #24)
  useEffect(() => {
    fetchTags();

    const handleTagsUpdated = () => {
      fetchTags();
    };
    window.addEventListener('tags-updated', handleTagsUpdated);
    return () => {
      window.removeEventListener('tags-updated', handleTagsUpdated);
    };
  }, []);

  const fetchTags = async () => {
    try {
      const allTags = await equipmentApi.getTags();
      setTypes(allTags.filter((t) => t.category === 'tipo'));
      setLocations(allTags.filter((t) => t.category === 'localizacao'));
      setStatuses(allTags.filter((t) => t.category === 'situacao'));
    } catch (err) {
      console.error('Erro ao carregar tags:', err);
    }
  };

  // Flag de cancelamento / sequence counter para evitar race conditions (Bug #24)
  const requestIdRef = useRef(0);

  useEffect(() => {
    const currentReqId = ++requestIdRef.current;
    fetchEquipments(currentReqId);
  }, [
    page,
    filterTypes,
    filterLocations,
    filterStatuses,
    filterPatrimonies,
    filterSerials,
    filterProducts,
    debouncedSearch,
    sortBy,
    sortDir,
    types,
    locations,
    statuses,
  ]);

  const mapNamesToIds = (names: string[], catalog: EquipmentTag[]): number[] => {
    return names
      .map((name) => catalog.find((c) => c.name.trim().toLowerCase() === name.trim().toLowerCase())?.id)
      .filter((id): id is number => id !== undefined);
  };

  const fetchEquipments = async (reqId: number) => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const typeIds = mapNamesToIds(filterTypes, types);
      const sectorIds = mapNamesToIds(filterLocations, locations);
      const statusIds = mapNamesToIds(filterStatuses, statuses);

      const params: EquipmentFilterParams = {
        page,
        limit: 25,
        type: typeIds.length > 0 ? typeIds : undefined,
        sector: sectorIds.length > 0 ? sectorIds : undefined,
        status: statusIds.length > 0 ? statusIds : undefined,
        patrimony_number: filterPatrimonies.length > 0 ? filterPatrimonies : undefined,
        serial_number: filterSerials.length > 0 ? filterSerials : undefined,
        model: filterProducts.length > 0 ? filterProducts : undefined,
        search: debouncedSearch.trim() || undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
      };

      const res = await equipmentApi.getEquipments(params);
      if (reqId === requestIdRef.current) {
        setEquipments(res.items);
        setTotal(res.total);
        setPages(res.pages);
      }
    } catch (err: any) {
      if (reqId === requestIdRef.current) {
        console.error('Erro ao buscar equipamentos:', err);
        setErrorMessage(formatApiError(err, 'Erro ao carregar lista de equipamentos.'));
      }
    } finally {
      if (reqId === requestIdRef.current) {
        setLoading(false);
      }
    }
  };

  const handleClearFilters = () => {
    setFilterTypes([]);
    setFilterLocations([]);
    setFilterStatuses([]);
    setFilterPatrimonies([]);
    setFilterSerials([]);
    setFilterProducts([]);
    setSearch('');
    setDebouncedSearch('');
    setSortBy('created_at');
    setSortDir('desc');
    setPage(1);
  };

  const hasActiveFilters =
    filterTypes.length > 0 ||
    filterLocations.length > 0 ||
    filterStatuses.length > 0 ||
    filterPatrimonies.length > 0 ||
    filterSerials.length > 0 ||
    filterProducts.length > 0 ||
    Boolean(search);

  const getEquipmentIcon = (type?: any) => {
    const raw = typeof type === 'object' && type !== null ? type.name : type;
    const t = String(raw || '').toLowerCase();
    if (t.includes('notebook') || t.includes('laptop')) return <Laptop className="w-5 h-5 text-zinc-300" />;
    if (t.includes('monitor') || t.includes('tela')) return <Monitor className="w-5 h-5 text-zinc-300" />;
    if (t.includes('impressora')) return <Printer className="w-5 h-5 text-zinc-300" />;
    if (t.includes('celular') || t.includes('tablet')) return <Smartphone className="w-5 h-5 text-zinc-300" />;
    return <HardDrive className="w-5 h-5 text-zinc-300" />;
  };

  const renderStatusPill = (status?: any) => {
    const raw = typeof status === 'object' && status !== null ? status.name : status;
    const safeStatus = String(raw || 'Não definido');
    const s = safeStatus.toLowerCase();
    if (s.includes('uso') || s.includes('ativo')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-green-500/10 text-green-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-green-400" />
          {safeStatus}
        </span>
      );
    }
    if (s.includes('manuten') || s.includes('repar') || s.includes('recolhimento')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
          {safeStatus}
        </span>
      );
    }
    if (s.includes('ocioso') || s.includes('estoque') || s.includes('dispon')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
          {safeStatus}
        </span>
      );
    }
    if (s.includes('baixado') || s.includes('descarte') || s.includes('inativ')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-zinc-600/20 text-zinc-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-zinc-400" />
          {safeStatus}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-zinc-800 text-zinc-300 font-medium text-xs">
        <span className="w-1.5 h-1.5 rounded-full bg-zinc-400" />
        {safeStatus}
      </span>
    );
  };

  const formatDate = (dateStr?: string | null) => {
    if (!dateStr) return 'Não registrada';
    const date = new Date(dateStr);
    return date.toLocaleDateString('pt-BR');
  };

  const handleAddTextFilter = (
    value: string,
    currentList: string[],
    setList: (val: string[]) => void
  ) => {
    const clean = value.trim();
    if (!clean) return;
    if (!currentList.includes(clean)) {
      setList([...currentList, clean]);
      setPage(1);
    }
  };

  const handleExport = async () => {
    try {
      setIsExporting(true);
      setErrorMessage(null);

      const typeIds = mapNamesToIds(filterTypes, types);
      const sectorIds = mapNamesToIds(filterLocations, locations);
      const statusIds = mapNamesToIds(filterStatuses, statuses);

      const params: Omit<EquipmentFilterParams, 'page' | 'limit'> = {
        type: typeIds.length > 0 ? typeIds : undefined,
        sector: sectorIds.length > 0 ? sectorIds : undefined,
        status: statusIds.length > 0 ? statusIds : undefined,
        patrimony_number: filterPatrimonies.length > 0 ? filterPatrimonies : undefined,
        serial_number: filterSerials.length > 0 ? filterSerials : undefined,
        model: filterProducts.length > 0 ? filterProducts : undefined,
        search: debouncedSearch.trim() || undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
      };

      const { data, filename } = await equipmentApi.exportEquipments(params);
      const blobUrl = window.URL.createObjectURL(new Blob([data]));
      const link = document.createElement('a');
      link.href = blobUrl;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.parentNode?.removeChild(link);
      window.URL.revokeObjectURL(blobUrl);
    } catch (err: any) {
      console.error('Erro ao exportar planilha:', err);
      setErrorMessage(formatApiError(err, 'Erro ao exportar planilha.'));
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#121212] text-[#E0E0E0] font-sans antialiased flex flex-col selection:bg-zinc-800 selection:text-white">
      {/* Top Navigation Bar */}
      <header className="border-b border-[#333333] bg-[#1E1E1E]/80 backdrop-blur-md sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <SideMenu />
            <button
              onClick={() => navigate('/dashboard')}
              data-testid="back-to-dashboard-btn"
              className="p-1 rounded-md text-[#9E9E9E] hover:text-white hover:bg-[#333333] transition-colors cursor-pointer"
              title="Voltar ao Painel"
            >
              <ArrowLeft className="w-5 h-5" />
            </button>
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-[#121212] border border-[#333333] flex items-center justify-center text-white">
                <HardDrive className="w-4 h-4" />
              </div>
              <div>
                <h1 className="text-base font-semibold text-white tracking-tight">Equipamentos</h1>
                <p className="text-[10px] font-semibold tracking-wider text-[#9E9E9E] uppercase font-mono">
                  GESTÃO PATRIMONIAL
                </p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={handleExport}
              disabled={isExporting}
              data-testid="export-spreadsheet-btn"
              className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-[#333333] hover:bg-[#333333] text-sm font-medium text-[#E0E0E0] transition-colors cursor-pointer disabled:opacity-50"
            >
              <FileSpreadsheet className="w-4 h-4 text-[#9E9E9E]" />
              <span>{isExporting ? 'Exportando...' : 'Exportar Planilha'}</span>
            </button>

            <button
              onClick={() => setIsTagsModalOpen(true)}
              data-testid="manage-tags-btn"
              className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-[#333333] hover:bg-[#333333] text-sm font-medium text-[#E0E0E0] transition-colors cursor-pointer"
              title="Gerenciar Categorias e Tags"
            >
              <Tag className="w-4 h-4 text-[#9E9E9E]" />
              <span className="hidden sm:inline">Gerenciar Tags</span>
            </button>

            <button
              onClick={() => setIsNewModalOpen(true)}
              data-testid="new-equipment-btn"
              className="flex items-center gap-2 px-3 py-1.5 rounded-md bg-white hover:bg-gray-200 text-sm font-semibold text-[#121212] transition-colors shadow-sm cursor-pointer active:scale-[0.99]"
            >
              <Plus className="w-4 h-4 text-[#121212]" />
              <span>Novo Equipamento</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {errorMessage && (
          <div className="p-3.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMessage}</span>
          </div>
        )}

        {/* Filter Section */}
        <section className="bg-[#1E1E1E] border border-[#333333] rounded-lg p-4 space-y-4">
          <div className="flex items-center justify-between pb-2 border-b border-[#333333]/60">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#9E9E9E]">
              <SlidersHorizontal className="w-3.5 h-3.5" />
              <span>Filtros Avançados</span>
            </div>
            {hasActiveFilters && (
              <button
                onClick={handleClearFilters}
                className="flex items-center gap-1.5 text-xs text-[#9E9E9E] hover:text-white transition-colors cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Limpar filtros</span>
              </button>
            )}
          </div>

          <div className="flex flex-wrap gap-3">
            {/* Multi-Select Dropdowns */}
            <MultiSelectFilterDropdown
              label="Tipo"
              options={types.map((t) => t.name)}
              selectedValues={filterTypes}
              onChange={(vals) => { setFilterTypes(vals); setPage(1); }}
              placeholder="Pesquisar tipo..."
              testId="filter-type-dropdown"
            />

            <MultiSelectFilterDropdown
              label="Localização"
              options={locations.map((l) => l.name)}
              selectedValues={filterLocations}
              onChange={(vals) => { setFilterLocations(vals); setPage(1); }}
              placeholder="Pesquisar localização..."
              testId="filter-location-dropdown"
            />

            <MultiSelectFilterDropdown
              label="Situação"
              options={statuses.map((s) => s.name)}
              selectedValues={filterStatuses}
              onChange={(vals) => { setFilterStatuses(vals); setPage(1); }}
              placeholder="Pesquisar situação..."
              testId="filter-status-dropdown"
            />

            {/* Autocomplete Input Filters */}
            <AutocompleteFilterInput
              field="patrimony_number"
              placeholder="Patrimônio..."
              selectedValues={filterPatrimonies}
              onAddValue={(val) => handleAddTextFilter(val, filterPatrimonies, setFilterPatrimonies)}
              testId="filter-patrimony-input"
            />

            <AutocompleteFilterInput
              field="serial_number"
              placeholder="Série..."
              selectedValues={filterSerials}
              onAddValue={(val) => handleAddTextFilter(val, filterSerials, setFilterSerials)}
              testId="filter-serial-input"
            />

            <AutocompleteFilterInput
              field="model"
              placeholder="Modelo..."
              selectedValues={filterProducts}
              onAddValue={(val) => handleAddTextFilter(val, filterProducts, setFilterProducts)}
              testId="filter-product-input"
            />

            {/* Global Search */}
            <div className="relative flex-1 min-w-[200px]">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#9E9E9E]">
                <Search className="w-4 h-4" />
              </div>
              <input
                type="text"
                placeholder="Pesquisar..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="bg-[#121212] border border-[#333333] text-[#E0E0E0] text-sm rounded-md pl-9 pr-3 py-2 w-full focus:ring-1 focus:ring-[#9E9E9E] focus:border-[#9E9E9E] focus:outline-none placeholder-[#9E9E9E]/50"
              />
            </div>
          </div>

          {/* Active Chips */}
          {(filterPatrimonies.length > 0 || filterSerials.length > 0 || filterProducts.length > 0) && (
            <div className="flex items-center gap-1.5 flex-wrap pt-3 border-t border-[#333333] mt-3 text-[11px]">
              {filterPatrimonies.map((pat) => (
                <span key={pat} className="px-2 py-0.5 rounded bg-[#121212] border border-[#333333] text-white font-mono flex items-center gap-1">
                  Patrimônio: {pat}
                  <button
                    onClick={() => {
                      setFilterPatrimonies(filterPatrimonies.filter((p) => p !== pat));
                      setPage(1);
                    }}
                    className="hover:text-red-400 cursor-pointer"
                  >
                    ×
                  </button>
                </span>
              ))}
              {filterSerials.map((ser) => (
                <span key={ser} className="px-2 py-0.5 rounded bg-[#121212] border border-[#333333] text-white font-mono flex items-center gap-1">
                  Série: {ser}
                  <button
                    onClick={() => {
                      setFilterSerials(filterSerials.filter((s) => s !== ser));
                      setPage(1);
                    }}
                    className="hover:text-red-400 cursor-pointer"
                  >
                    ×
                  </button>
                </span>
              ))}
              {filterProducts.map((prod) => (
                <span key={prod} className="px-2 py-0.5 rounded bg-[#121212] border border-[#333333] text-white font-mono flex items-center gap-1">
                  Modelo: {prod}
                  <button
                    onClick={() => {
                      setFilterProducts(filterProducts.filter((pr) => pr !== prod));
                      setPage(1);
                    }}
                    className="hover:text-red-400 cursor-pointer"
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}
        </section>

        {/* List Header Controls */}
        <div className="flex items-center justify-between mb-4 px-1">
          <div className="flex items-center gap-3">
            <span className="text-sm text-[#9E9E9E]">Ordenar por:</span>
            <div className="relative">
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="appearance-none bg-[#1E1E1E] border border-[#333333] text-[#E0E0E0] text-sm rounded-md pl-3 pr-8 py-1.5 focus:ring-1 focus:ring-[#9E9E9E] focus:border-[#9E9E9E] focus:outline-none cursor-pointer"
              >
                <option value="created_at">Mais recentes / Antigos</option>
                <option value="last_maintenance_at">Última manutenção</option>
                <option value="serial_number">Nº Série</option>
                <option value="patrimony_number">Nº Patrimônio</option>
                <option value="equipment_type">Tipo</option>
                <option value="sector">Localização</option>
              </select>
            </div>

            <button
              onClick={() => setSortDir(sortDir === 'asc' ? 'desc' : 'asc')}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-[#1E1E1E] border border-[#333333] rounded-md text-sm text-[#E0E0E0] hover:bg-[#333333] transition-colors cursor-pointer"
            >
              {sortDir === 'asc' ? '↑ Crescente' : '↓ Decrescente'}
            </button>
          </div>

          <div className="text-sm text-[#9E9E9E]">
            Pág. <span className="text-white font-medium font-mono">{page}</span> de <span className="text-white font-medium font-mono">{pages}</span>
          </div>
        </div>

        {/* Equipment List */}
        {loading ? (
          <div className="py-20 flex flex-col items-center justify-center gap-3 text-[#9E9E9E]">
            <div className="w-6 h-6 border-2 border-[#333333] border-t-white rounded-full animate-spin" />
            <p className="text-xs">Carregando equipamentos...</p>
          </div>
        ) : equipments.length === 0 ? (
          <div className="py-16 text-center bg-[#1E1E1E] border border-[#333333] rounded-lg space-y-2">
            <HardDrive className="w-8 h-8 text-[#9E9E9E] mx-auto" />
            <p className="text-sm font-semibold text-white">Nenhum equipamento encontrado</p>
            <p className="text-xs text-[#9E9E9E]">Tente ajustar os filtros de pesquisa para visualizar outros ativos.</p>
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            {equipments.map((item, index) => {
              return (
                <article
                  key={item.id}
                  onClick={() => navigate(`/equipamentos/${item.id}`)}
                  style={{ animationDelay: `${index * 20}ms` }}
                  data-testid={`equipment-card-${item.id}`}
                  className="bg-[#1E1E1E] border border-[#333333] rounded-lg p-4 flex items-start gap-4 hover:border-gray-500 transition-colors cursor-pointer animate-slide-in-right opacity-0"
                >
                  {/* Icon Box */}
                  <div className="w-12 h-12 rounded-lg bg-[#121212] border border-[#333333] flex items-center justify-center shrink-0 text-[#9E9E9E]">
                    {getEquipmentIcon(item.equipment_type)}
                  </div>

                  {/* Details */}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1 flex-wrap">
                      <h3 className="text-base font-medium text-white truncate">
                        {item.description}
                      </h3>
                      {item.brand && (
                        <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-white/10 text-gray-300">
                          {item.brand}
                        </span>
                      )}
                      {(item.model || item.product_number) && (
                        <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-white/10 text-gray-300 font-mono">
                          {item.model || item.product_number}
                        </span>
                      )}
                      <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-white/10 text-gray-300 font-mono">
                        {typeof item.equipment_type === 'object' && item.equipment_type !== null
                          ? (item.equipment_type as any).name
                          : item.equipment_type}
                      </span>
                    </div>

                    <div className="flex items-center gap-3 text-xs text-[#9E9E9E] mt-2 flex-wrap">
                      {/* Status with Dot */}
                      {renderStatusPill(item.status)}

                      <span className="text-[#333333]">•</span>

                      {/* Location with Icon */}
                      <span className="flex items-center gap-1">
                        <MapPin className="w-3.5 h-3.5 text-[#9E9E9E]" />
                        <span className="text-[#E0E0E0]">
                          {typeof (item as any).sector === 'object' && (item as any).sector !== null
                            ? (item as any).sector.name
                            : typeof item.location === 'object' && item.location !== null
                            ? (item.location as any).name
                            : item.location || (item as any).sector || 'Não definido'}
                        </span>
                      </span>

                      {item.patrimony_number && (
                        <>
                          <span className="text-[#333333]">•</span>
                          <span>Patrimônio: <span className="text-white font-mono font-medium">{item.patrimony_number}</span></span>
                        </>
                      )}

                      {item.serial_number && (
                        <>
                          <span className="text-[#333333]">•</span>
                          <span>SN: <span className="text-white font-mono font-medium">{item.serial_number}</span></span>
                        </>
                      )}
                    </div>
                  </div>

                  {/* Meta Info: Última Manutenção */}
                  <div className="shrink-0 text-right flex flex-col justify-between h-full py-1 min-w-[120px]">
                    <span className="text-[10px] font-medium text-[#9E9E9E] uppercase tracking-wider mb-1 font-mono">
                      Última Manutenção
                    </span>
                    <div className="flex items-center justify-end gap-1.5 text-xs text-[#E0E0E0] font-mono">
                      <Calendar className="w-3.5 h-3.5 text-[#9E9E9E]" />
                      <span>{formatDate(item.last_maintenance_at)}</span>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}

        {/* Pagination Controls */}
        {pages > 1 && (
          <div className="flex items-center justify-between pt-4 border-t border-[#333333]">
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="px-3 py-1.5 bg-[#1E1E1E] border border-[#333333] hover:bg-[#333333] text-[#E0E0E0] disabled:opacity-40 rounded-md text-xs flex items-center gap-1 transition-colors cursor-pointer"
            >
              <ChevronLeft className="w-3.5 h-3.5" /> Anterior
            </button>

            <span className="text-xs text-[#9E9E9E] font-mono">
              Página <strong className="text-white">{page}</strong> de <strong className="text-white">{pages}</strong>
            </span>

            <button
              disabled={page >= pages}
              onClick={() => setPage((p) => Math.min(pages, p + 1))}
              className="px-3 py-1.5 bg-[#1E1E1E] border border-[#333333] hover:bg-[#333333] text-[#E0E0E0] disabled:opacity-40 rounded-md text-xs flex items-center gap-1 transition-colors cursor-pointer"
            >
              Próxima <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </main>

      {/* Modal de Cadastro de Equipamento */}
      <NewEquipmentModal
        isOpen={isNewModalOpen}
        onClose={() => setIsNewModalOpen(false)}
        onSuccess={() => {
          fetchEquipments(requestIdRef.current);
          fetchTags();
        }}
      />

      {/* Modal de Gerenciamento de Tags */}
      <ManageTagsModal
        isOpen={isTagsModalOpen}
        onClose={() => setIsTagsModalOpen(false)}
        onTagsUpdated={() => {
          fetchTags();
          fetchEquipments(requestIdRef.current);
        }}
      />
    </div>
  );
};
