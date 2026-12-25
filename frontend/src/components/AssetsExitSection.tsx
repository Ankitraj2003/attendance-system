import React, { useEffect, useState } from 'react';
import { Laptop, LogOut, Plus, CheckCircle2, AlertCircle, RotateCcw, UserCheck } from 'lucide-react';
import { api } from '../api';

export const AssetsExitSection: React.FC = () => {
  const [subTab, setSubTab] = useState<'assets' | 'exits'>('assets');
  const [assets, setAssets] = useState<any[]>([]);
  const [exits, setExits] = useState<any[]>([]);
  const [employees, setEmployees] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Asset create form
  const [assetTag, setAssetTag] = useState('');
  const [category, setCategory] = useState('LAPTOP');
  const [brandModel, setBrandModel] = useState('');
  const [serialNumber, setSerialNumber] = useState('');
  const [assignEmpMap, setAssignEmpMap] = useState<Record<number, string>>({});

  // Exit create form
  const [exitEmpId, setExitEmpId] = useState('');
  const [resignationDate, setResignationDate] = useState('');
  const [lastWorkingDate, setLastWorkingDate] = useState('');
  const [exitReason, setExitReason] = useState('');

  const loadAll = async () => {
    try {
      setLoading(true);
      const [aList, eList, empList] = await Promise.all([
        api.getAssets(),
        api.getExitCases(),
        api.getEmployees(),
      ]);
      setAssets(aList);
      setExits(eList);
      setEmployees(empList);
    } catch (err: any) {
      setError(err.message || 'Failed to load Assets & Exit data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleCreateAsset = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setBusy(true);
      setError(null);
      setNotice(null);
      await api.createAsset({
        asset_tag: assetTag,
        category,
        brand_model: brandModel,
        serial_number: serialNumber || undefined,
      });
      setAssetTag('');
      setBrandModel('');
      setSerialNumber('');
      setNotice('Company asset registered.');
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Failed to register asset');
    } finally {
      setBusy(false);
    }
  };

  const handleAssignAsset = async (assetId: number) => {
    const targetEmp = assignEmpMap[assetId];
    if (!targetEmp) return;
    try {
      setBusy(true);
      setError(null);
      setNotice(null);
      await api.assignAsset(assetId, { employee_id: targetEmp });
      setNotice(`Asset assigned to ${targetEmp}.`);
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Failed to assign asset');
    } finally {
      setBusy(false);
    }
  };

  const handleReturnAsset = async (assetId: number) => {
    try {
      setBusy(true);
      setError(null);
      setNotice(null);
      await api.returnAsset(assetId, { condition_on_return: 'GOOD', next_status: 'AVAILABLE' });
      setNotice('Asset marked as returned and available.');
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Failed to return asset');
    } finally {
      setBusy(false);
    }
  };

  const handleInitiateExit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setBusy(true);
      setError(null);
      setNotice(null);
      await api.initiateExit({
        employee_id: exitEmpId,
        resignation_date: resignationDate,
        last_working_date: lastWorkingDate,
        reason: exitReason,
      });
      setExitEmpId('');
      setResignationDate('');
      setLastWorkingDate('');
      setExitReason('');
      setNotice('Exit clearance case initiated.');
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Failed to initiate exit case');
    } finally {
      setBusy(false);
    }
  };

  const handleToggleClearance = async (exitId: number, field: 'it_access_revoked' | 'knowledge_transfer_done' | 'hr_exit_interview_done', value: boolean) => {
    try {
      setBusy(true);
      setError(null);
      await api.updateExitClearance(exitId, { [field]: value });
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Failed to update clearance');
    } finally {
      setBusy(false);
    }
  };

  const handleCompleteExit = async (exitId: number) => {
    try {
      setBusy(true);
      setError(null);
      setNotice(null);
      await api.completeExit(exitId);
      setNotice('Exit completed: employee deactivated and active sessions revoked.');
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Cannot complete exit yet');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="glass-panel rounded-2xl p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 border border-white/80">
        <div>
          <h2 className="text-lg font-bold text-[#16194F]">Assets &amp; Exit Management</h2>
          <p className="text-xs text-slate-500">
            Track company hardware/ID cards and enforce asset return + clearance gates before offboarding.
          </p>
        </div>
        <div className="flex items-center gap-1 bg-white/70 p-1 rounded-xl border border-slate-200 text-xs font-bold">
          <button
            type="button"
            onClick={() => setSubTab('assets')}
            className={`cursor-pointer px-3 py-1.5 rounded-lg flex items-center gap-1.5 ${
              subTab === 'assets' ? 'bg-[#16194F] text-white' : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Laptop className="w-3.5 h-3.5" />
            <span>Company Assets ({assets.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setSubTab('exits')}
            className={`cursor-pointer px-3 py-1.5 rounded-lg flex items-center gap-1.5 ${
              subTab === 'exits' ? 'bg-[#16194F] text-white' : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Exit Clearances ({exits.length})</span>
          </button>
        </div>
      </div>

      {notice && (
        <div className="p-3 rounded-xl bg-emerald-50 text-emerald-800 text-xs border border-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
          <span>{notice}</span>
        </div>
      )}
      {error && (
        <div className="p-3 rounded-xl bg-red-50 text-red-700 text-xs border border-red-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="py-12 text-center text-xs text-slate-400">Loading...</div>
      ) : subTab === 'assets' ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="glass-panel rounded-2xl p-5 border border-white/80">
            <h3 className="text-sm font-bold text-[#16194F] mb-3 flex items-center gap-1.5">
              <Plus className="w-4 h-4 text-[#00A3E0]" />
              <span>Register New Asset</span>
            </h3>
            <form onSubmit={handleCreateAsset} className="space-y-3">
              <input
                type="text"
                required
                placeholder="Asset Tag (e.g. EXP-LAP-001)"
                value={assetTag}
                onChange={(e) => setAssetTag(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs"
              />
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs font-semibold text-[#16194F]"
              >
                {['LAPTOP', 'MONITOR', 'PHONE', 'ID_CARD', 'ACCESS_CARD', 'PERIPHERAL', 'OTHER'].map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
              <input
                type="text"
                required
                placeholder="Brand & Model (e.g. ThinkPad T14)"
                value={brandModel}
                onChange={(e) => setBrandModel(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs"
              />
              <input
                type="text"
                placeholder="Serial Number (optional)"
                value={serialNumber}
                onChange={(e) => setSerialNumber(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs"
              />
              <button
                type="submit"
                disabled={busy}
                className="cursor-pointer w-full py-2 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] text-white"
              >
                {busy ? 'Saving...' : 'Register Asset'}
              </button>
            </form>
          </div>

          <div className="lg:col-span-2 glass-panel rounded-2xl p-5 border border-white/80">
            <h3 className="text-sm font-bold text-[#16194F] mb-3">Asset Inventory</h3>
            {assets.length === 0 ? (
              <p className="text-xs text-slate-400 italic py-6 text-center">No assets registered yet.</p>
            ) : (
              <div className="space-y-2.5 max-h-[460px] overflow-y-auto">
                {assets.map((a) => (
                  <div key={a.id} className="p-3 rounded-xl bg-white/75 border border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                    <div>
                      <div className="font-bold text-[#16194F]">
                        {a.asset_tag} · {a.brand_model}{' '}
                        <span className="text-[10px] font-mono text-slate-400">({a.category})</span>
                      </div>
                      <div className="text-[11px] text-slate-500">
                        Status: <strong>{a.status}</strong>
                        {a.assigned_employee_id ? ` · Assigned to ${a.assigned_employee_id}` : ''}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {a.status === 'AVAILABLE' && (
                        <>
                          <select
                            value={assignEmpMap[a.id] || ''}
                            onChange={(e) => setAssignEmpMap((m) => ({ ...m, [a.id]: e.target.value }))}
                            className="glass-input px-2 py-1 rounded-lg text-[11px]"
                          >
                            <option value="">Select Employee...</option>
                            {employees.filter((emp) => emp.account_status === 'ACTIVE').map((emp) => (
                              <option key={emp.employee_id} value={emp.employee_id}>
                                {emp.employee_id} — {emp.name}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            disabled={busy || !assignEmpMap[a.id]}
                            onClick={() => handleAssignAsset(a.id)}
                            className="cursor-pointer px-2.5 py-1 rounded-lg text-[11px] font-bold bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white flex items-center gap-1"
                          >
                            <UserCheck className="w-3 h-3" /> Assign
                          </button>
                        </>
                      )}
                      {a.status === 'ASSIGNED' && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleReturnAsset(a.id)}
                          className="cursor-pointer px-2.5 py-1 rounded-lg text-[11px] font-bold bg-amber-50 hover:bg-amber-100 text-amber-700 border border-amber-200 flex items-center gap-1"
                        >
                          <RotateCcw className="w-3 h-3" /> Mark Returned
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="glass-panel rounded-2xl p-5 border border-white/80">
            <h3 className="text-sm font-bold text-[#16194F] mb-3">Initiate Employee Exit</h3>
            <form onSubmit={handleInitiateExit} className="space-y-3">
              <select
                required
                value={exitEmpId}
                onChange={(e) => setExitEmpId(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs"
              >
                <option value="">Select Active Employee...</option>
                {employees.filter((emp) => emp.account_status === 'ACTIVE').map((emp) => (
                  <option key={emp.employee_id} value={emp.employee_id}>
                    {emp.employee_id} — {emp.name}
                  </option>
                ))}
              </select>
              <div>
                <label className="text-[11px] font-semibold text-slate-600 block mb-1">Resignation Date</label>
                <input
                  type="date"
                  required
                  value={resignationDate}
                  onChange={(e) => setResignationDate(e.target.value)}
                  className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                />
              </div>
              <div>
                <label className="text-[11px] font-semibold text-slate-600 block mb-1">Last Working Date</label>
                <input
                  type="date"
                  required
                  value={lastWorkingDate}
                  onChange={(e) => setLastWorkingDate(e.target.value)}
                  className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                />
              </div>
              <textarea
                required
                rows={3}
                placeholder="Reason for separation..."
                value={exitReason}
                onChange={(e) => setExitReason(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs"
              />
              <button
                type="submit"
                disabled={busy}
                className="cursor-pointer w-full py-2 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] text-white"
              >
                {busy ? 'Creating...' : 'Initiate Exit Case'}
              </button>
            </form>
          </div>

          <div className="lg:col-span-2 glass-panel rounded-2xl p-5 border border-white/80">
            <h3 className="text-sm font-bold text-[#16194F] mb-3">Exit Clearance Cases</h3>
            {exits.length === 0 ? (
              <p className="text-xs text-slate-400 italic py-6 text-center">No exit cases recorded.</p>
            ) : (
              <div className="space-y-3 max-h-[460px] overflow-y-auto">
                {exits.map((ec) => (
                  <div key={ec.id} className="p-4 rounded-xl bg-white/75 border border-slate-200 space-y-2.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <div className="font-bold text-[#16194F]">
                          {ec.employee_name} ({ec.employee_id})
                        </div>
                        <div className="text-[11px] text-slate-500">
                          Resigned: {ec.resignation_date} · LWD: {ec.last_working_date} · {ec.reason}
                        </div>
                      </div>
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        ec.status === 'COMPLETED' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'
                      }`}>
                        {ec.status}
                      </span>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
                      <div className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold ${
                        ec.assets_cleared ? 'bg-emerald-50 border-emerald-200 text-emerald-700' : 'bg-red-50 border-red-200 text-red-700'
                      }`}>
                        Assets: {ec.assets_cleared ? 'Cleared' : `${ec.unreturned_assets_count} Unreturned`}
                      </div>
                      {([
                        { field: 'it_access_revoked', label: 'IT Access Revoked' },
                        { field: 'knowledge_transfer_done', label: 'KT Complete' },
                        { field: 'hr_exit_interview_done', label: 'HR Exit Interview' },
                      ] as const).map((chk) => (
                        <label key={chk.field} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-50 border border-slate-200 cursor-pointer text-[11px]">
                          <input
                            type="checkbox"
                            disabled={busy || ec.status !== 'CLEARANCE_PENDING'}
                            checked={Boolean(ec[chk.field])}
                            onChange={(e) => handleToggleClearance(ec.id, chk.field, e.target.checked)}
                          />
                          <span>{chk.label}</span>
                        </label>
                      ))}
                    </div>

                    {ec.status === 'CLEARANCE_PENDING' && (
                      <div className="flex justify-end pt-1">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleCompleteExit(ec.id)}
                          className="cursor-pointer px-3 py-1.5 rounded-lg text-[11px] font-bold bg-[#16194F] hover:bg-[#1E2568] text-white"
                        >
                          Complete Exit &amp; Revoke Access
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
