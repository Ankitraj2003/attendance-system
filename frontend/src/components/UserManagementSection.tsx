import React, { useEffect, useState } from 'react';
import { ShieldCheck, KeyRound, UserPlus, RefreshCw, Search, Power, CheckCircle2, AlertCircle } from 'lucide-react';
import { api } from '../api';
import { User, UserDirectoryItem } from '../types';

interface UserManagementSectionProps {
  currentUser: User;
}

const ROLE_OPTIONS = ['SUPER_ADMIN', 'HR_ADMIN', 'MANAGER', 'EMPLOYEE', 'AUDITOR'];

export const UserManagementSection: React.FC<UserManagementSectionProps> = ({ currentUser }) => {
  const [users, setUsers] = useState<UserDirectoryItem[]>([]);
  const [dryRun, setDryRun] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('ALL');
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const perms = currentUser.permissions || [];
  const isSuperAdmin =
    currentUser.role === 'SUPER_ADMIN' ||
    currentUser.role === 'ADMIN' ||
    perms.includes('role.grant');
  const canProvision = isSuperAdmin || perms.includes('user.provision');

  const loadData = async () => {
    try {
      setLoading(true);
      setErrorMessage(null);
      const [userList, dryRunRes] = await Promise.all([
        api.getUsers({ role: roleFilter, search }),
        canProvision ? api.getProvisioningDryRun() : Promise.resolve(null),
      ]);
      setUsers(userList);
      setDryRun(dryRunRes);
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to load users');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [roleFilter]);

  const handleRoleChange = async (userId: number, newRole: string) => {
    try {
      setBusyId(`role-${userId}`);
      setStatusMessage(null);
      setErrorMessage(null);
      const res = await api.updateUserRole(userId, newRole);
      setStatusMessage(res.message);
      await loadData();
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to update role');
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleStatus = async (userId: number) => {
    try {
      setBusyId(`status-${userId}`);
      setStatusMessage(null);
      setErrorMessage(null);
      const res = await api.toggleUserStatus(userId);
      setStatusMessage(res.message);
      await loadData();
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to update status');
    } finally {
      setBusyId(null);
    }
  };

  const handleInitiateReset = async (u: UserDirectoryItem) => {
    try {
      setBusyId(`reset-${u.id}`);
      setStatusMessage(null);
      setErrorMessage(null);
      const res = await api.adminInitiatePasswordReset(u.id);
      const devNote = res.dev_reset_token ? ` — One-Time Login Token (share once): ${res.dev_reset_token}` : '';
      setStatusMessage(`${res.message}${devNote}`);
      await loadData();
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to initiate password reset');
    } finally {
      setBusyId(null);
    }
  };

  const handleProvisionEmployee = async (employeeId: string) => {
    try {
      setBusyId(`prov-${employeeId}`);
      setStatusMessage(null);
      setErrorMessage(null);
      const res = await api.provisionEmployeeAccount(employeeId);
      const devNote = res.dev_activation_token ? ` — One-Time Login Token (share once): ${res.dev_activation_token}` : '';
      setStatusMessage(`${res.message}${devNote}`);
      await loadData();
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to provision employee account');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="glass-panel rounded-2xl p-5 border border-white/80 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-[#16194F] flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-[#00A3E0]" />
            <span>Users, Roles &amp; Account Provisioning</span>
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Five-role access control (Super Admin, HR Admin, Manager, Employee, Auditor), forced password resets, and verified email linking.
          </p>
        </div>
        <button
          type="button"
          onClick={loadData}
          className="cursor-pointer px-3 py-2 rounded-xl text-xs font-semibold bg-white/80 hover:bg-slate-50 text-slate-700 border border-slate-200 flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {statusMessage && (
        <div className="p-3 rounded-xl bg-emerald-50 text-emerald-800 text-xs border border-emerald-200 flex items-center gap-2 break-all">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
          <span>{statusMessage}</span>
        </div>
      )}
      {errorMessage && (
        <div className="p-3 rounded-xl bg-red-50 text-red-700 text-xs border border-red-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* User Directory Table */}
      <div className="glass-panel rounded-2xl p-5 border border-white/80 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-bold text-[#16194F]">System User Accounts ({users.length})</h3>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') loadData(); }}
                placeholder="Search email, user, ID..."
                className="glass-input pl-8 pr-3 py-1.5 rounded-xl text-xs"
              />
            </div>
            <select
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              className="glass-input px-3 py-1.5 rounded-xl text-xs font-semibold text-[#16194F]"
            >
              <option value="ALL">All Roles</option>
              {ROLE_OPTIONS.map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
          </div>
        </div>

        {loading ? (
          <div className="py-10 text-center text-xs text-slate-400">Loading user accounts...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 text-slate-400 font-semibold">
                  <th className="pb-2">Login Email / User</th>
                  <th className="pb-2">Linked Employee</th>
                  <th className="pb-2">Role</th>
                  <th className="pb-2">Status</th>
                  <th className="pb-2 text-right">Security Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => (
                  <tr key={u.id} className="hover:bg-white/60">
                    <td className="py-2.5">
                      <div className="font-bold text-[#16194F]">{u.email}</div>
                      <div className="text-[10px] text-slate-400 font-mono">@{u.username}</div>
                    </td>
                    <td className="py-2.5 text-slate-600">
                      {u.linked_employee_id ? (
                        <span>
                          <span className="font-mono font-bold text-slate-700">{u.linked_employee_id}</span>{' '}
                          — {u.linked_employee_name}
                        </span>
                      ) : (
                        <span className="text-slate-400 italic">Unlinked</span>
                      )}
                    </td>
                    <td className="py-2.5">
                      {isSuperAdmin ? (
                        <select
                          value={u.canonical_role}
                          disabled={busyId === `role-${u.id}`}
                          onChange={(e) => handleRoleChange(u.id, e.target.value)}
                          className="glass-input px-2 py-1 rounded-lg text-[11px] font-bold text-[#16194F]"
                        >
                          {ROLE_OPTIONS.map((r) => (
                            <option key={r} value={r}>{r}</option>
                          ))}
                        </select>
                      ) : (
                        <span className="px-2 py-0.5 rounded bg-indigo-100 text-indigo-800 text-[10px] font-bold">
                          {u.canonical_role}
                        </span>
                      )}
                    </td>
                    <td className="py-2.5">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          u.account_status === 'ACTIVE'
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-red-100 text-red-800'
                        }`}
                      >
                        {u.account_status}
                      </span>
                      {u.must_change_password && (
                        <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-semibold">
                          Reset Pending
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 text-right space-x-1.5">
                      {isSuperAdmin && (
                        <>
                          <button
                            type="button"
                            disabled={busyId === `reset-${u.id}`}
                            onClick={() => handleInitiateReset(u)}
                            className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200"
                            title="Initiate one-time password reset and revoke all active sessions"
                          >
                            <KeyRound className="w-3 h-3" />
                            <span>Reset Password</span>
                          </button>
                          <button
                            type="button"
                            disabled={busyId === `status-${u.id}` || u.id === currentUser.id}
                            onClick={() => handleToggleStatus(u.id)}
                            className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-white hover:bg-slate-100 disabled:opacity-40 text-slate-700 border border-slate-200"
                            title="Activate or deactivate user account"
                          >
                            <Power className="w-3 h-3" />
                            <span>{u.account_status === 'ACTIVE' ? 'Disable' : 'Enable'}</span>
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Employee Email Account Provisioning Dry-Run */}
      {canProvision && dryRun && (
        <div className="glass-panel rounded-2xl p-5 border border-white/80 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-[#16194F] flex items-center gap-1.5">
                <UserPlus className="w-4 h-4 text-[#00A3E0]" />
                <span>Employee Email Login Provisioning (Safe Dry-Run)</span>
              </h3>
              <p className="text-[11px] text-slate-500">
                Links existing employees to verified work-email accounts via <code>employees.user_id</code> without altering attendance history.
              </p>
            </div>
            <div className="flex items-center gap-2 text-[11px] font-bold">
              <span className="px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-800 border border-emerald-200">
                Eligible: {dryRun.summary.eligible_for_provisioning}
              </span>
              <span className="px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-800 border border-indigo-200">
                Linked: {dryRun.summary.already_linked}
              </span>
              <span className="px-2.5 py-1 rounded-lg bg-amber-50 text-amber-800 border border-amber-200">
                Exceptions: {dryRun.summary.exceptions}
              </span>
            </div>
          </div>

          {dryRun.eligible.length === 0 ? (
            <p className="text-xs text-slate-400 italic py-4 text-center">
              All eligible active employees are already linked to login accounts.
            </p>
          ) : (
            <div className="overflow-x-auto max-h-64">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-100 text-slate-400 font-semibold">
                    <th className="pb-2">Employee ID</th>
                    <th className="pb-2">Name</th>
                    <th className="pb-2">Department</th>
                    <th className="pb-2">Verified Work Email</th>
                    <th className="pb-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {dryRun.eligible.map((emp: any) => (
                    <tr key={emp.employee_id} className="hover:bg-white/60">
                      <td className="py-2 font-mono font-bold text-slate-700">{emp.employee_id}</td>
                      <td className="py-2 font-semibold text-[#16194F]">{emp.name}</td>
                      <td className="py-2 text-slate-600">{emp.department}</td>
                      <td className="py-2 font-mono text-slate-600">{emp.work_email}</td>
                      <td className="py-2 text-right">
                        <button
                          type="button"
                          disabled={busyId === `prov-${emp.employee_id}`}
                          onClick={() => handleProvisionEmployee(emp.employee_id)}
                          className="cursor-pointer px-3 py-1 rounded-lg text-[11px] font-bold bg-[#16194F] hover:bg-[#1E2568] text-white"
                        >
                          {busyId === `prov-${emp.employee_id}` ? 'Provisioning...' : 'Provision Login'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
