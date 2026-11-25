import React, { useState, useEffect, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  HardDrive,
  Eye,
  EyeOff,
  ArrowRightLeft,
  Wrench,
  MapPin,
  Calendar,
  Key,
  Edit,
  Save,
  X,
  AlertCircle,
  Plus,
  Check,
  History,
  Tag as TagIcon,
  FileText,
  Laptop,
  Monitor,
  Printer,
  Smartphone,
  ArrowRight,
  CheckCircle2,
} from 'lucide-react';
import { equipmentApi } from '../api/equipmentApi';
import { Equipment, EquipmentMaintenance, EquipmentMovement, EquipmentTag } from '../types/equipment';
import { MovementModal } from '../components/MovementModal';
import { MaintenanceModal } from '../components/MaintenanceModal';
import { EditMaintenanceModal } from '../components/EditMaintenanceModal';
import { formatApiError } from '../utils/errorUtils';

type ActivityItem =
  | {
      id: string;
      itemType: 'movement';
      date: string;
      movement: EquipmentMovement;
    }
  | {
      id: string;
      itemType: 'maintenance';
      date: string;
      maintenance: EquipmentMaintenance;
    };

export const EquipmentDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const [equipment, setEquipment] = useState<Equipment | null>(null);
  const [types, setTypes] = useState<EquipmentTag[]>([]);
  const [locations, setLocations] = useState<EquipmentTag[]>([]);
  const [statuses, setStatuses] = useState<EquipmentTag[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Inline tag creation in detail edit mode
  const [newInlineTag, setNewInlineTag] = useState<{ category: string; value: string } | null>(null);
  const [creatingInlineTag, setCreatingInlineTag] = useState(false);

  // Windows Key decryption and reveal state (Bug #7)
  const [showWindowsKey, setShowWindowsKey] = useState(false);
  const [revealedWindowsKey, setRevealedWindowsKey] = useState<string | null>(null);
  const [loadingWindowsKey, setLoadingWindowsKey] = useState(false);

  // Complete maintenance modal state (Bug #4)
  const [completingMaintenance, setCompletingMaintenance] = useState<EquipmentMaintenance | null>(null);
  const [completeStatusId, setCompleteStatusId] = useState<number | ''>('');
  const [completeNotes, setCompleteNotes] = useState('');
  const [submittingComplete, setSubmittingComplete] = useState(false);

  // Batch Editing Mode State (RN-EQ-08 / RN-7.3)
  const [isEditing, setIsEditing] = useState(false);
  const [editForm, setEditForm] = useState({
    serial_number: '',
    patrimony_number: '',
    hostname: '',
    description: '',
    brand: '',
    model: '',
    equipment_type: '',
    location: '',
    status: '',
    windows_product_key: '',
    last_maintenance_at: '',
    notes: '',
  });

  // Modals state
  const [isMovementModalOpen, setIsMovementModalOpen] = useState(false);
  const [isMaintenanceModalOpen, setIsMaintenanceModalOpen] = useState(false);
  const [editingMaintenance, setEditingMaintenance] = useState<EquipmentMaintenance | null>(null);

  useEffect(() => {
    if (id) {
      fetchEquipmentDetail(parseInt(id, 10));
      fetchTags();
    }
  }, [id]);

  const fetchTags = async () => {
    try {
      const tags = await equipmentApi.getTags();
      setTypes(tags.filter((t) => t.category === 'tipo'));
      setLocations(tags.filter((t) => t.category === 'localizacao'));
      setStatuses(tags.filter((t) => t.category === 'situacao'));
    } catch (err) {
      console.error('Erro ao buscar tags:', err);
    }
  };

  const fetchEquipmentDetail = async (eqId: number) => {
    setLoading(true);
    setError(null);
    try {
      const data = await equipmentApi.getEquipmentDetail(eqId);
      setEquipment(data);
      initEditForm(data);
    } catch (err: any) {
      setError(formatApiError(err, 'Erro ao carregar detalhes do equipamento'));
    } finally {
      setLoading(false);
    }
  };

  const initEditForm = (data: Equipment) => {
    const rawType = typeof data.equipment_type === 'object' && data.equipment_type !== null ? (data.equipment_type as any).name : data.equipment_type;
    const rawLocation = typeof (data as any).sector === 'object' && (data as any).sector !== null
      ? (data as any).sector.name
      : typeof data.location === 'object' && data.location !== null
      ? (data.location as any).name
      : data.location || (data as any).sector;
    const rawStatus = typeof data.status === 'object' && data.status !== null ? (data.status as any).name : data.status;

    setEditForm({
      serial_number: data.serial_number || '',
      patrimony_number: data.patrimony_number || '',
      hostname: data.hostname || '',
      description: data.description || '',
      brand: data.brand || '',
      model: data.model || data.product_number || '',
      equipment_type: rawType || '',
      location: rawLocation || '',
      status: rawStatus || '',
      windows_product_key: '',
      last_maintenance_at: data.last_maintenance_at
        ? new Date(data.last_maintenance_at).toISOString().substring(0, 10)
        : '',
      notes: data.notes || '',
    });
  };

  const handleToggleWindowsKey = async () => {
    if (!equipment) return;
    if (showWindowsKey) {
      setShowWindowsKey(false);
      return;
    }

    if (revealedWindowsKey) {
      setShowWindowsKey(true);
      return;
    }

    if (equipment.windows_key && equipment.windows_key !== '••••••••••••••••' && equipment.windows_key !== '•••••••••••••••••••••••••') {
      setRevealedWindowsKey(equipment.windows_key);
      setShowWindowsKey(true);
      return;
    }

    setLoadingWindowsKey(true);
    try {
      const res = await equipmentApi.getWindowsKey(equipment.id);
      setRevealedWindowsKey(res.windows_product_key);
      setShowWindowsKey(true);
    } catch (err: any) {
      setError(formatApiError(err, 'Erro ao revelar chave do Windows.'));
    } finally {
      setLoadingWindowsKey(false);
    }
  };

  const handleCreateInlineTag = async (category: string) => {
    if (!newInlineTag || !newInlineTag.value.trim()) return;
    setError(null);
    setCreatingInlineTag(true);
    try {
      const created = await equipmentApi.createTag(category, newInlineTag.value.trim());
      await fetchTags();
      if (category === 'tipo') {
        setEditForm((prev) => ({ ...prev, equipment_type: created.name }));
      } else if (category === 'localizacao') {
        setEditForm((prev) => ({ ...prev, location: created.name }));
      } else if (category === 'situacao') {
        setEditForm((prev) => ({ ...prev, status: created.name }));
      }
      setNewInlineTag(null);
    } catch (err: any) {
      setError(formatApiError(err, 'Erro ao criar nova tag.'));
    } finally {
      setCreatingInlineTag(false);
    }
  };

  const handleStartEdit = () => {
    if (equipment) {
      initEditForm(equipment);
      setIsEditing(true);
      setError(null);
      setNewInlineTag(null);
    }
  };

  const handleCancelEdit = () => {
    if (equipment) {
      initEditForm(equipment);
    }
    setIsEditing(false);
    setError(null);
    setNewInlineTag(null);
  };

  const handleSaveEdit = async () => {
    if (!equipment) return;
    setError(null);
    setSaving(true);

    try {
      const typeMatch = types.find(
        (t) => t.name.trim().toLowerCase() === editForm.equipment_type.trim().toLowerCase()
      );
      const locMatch = locations.find(
        (l) => l.name.trim().toLowerCase() === editForm.location.trim().toLowerCase()
      );
      const statusMatch = statuses.find(
        (s) => s.name.trim().toLowerCase() === editForm.status.trim().toLowerCase()
      );

      const payload: any = {
        version_id: equipment.version_id,
        serial_number: editForm.serial_number.trim() || null,
        patrimony_number: editForm.patrimony_number.trim() || null,
        hostname: editForm.hostname.trim() || null,
        description: editForm.description.trim() || null,
        brand: editForm.brand.trim() || null,
        model: editForm.model.trim() || null,
        equipment_type: editForm.equipment_type,
        equipment_type_id: typeMatch?.id,
        location: editForm.location,
        sector_id: locMatch?.id,
        status: editForm.status,
        status_id: statusMatch?.id,
        last_maintenance_at: editForm.last_maintenance_at
          ? new Date(editForm.last_maintenance_at).toISOString()
          : null,
        notes: editForm.notes.trim() || null,
      };

      // Bug #7 / #8: NÃO enviar windows_product_key se não foi alterada nem digitada
      if (editForm.windows_product_key.trim()) {
        payload.windows_product_key = editForm.windows_product_key.trim();
      }

      const updated = await equipmentApi.updateEquipment(equipment.id, payload);

      setEquipment(updated);
      setIsEditing(false);
      setRevealedWindowsKey(null);
      setShowWindowsKey(false);
    } catch (err: any) {
      setError(formatApiError(err, 'Erro ao salvar alterações do equipamento'));
    } finally {
      setSaving(false);
    }
  };

  const handleOpenCompleteModal = (maint: EquipmentMaintenance) => {
    setCompletingMaintenance(maint);
    setCompleteStatusId(statuses[0]?.id || '');
    setCompleteNotes('');
  };

  const handleConfirmCompleteMaintenance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!equipment || !completingMaintenance || !completeStatusId) return;

    setSubmittingComplete(true);
    try {
      await equipmentApi.completeMaintenance(equipment.id, completingMaintenance.id, {
        new_status_id: Number(completeStatusId),
        completed_at: new Date().toISOString(),
        notes: completeNotes.trim() || undefined,
      });
      setCompletingMaintenance(null);
      fetchEquipmentDetail(equipment.id);
    } catch (err: any) {
      setError(formatApiError(err, 'Erro ao concluir manutenção'));
    } finally {
      setSubmittingComplete(false);
    }
  };

  const formatDate = (dateStr?: string | null) => {
    if (!dateStr) return 'Não registrada';
    return new Date(dateStr).toLocaleDateString('pt-BR', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    });
  };

  const formatDateTime = (dateStr?: string | null) => {
    if (!dateStr) return 'Data não informada';
    return new Date(dateStr).toLocaleString('pt-BR', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  // Merge movements and maintenances into chronological timeline
  const activities: ActivityItem[] = useMemo(() => {
    if (!equipment) return [];
    const movs: ActivityItem[] = (equipment.movements || []).map((m) => ({
      id: `mov-${m.id}`,
      itemType: 'movement',
      date: m.movement_date || m.created_at,
      movement: m,
    }));
    const maints: ActivityItem[] = (equipment.maintenances || []).map((m) => ({
      id: `maint-${m.id}`,
      itemType: 'maintenance',
      date: (m as any).started_at || m.maintenance_date || m.created_at,
      maintenance: m,
    }));

    return [...movs, ...maints].sort(
      (a, b) => new Date(b.date).getTime() - new Date(a.date).getTime()
    );
  }, [equipment]);

  const renderStatusPill = (status?: any) => {
    const raw = typeof status === 'object' && status !== null ? status.name : status;
    const safeStatus = String(raw || 'Não definido');
    const s = safeStatus.toLowerCase();
    if (s.includes('uso') || s.includes('ativo')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-green-500/10 text-green-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-green-400" />
          {safeStatus}
        </span>
      );
    }
    if (s.includes('manuten') || s.includes('repar') || s.includes('recolhimento')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/10 text-amber-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
          {safeStatus}
        </span>
      );
    }
    if (s.includes('ocioso') || s.includes('estoque') || s.includes('dispon')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-blue-500/10 text-blue-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
          {safeStatus}
        </span>
      );
    }
    if (s.includes('baixado') || s.includes('descarte') || s.includes('inativ')) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-zinc-600/20 text-zinc-400 font-medium text-xs">
          <span className="w-1.5 h-1.5 rounded-full bg-zinc-400" />
          {safeStatus}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-zinc-800 text-zinc-300 font-medium text-xs">
        <span className="w-1.5 h-1.5 rounded-full bg-zinc-400" />
        {safeStatus}
      </span>
    );
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-[#121212] text-[#E0E0E0] flex flex-col items-center justify-center gap-3">
        <div className="w-8 h-8 border-2 border-[#333333] border-t-white rounded-full animate-spin" />
        <p className="text-sm font-medium text-[#9E9E9E]">Carregando prontuário técnico...</p>
      </div>
    );
  }

  if (error && !equipment) {
    return (
      <div className="min-h-screen bg-[#121212] text-[#E0E0E0] flex flex-col items-center justify-center p-6 space-y-4">
        <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm max-w-md text-center">
          {error}
        </div>
        <button
          onClick={() => navigate('/equipamentos')}
          className="px-4 py-2 bg-white text-black font-semibold rounded-md text-sm hover:bg-gray-200 cursor-pointer"
        >
          Voltar para a lista
        </button>
      </div>
    );
  }

  if (!equipment) return null;

  const currentSectorName =
    typeof (equipment as any).sector === 'object' && (equipment as any).sector !== null
      ? (equipment as any).sector.name
      : typeof equipment.location === 'object' && equipment.location !== null
      ? (equipment.location as any).name
      : equipment.location || (equipment as any).sector || 'Não definido';

  const hasWindowsKey = Boolean(equipment.windows_product_key || equipment.windows_key);

  return (
    <div className="min-h-screen bg-[#121212] text-[#E0E0E0] font-sans antialiased flex flex-col selection:bg-zinc-800 selection:text-white">
      {/* Top Header */}
      <header className="border-b border-[#333333] bg-[#1E1E1E]/80 backdrop-blur-md sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <button
              onClick={() => navigate('/equipamentos')}
              data-testid="back-to-equipments-btn"
              className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-[#333333] hover:bg-[#333333] text-sm font-medium text-[#E0E0E0] transition-colors cursor-pointer"
            >
              <ArrowLeft className="w-4 h-4 text-[#9E9E9E]" />
              <span>Voltar para equipamentos</span>
            </button>
            <div className="ml-2 flex flex-col">
              <h1 className="text-lg md:text-xl font-semibold text-white tracking-tight">
                {equipment.description}
              </h1>
              <p className="text-[10px] font-semibold tracking-widest text-[#9E9E9E] uppercase font-mono mt-0.5">
                Prontuário Técnico
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {isEditing ? (
              <>
                <button
                  onClick={handleCancelEdit}
                  disabled={saving}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-[#333333] hover:bg-[#333333] text-sm font-medium text-[#E0E0E0] transition-colors cursor-pointer"
                >
                  <X className="w-4 h-4 text-[#9E9E9E]" />
                  <span>Cancelar</span>
                </button>
                <button
                  onClick={handleSaveEdit}
                  disabled={saving}
                  className="flex items-center gap-1.5 px-4 py-1.5 rounded-md bg-white hover:bg-gray-200 text-sm font-semibold text-[#121212] transition-colors shadow-sm cursor-pointer active:scale-[0.99] disabled:opacity-50"
                >
                  <Save className="w-4 h-4" />
                  <span>{saving ? 'Salvando...' : 'Salvar alterações'}</span>
                </button>
              </>
            ) : (
              <>
                <button
                  onClick={handleStartEdit}
                  data-testid="edit-equipment-btn"
                  className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-[#333333] hover:bg-[#333333] text-sm font-medium text-[#E0E0E0] transition-colors cursor-pointer"
                >
                  <Edit className="w-4 h-4 text-[#9E9E9E]" />
                  <span>Editar</span>
                </button>
                <button
                  onClick={() => setIsMovementModalOpen(true)}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-[#333333] hover:bg-[#333333] text-sm font-medium text-[#E0E0E0] transition-colors cursor-pointer"
                >
                  <ArrowRightLeft className="w-4 h-4 text-[#9E9E9E]" />
                  <span>Movimentar</span>
                </button>
                <button
                  onClick={() => setIsMaintenanceModalOpen(true)}
                  className="flex items-center gap-2 px-4 py-2 rounded-md bg-white hover:bg-gray-200 text-sm font-semibold text-[#121212] transition-colors shadow-sm cursor-pointer active:scale-[0.99]"
                >
                  <Wrench className="w-4 h-4" />
                  <span>Registrar Manutenção</span>
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {error && (
          <div className="p-3.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* 3 Overview Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {/* Card 1: Identificação Básica */}
          <section className="bg-[#1E1E1E] rounded-lg border border-[#333333] p-6 flex flex-col gap-4 shadow-sm">
            <div className="flex items-center gap-2 text-[#9E9E9E] font-semibold text-xs uppercase tracking-wider border-b border-[#333333] pb-3">
              <HardDrive className="w-4 h-4 text-[#9E9E9E]" />
              <h2>Identificação do Ativo</h2>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1">
                  Patrimônio
                </span>
                {isEditing ? (
                  <input
                    type="text"
                    value={editForm.patrimony_number}
                    onChange={(e) => setEditForm({ ...editForm, patrimony_number: e.target.value })}
                    className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none font-mono focus:border-[#9E9E9E]"
                  />
                ) : (
                  <span className="text-sm font-mono font-medium text-white">
                    {equipment.patrimony_number || 'Sem patrimônio'}
                  </span>
                )}
              </div>

              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1">
                  Nº de Série
                </span>
                {isEditing ? (
                  <input
                    type="text"
                    value={editForm.serial_number}
                    onChange={(e) => setEditForm({ ...editForm, serial_number: e.target.value })}
                    className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none font-mono focus:border-[#9E9E9E]"
                  />
                ) : (
                  <span className="text-sm font-mono font-medium text-white">
                    {equipment.serial_number || 'Sem número de série'}
                  </span>
                )}
              </div>

              <div className="col-span-2">
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1">
                  Descrição
                </span>
                {isEditing ? (
                  <input
                    type="text"
                    required
                    value={editForm.description}
                    onChange={(e) => setEditForm({ ...editForm, description: e.target.value })}
                    className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none focus:border-[#9E9E9E]"
                  />
                ) : (
                  <span className="text-sm font-medium text-[#E0E0E0]">{equipment.description}</span>
                )}
              </div>

              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1">
                  Tipo
                </span>
                {isEditing ? (
                  newInlineTag?.category === 'tipo' ? (
                    <div className="flex gap-1.5 mt-1">
                      <input
                        type="text"
                        value={newInlineTag.value}
                        onChange={(e) => setNewInlineTag({ category: 'tipo', value: e.target.value })}
                        placeholder="Novo tipo..."
                        autoFocus
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            handleCreateInlineTag('tipo');
                          }
                          if (e.key === 'Escape') setNewInlineTag(null);
                        }}
                        className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1 text-xs text-white outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => handleCreateInlineTag('tipo')}
                        disabled={creatingInlineTag || !newInlineTag.value.trim()}
                        className="px-2 bg-zinc-100 text-zinc-950 rounded-md text-xs font-semibold cursor-pointer"
                        title="Salvar"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setNewInlineTag(null)}
                        className="px-2 bg-zinc-800 text-zinc-300 rounded-md text-xs cursor-pointer"
                        title="Cancelar"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      <select
                        value={editForm.equipment_type}
                        onChange={(e) => setEditForm({ ...editForm, equipment_type: e.target.value })}
                        className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none focus:border-[#9E9E9E]"
                      >
                        {types.map((t) => (
                          <option key={t.id} value={t.name}>{t.name}</option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => setNewInlineTag({ category: 'tipo', value: '' })}
                        data-testid="inline-create-tipo-btn"
                        className="group inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-zinc-300 hover:text-white bg-[#1a1a1a] hover:bg-[#262626] border border-[#333333] hover:border-[#444444] rounded-md transition-all cursor-pointer shadow-sm"
                      >
                        <Plus className="w-3.5 h-3.5 text-zinc-400 group-hover:text-zinc-100 transition-colors" />
                        <span>Criar tipo</span>
                      </button>
                    </div>
                  )
                ) : (
                  <span className="text-xs font-mono text-[#E0E0E0] px-2 py-0.5 bg-[#121212] border border-[#333333] rounded inline-block">
                    {typeof equipment.equipment_type === 'object' && equipment.equipment_type !== null
                      ? (equipment.equipment_type as any).name
                      : equipment.equipment_type}
                  </span>
                )}
              </div>

              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1">
                  Marca &amp; Modelo
                </span>
                {isEditing ? (
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      type="text"
                      placeholder="Marca"
                      value={editForm.brand}
                      onChange={(e) => setEditForm({ ...editForm, brand: e.target.value })}
                      className="w-full bg-[#121212] border border-[#333333] rounded-md px-2 py-1.5 text-xs text-white outline-none focus:border-[#9E9E9E]"
                    />
                    <input
                      type="text"
                      placeholder="Modelo"
                      value={editForm.model}
                      onChange={(e) => setEditForm({ ...editForm, model: e.target.value })}
                      className="w-full bg-[#121212] border border-[#333333] rounded-md px-2 py-1.5 text-xs text-white outline-none font-mono focus:border-[#9E9E9E]"
                    />
                  </div>
                ) : (
                  <span className="text-xs text-[#E0E0E0]">
                    {equipment.brand || 'N/A'} {equipment.model || equipment.product_number ? `(${equipment.model || equipment.product_number})` : ''}
                  </span>
                )}
              </div>
            </div>
          </section>

          {/* Card 2: Localização & Estado */}
          <section className="bg-[#1E1E1E] rounded-lg border border-[#333333] p-6 flex flex-col gap-4 shadow-sm">
            <div className="flex items-center gap-2 text-[#9E9E9E] font-semibold text-xs uppercase tracking-wider border-b border-[#333333] pb-3">
              <MapPin className="w-4 h-4 text-[#9E9E9E]" />
              <h2>Localização &amp; Estado</h2>
            </div>

            <div className="flex flex-col gap-3.5">
              {/* Current Location Block */}
              <div className="bg-[#121212] rounded-lg border border-[#333333] p-3.5 flex flex-col gap-1">
                <div className="flex items-center gap-1.5 text-[#9E9E9E]">
                  <MapPin className="w-3.5 h-3.5" />
                  <span className="text-[10px] font-bold uppercase tracking-wider">Localização Atual</span>
                </div>
                {isEditing ? (
                  newInlineTag?.category === 'localizacao' ? (
                    <div className="flex gap-1.5 mt-1">
                      <input
                        type="text"
                        value={newInlineTag.value}
                        onChange={(e) => setNewInlineTag({ category: 'localizacao', value: e.target.value })}
                        placeholder="Nova localização..."
                        autoFocus
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            handleCreateInlineTag('localizacao');
                          }
                          if (e.key === 'Escape') setNewInlineTag(null);
                        }}
                        className="w-full bg-[#1E1E1E] border border-[#333333] rounded-md px-2.5 py-1 text-xs text-white outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => handleCreateInlineTag('localizacao')}
                        disabled={creatingInlineTag || !newInlineTag.value.trim()}
                        className="px-2 bg-zinc-100 text-zinc-950 rounded-md text-xs font-semibold cursor-pointer"
                        title="Salvar"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setNewInlineTag(null)}
                        className="px-2 bg-zinc-800 text-zinc-300 rounded-md text-xs cursor-pointer"
                        title="Cancelar"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      <select
                        value={editForm.location}
                        onChange={(e) => setEditForm({ ...editForm, location: e.target.value })}
                        className="w-full bg-[#1E1E1E] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none mt-1 focus:border-[#9E9E9E]"
                      >
                        {locations.map((l) => (
                          <option key={l.id} value={l.name}>{l.name}</option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => setNewInlineTag({ category: 'localizacao', value: '' })}
                        data-testid="inline-create-localizacao-btn"
                        className="group inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-zinc-300 hover:text-white bg-[#1a1a1a] hover:bg-[#262626] border border-[#333333] hover:border-[#444444] rounded-md transition-all cursor-pointer shadow-sm"
                      >
                        <Plus className="w-3.5 h-3.5 text-zinc-400 group-hover:text-zinc-100 transition-colors" />
                        <span>Criar local</span>
                      </button>
                    </div>
                  )
                ) : (
                  <span className="text-sm font-semibold text-white mt-0.5">
                    {currentSectorName}
                  </span>
                )}
              </div>

              {/* Status Block */}
              <div className="bg-[#121212] rounded-lg border border-[#333333] p-3.5 flex flex-col gap-1">
                <div className="flex items-center gap-1.5 text-[#9E9E9E]">
                  <TagIcon className="w-3.5 h-3.5" />
                  <span className="text-[10px] font-bold uppercase tracking-wider">Situação do Patrimônio</span>
                </div>
                {isEditing ? (
                  newInlineTag?.category === 'situacao' ? (
                    <div className="flex gap-1.5 mt-1">
                      <input
                        type="text"
                        value={newInlineTag.value}
                        onChange={(e) => setNewInlineTag({ category: 'situacao', value: e.target.value })}
                        placeholder="Nova situação..."
                        autoFocus
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            handleCreateInlineTag('situacao');
                          }
                          if (e.key === 'Escape') setNewInlineTag(null);
                        }}
                        className="w-full bg-[#1E1E1E] border border-[#333333] rounded-md px-2.5 py-1 text-xs text-white outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => handleCreateInlineTag('situacao')}
                        disabled={creatingInlineTag || !newInlineTag.value.trim()}
                        className="px-2 bg-zinc-100 text-zinc-950 rounded-md text-xs font-semibold cursor-pointer"
                        title="Salvar"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setNewInlineTag(null)}
                        className="px-2 bg-zinc-800 text-zinc-300 rounded-md text-xs cursor-pointer"
                        title="Cancelar"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      <select
                        value={editForm.status}
                        onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}
                        className="w-full bg-[#1E1E1E] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none mt-1 focus:border-[#9E9E9E]"
                      >
                        {statuses.map((s) => (
                          <option key={s.id} value={s.name}>{s.name}</option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => setNewInlineTag({ category: 'situacao', value: '' })}
                        data-testid="inline-create-situacao-btn"
                        className="group inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-zinc-300 hover:text-white bg-[#1a1a1a] hover:bg-[#262626] border border-[#333333] hover:border-[#444444] rounded-md transition-all cursor-pointer shadow-sm"
                      >
                        <Plus className="w-3.5 h-3.5 text-zinc-400 group-hover:text-zinc-100 transition-colors" />
                        <span>Criar situação</span>
                      </button>
                    </div>
                  )
                ) : (
                  <div className="mt-1">
                    {renderStatusPill(equipment.status)}
                  </div>
                )}
              </div>

              {/* Hostname */}
              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1 font-mono">
                  Hostname
                </span>
                {isEditing ? (
                  <input
                    type="text"
                    value={editForm.hostname}
                    onChange={(e) => setEditForm({ ...editForm, hostname: e.target.value })}
                    className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none font-mono focus:border-[#9E9E9E]"
                  />
                ) : (
                  <span className="text-xs font-mono text-[#E0E0E0] bg-[#121212] px-2.5 py-1 rounded border border-[#333333] inline-block">
                    {equipment.hostname || 'Não informado'}
                  </span>
                )}
              </div>
            </div>
          </section>

          {/* Card 3: Técnica & Licença */}
          <section className="bg-[#1E1E1E] rounded-lg border border-[#333333] p-6 flex flex-col gap-4 shadow-sm">
            <div className="flex items-center gap-2 text-[#9E9E9E] font-semibold text-xs uppercase tracking-wider border-b border-[#333333] pb-3">
              <Key className="w-4 h-4 text-[#9E9E9E]" />
              <h2>Técnica &amp; Licença</h2>
            </div>

            <div className="flex flex-col gap-4">
              {/* Last Maintenance */}
              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1 font-mono">
                  Última Manutenção
                </span>
                {isEditing ? (
                  <input
                    type="date"
                    value={editForm.last_maintenance_at}
                    onChange={(e) => setEditForm({ ...editForm, last_maintenance_at: e.target.value })}
                    className="w-full bg-[#121212] border border-[#333333] rounded-md px-3 py-1.5 text-xs text-[#E0E0E0] outline-none"
                  />
                ) : (
                  <div className="flex items-center gap-2 mt-1 text-[#E0E0E0]">
                    <Calendar className="w-4 h-4 text-[#9E9E9E]" />
                    <span className="font-mono text-sm">{formatDate(equipment.last_maintenance_at)}</span>
                  </div>
                )}
              </div>

              {/* Windows Key (Masked with Eye button) */}
              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1 font-mono">
                  Chave Windows
                </span>
                {isEditing ? (
                  <input
                    type="text"
                    value={editForm.windows_product_key}
                    onChange={(e) => setEditForm({ ...editForm, windows_product_key: e.target.value })}
                    placeholder="Digite nova chave para alterar..."
                    className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none font-mono focus:border-[#9E9E9E]"
                  />
                ) : (
                  <div className="mt-1 flex items-center justify-between bg-[#121212] border border-[#333333] rounded-md px-3 py-2">
                    <span className="font-mono text-xs text-[#E0E0E0] truncate">
                      {hasWindowsKey
                        ? showWindowsKey
                          ? revealedWindowsKey || '•••••••••••••••••••••••••'
                          : '•••••••••••••••••••••••••'
                        : 'Nenhuma chave registrada'}
                    </span>
                    {hasWindowsKey && (
                      <button
                        onClick={handleToggleWindowsKey}
                        disabled={loadingWindowsKey}
                        className="p-1 text-[#9E9E9E] hover:text-white transition-colors cursor-pointer"
                        title={showWindowsKey ? 'Ocultar Chave' : 'Mostrar Chave'}
                      >
                        {loadingWindowsKey ? (
                          <div className="w-4 h-4 border-2 border-[#9E9E9E] border-t-white rounded-full animate-spin" />
                        ) : showWindowsKey ? (
                          <EyeOff className="w-4 h-4" />
                        ) : (
                          <Eye className="w-4 h-4" />
                        )}
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* Notes */}
              <div>
                <span className="text-[10px] font-bold text-[#9E9E9E] uppercase tracking-wider block mb-1 font-mono">
                  Observações Técnicas
                </span>
                {isEditing ? (
                  <textarea
                    value={editForm.notes}
                    onChange={(e) => setEditForm({ ...editForm, notes: e.target.value })}
                    rows={2}
                    className="w-full bg-[#121212] border border-[#333333] rounded-md px-2.5 py-1.5 text-xs text-white outline-none focus:border-[#9E9E9E] resize-none"
                  />
                ) : (
                  <p className="text-xs text-[#9E9E9E] bg-[#121212] border border-[#333333] rounded-md p-2.5 whitespace-pre-wrap min-h-[44px]">
                    {equipment.notes || 'Nenhuma observação informada.'}
                  </p>
                )}
              </div>
            </div>
          </section>
        </div>

        {/* Unified History Section */}
        <section className="bg-[#1E1E1E] rounded-lg border border-[#333333] p-6 shadow-sm space-y-4">
          <div className="flex items-center justify-between border-b border-[#333333] pb-3">
            <div className="flex items-center gap-2 text-white font-semibold text-sm">
              <History className="w-4 h-4 text-[#9E9E9E]" />
              <h2>Histórico de Movimentações &amp; Manutenções</h2>
            </div>
            <span className="text-xs font-mono text-[#9E9E9E]">
              Total de registros: {activities.length}
            </span>
          </div>

          {activities.length === 0 ? (
            <div className="py-12 text-center text-[#9E9E9E] space-y-1">
              <FileText className="w-7 h-7 mx-auto text-[#9E9E9E]/60 mb-2" />
              <p className="text-sm font-medium text-white">Nenhum histórico registrado</p>
              <p className="text-xs">Nenhuma atividade de movimentação ou manutenção registrada.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {activities.map((act) => {
                if (act.itemType === 'movement') {
                  const mov = act.movement;
                  const originName =
                    typeof mov.origin_sector === 'object' && mov.origin_sector !== null
                      ? mov.origin_sector.name
                      : mov.origin_location || 'Origem não informada';
                  const destName =
                    typeof mov.destination_sector === 'object' && mov.destination_sector !== null
                      ? mov.destination_sector.name
                      : mov.destination_location || 'Destino não informado';

                  return (
                    <article
                      key={act.id}
                      className="bg-[#121212] border border-[#333333] rounded-lg p-4 flex items-start gap-4 hover:border-gray-600 transition-colors"
                    >
                      <div className="w-10 h-10 rounded-lg bg-[#1E1E1E] border border-[#333333] flex items-center justify-center shrink-0 text-[#9E9E9E]">
                        <ArrowRightLeft className="w-4 h-4" />
                      </div>

                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-2 mb-1">
                          <span className="text-sm font-medium text-white">Movimentação de Setor</span>
                          <span className="text-xs text-[#9E9E9E] font-mono">
                            {formatDateTime(act.date)}
                          </span>
                        </div>

                        <div className="flex items-center gap-2 text-xs font-semibold text-[#E0E0E0] mt-1">
                          <span className="px-2 py-0.5 rounded bg-[#1E1E1E] border border-[#333333]">
                            {originName}
                          </span>
                          <ArrowRight className="w-3.5 h-3.5 text-[#9E9E9E]" />
                          <span className="px-2 py-0.5 rounded bg-white text-[#121212]">
                            {destName}
                          </span>
                        </div>

                        {mov.notes && (
                          <p className="text-xs text-[#9E9E9E] mt-2 bg-[#1E1E1E]/60 p-2.5 rounded border border-[#333333]">
                            {mov.notes}
                          </p>
                        )}
                      </div>
                    </article>
                  );
                }

                // Maintenance item
                const maint = act.maintenance;
                const maintTypeName =
                  typeof maint.maintenance_type === 'object' && maint.maintenance_type !== null
                    ? maint.maintenance_type.name
                    : maint.maintenance_type || 'Manutenção';
                const maintDate = (maint as any).started_at || maint.maintenance_date || maint.created_at;
                const isOpenMaintenance = !maint.completed_at;

                return (
                  <article
                    key={act.id}
                    className="bg-[#121212] border border-[#333333] rounded-lg p-4 flex items-start gap-4 hover:border-gray-600 transition-colors"
                  >
                    <div className="w-10 h-10 rounded-lg bg-[#1E1E1E] border border-[#333333] flex items-center justify-center shrink-0 text-[#9E9E9E]">
                      <Wrench className="w-4 h-4" />
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium text-white">Manutenção Técnica</span>
                          <span className="text-[10px] px-1.5 py-0.2 rounded bg-amber-500/10 text-amber-400 font-mono">
                            {maintTypeName}
                          </span>
                          {isOpenMaintenance ? (
                            <span className="text-[10px] px-1.5 py-0.2 rounded bg-yellow-500/20 text-yellow-300 font-medium">
                              Em andamento
                            </span>
                          ) : (
                            <span className="text-[10px] px-1.5 py-0.2 rounded bg-emerald-500/20 text-emerald-400 font-medium flex items-center gap-1">
                              <CheckCircle2 className="w-3 h-3" /> Concluída em {formatDate(maint.completed_at)}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-3">
                          <div className="flex items-center gap-1 text-xs text-[#9E9E9E] font-mono">
                            <Calendar className="w-3.5 h-3.5 text-[#9E9E9E]" />
                            <span>{formatDate(maintDate)}</span>
                          </div>

                          {/* Action Buttons: Complete / Edit */}
                          <div className="flex items-center gap-1">
                            {isOpenMaintenance && (
                              <button
                                onClick={() => handleOpenCompleteModal(maint)}
                                className="flex items-center gap-1 px-2 py-0.5 text-xs bg-emerald-600 hover:bg-emerald-500 text-white rounded transition-colors cursor-pointer"
                                title="Concluir manutenção"
                              >
                                <Check className="w-3 h-3" />
                                <span>Concluir</span>
                              </button>
                            )}
                            <button
                              onClick={() => setEditingMaintenance(maint)}
                              className="p-1 text-[#9E9E9E] hover:text-white transition-colors cursor-pointer"
                              title="Editar manutenção"
                            >
                              <Edit className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      </div>

                      <p className="text-sm text-white font-medium whitespace-pre-wrap mt-1 leading-relaxed">
                        {maint.description}
                      </p>

                      {maint.notes && (
                        <p className="text-xs text-[#9E9E9E] mt-2 bg-[#1E1E1E]/60 p-2.5 rounded border border-[#333333]">
                          Obs: {maint.notes}
                        </p>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </main>

      {/* Modal Movimentar */}
      <MovementModal
        isOpen={isMovementModalOpen}
        equipmentId={equipment.id}
        currentLocation={currentSectorName}
        locations={locations}
        onClose={() => setIsMovementModalOpen(false)}
        onSuccess={() => fetchEquipmentDetail(equipment.id)}
        onLocationCreated={(newLoc) => setLocations((prev) => [...prev, newLoc])}
      />

      {/* Modal Registrar Manutenção */}
      <MaintenanceModal
        isOpen={isMaintenanceModalOpen}
        equipmentId={equipment.id}
        onClose={() => setIsMaintenanceModalOpen(false)}
        onSuccess={() => fetchEquipmentDetail(equipment.id)}
      />

      {/* Modal Editar Manutenção */}
      <EditMaintenanceModal
        isOpen={Boolean(editingMaintenance)}
        equipmentId={equipment.id}
        maintenance={editingMaintenance}
        onClose={() => setEditingMaintenance(null)}
        onSuccess={() => fetchEquipmentDetail(equipment.id)}
      />

      {/* Modal Concluir Manutenção (Bug #4) */}
      {completingMaintenance && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-fade-in-overlay">
          <div className="bg-zinc-950 border border-zinc-800 rounded-2xl shadow-dropdown w-full max-w-md overflow-hidden animate-fade-in">
            <div className="flex items-center justify-between px-5 py-3.5 border-b border-zinc-800 bg-zinc-900/60">
              <div className="flex items-center gap-2">
                <div className="p-1.5 bg-zinc-900 border border-zinc-800 text-zinc-300 rounded-lg">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                </div>
                <h2 className="text-xs font-bold text-zinc-100 tracking-tight uppercase">Concluir Manutenção</h2>
              </div>
              <button
                onClick={() => setCompletingMaintenance(null)}
                className="p-1 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleConfirmCompleteMaintenance} className="p-5 space-y-4">
              <div>
                <label className="block text-[11px] font-medium text-zinc-300 mb-1">
                  Nova Situação do Equipamento *
                </label>
                <select
                  value={completeStatusId}
                  onChange={(e) => setCompleteStatusId(Number(e.target.value))}
                  required
                  className="w-full bg-zinc-900 border border-zinc-800 rounded-lg px-3 py-1.5 text-xs text-zinc-100 focus:border-zinc-500 outline-none"
                >
                  <option value="" disabled>Selecione a situação pós-manutenção...</option>
                  {statuses.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-medium text-zinc-300 mb-1">
                  Notas de Conclusão / Observações
                </label>
                <textarea
                  value={completeNotes}
                  onChange={(e) => setCompleteNotes(e.target.value)}
                  placeholder="Ex: Equipamento reparado e testado com sucesso."
                  rows={3}
                  className="w-full bg-zinc-900 border border-zinc-800 rounded-lg px-3 py-1.5 text-xs text-zinc-100 focus:border-zinc-500 outline-none resize-none placeholder:text-zinc-500"
                />
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-zinc-800">
                <button
                  type="button"
                  onClick={() => setCompletingMaintenance(null)}
                  className="px-3.5 py-1.5 bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300 rounded-xl text-xs font-medium transition-all cursor-pointer"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={submittingComplete || !completeStatusId}
                  className="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl text-xs font-semibold transition-all shadow-sm disabled:opacity-50 cursor-pointer flex items-center gap-1.5"
                >
                  {submittingComplete ? 'Concluindo...' : 'Confirmar Conclusão'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
