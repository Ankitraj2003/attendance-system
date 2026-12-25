import React, { useEffect, useState } from 'react';
import {
  Calendar,
  CheckCircle2,
  Clock,
  ChevronLeft,
  ChevronRight,
  User as UserIcon,
  FileUp,
  LogIn,
  LogOut,
  AlertCircle,
  Save,
  Download,
  FolderOpen,
  Trash2,
} from 'lucide-react';
import { api } from '../api';

const getCurrentMonthStr = (): string => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
};

const getMonthBounds = (ym: string) => {
  const [yStr, mStr] = ym.split('-');
  const lastDay = new Date(Number(yStr), Number(mStr), 0).getDate();
  return {
    startDate: `${yStr}-${mStr}-01`,
    endDate: `${yStr}-${mStr}-${String(lastDay).padStart(2, '0')}`,
  };
};

const shiftMonth = (ym: string, delta: number): string => {
  const [yStr, mStr] = ym.split('-');
  const d = new Date(Number(yStr), Number(mStr) - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};

const formatMonthLabel = (ym: string): string => {
  const [yStr, mStr] = ym.split('-');
  return new Date(Number(yStr), Number(mStr) - 1, 1).toLocaleDateString('en-US', {
    month: 'long',
    year: 'numeric',
  });
};

export const EmployeeSelfDashboard: React.FC = () => {
  const currentMonth = getCurrentMonthStr();
  const [selectedMonth, setSelectedMonth] = useState(currentMonth);
  const [subTab, setSubTab] = useState<'overview' | 'leave' | 'documents' | 'profile'>('overview');
  const [data, setData] = useState<any | null>(null);
  const [profileData, setProfileData] = useState<any | null>(null);
  const [documents, setDocuments] = useState<any[]>([]);
  const [myLetters, setMyLetters] = useState<any[]>([]);
  const [leaveBalances, setLeaveBalances] = useState<any | null>(null);
  const [docCategory, setDocCategory] = useState('ID_PROOF');
  const [docTitle, setDocTitle] = useState('');
  const [docFile, setDocFile] = useState<File | null>(null);
  const [ecName, setEcName] = useState('');
  const [ecRel, setEcRel] = useState('');
  const [ecPhone, setEcPhone] = useState('');
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Leave form state (CL & MEDICAL only; supporting doc shown only for MEDICAL)
  const [leaveType, setLeaveType] = useState<'CL' | 'MEDICAL'>('CL');
  const [leaveStart, setLeaveStart] = useState('');
  const [leaveEnd, setLeaveEnd] = useState('');
  const [leaveReason, setLeaveReason] = useState('');
  const [leaveFile, setLeaveFile] = useState<File | null>(null);

  // Self-editable profile state
  const [phone, setPhone] = useState('');
  const [personalEmail, setPersonalEmail] = useState('');
  const [currentAddress, setCurrentAddress] = useState('');
  const [bloodGroup, setBloodGroup] = useState('');

  const { startDate, endDate } = getMonthBounds(selectedMonth);

  const loadDashboard = async () => {
    try {
      setLoading(true);
      setError(null);
      const [dash, prof, docs, lets, bals] = await Promise.all([
        api.getMyDashboard(startDate, endDate),
        api.getMyProfile(),
        api.getMyDocuments().catch(() => []),
        api.getMyLetters().catch(() => []),
        api.getMyLeaveBalances().catch(() => null),
      ]);
      setData(dash);
      setProfileData(prof);
      setDocuments(docs);
      setMyLetters(lets);
      setLeaveBalances(bals);
      if (prof?.profile_details) {
        setPhone(prof.profile_details.phone_number || '');
        setPersonalEmail(prof.profile_details.personal_email || '');
        setCurrentAddress(prof.profile_details.current_address || '');
        setBloodGroup(prof.profile_details.blood_group || '');
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load your personal dashboard');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, [selectedMonth]);

  const handleCheckIn = async () => {
    try {
      setActionBusy(true);
      setError(null);
      setNotice(null);
      const res = await api.myCheckIn('FULL_DAY');
      setNotice(res.message || 'Checked in successfully.');
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Check-in failed');
    } finally {
      setActionBusy(false);
    }
  };

  const handleCheckOut = async () => {
    try {
      setActionBusy(true);
      setError(null);
      setNotice(null);
      const res = await api.myCheckOut();
      setNotice(res.message || 'Checked out successfully.');
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Check-out failed');
    } finally {
      setActionBusy(false);
    }
  };

  const handleLeaveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (leaveType === 'MEDICAL' && !leaveFile) {
      setError('Supporting document is mandatory for Medical Leave.');
      return;
    }
    try {
      setActionBusy(true);
      setError(null);
      setNotice(null);
      const fd = new FormData();
      fd.append('leave_type', leaveType);
      fd.append('start_date', leaveStart);
      fd.append('end_date', leaveEnd);
      fd.append('reason', leaveReason);
      if (leaveType === 'MEDICAL' && leaveFile) {
        fd.append('document', leaveFile);
      }
      const res = await api.submitMyLeave(fd);
      setNotice(res.message || 'Leave request submitted.');
      setLeaveStart('');
      setLeaveEnd('');
      setLeaveReason('');
      setLeaveFile(null);
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Leave submission failed');
    } finally {
      setActionBusy(false);
    }
  };

  const handleCancelLeave = async (requestId: number) => {
    try {
      setActionBusy(true);
      setError(null);
      setNotice(null);
      const res = await api.cancelMyLeave(requestId, 'Cancelled by employee');
      setNotice(res.message || 'Leave request cancelled.');
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Failed to cancel leave request');
    } finally {
      setActionBusy(false);
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setActionBusy(true);
      setError(null);
      setNotice(null);
      const res = await api.updateMyProfile({
        phone_number: phone || undefined,
        personal_email: personalEmail || undefined,
        current_address: currentAddress || undefined,
        blood_group: bloodGroup || undefined,
      });
      setNotice(res.message || 'Profile updated.');
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Failed to update profile');
    } finally {
      setActionBusy(false);
    }
  };

  const handleUploadDocument = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!docFile || !docTitle.trim()) return;
    try {
      setActionBusy(true);
      setError(null);
      setNotice(null);
      const fd = new FormData();
      fd.append('category', docCategory);
      fd.append('title', docTitle.trim());
      fd.append('file', docFile);
      await api.uploadMyDocument(fd);
      setNotice('Document uploaded securely (Pending HR verification).');
      setDocTitle('');
      setDocFile(null);
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Document upload failed');
    } finally {
      setActionBusy(false);
    }
  };

  const handleAddEmergencyContact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ecName.trim() || !ecRel.trim() || !ecPhone.trim()) return;
    try {
      setActionBusy(true);
      setError(null);
      setNotice(null);
      await api.addMyEmergencyContact({
        contact_name: ecName.trim(),
        relationship_type: ecRel.trim(),
        phone_number: ecPhone.trim(),
      });
      setEcName('');
      setEcRel('');
      setEcPhone('');
      setNotice('Emergency contact added.');
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Failed to add emergency contact');
    } finally {
      setActionBusy(false);
    }
  };

  const formatIST = (timestamp?: string) => {
    if (!timestamp) return '-';
    try {
      return new Date(timestamp).toLocaleTimeString('en-IN', {
        timeZone: 'Asia/Kolkata',
        hour: '2-digit',
        minute: '2-digit',
        hour12: true,
      });
    } catch {
      return '-';
    }
  };

  if (loading && !data) {
    return (
      <div className="py-20 text-center text-slate-400">
        <div className="animate-spin w-8 h-8 border-3 border-[#00A3E0] border-t-transparent rounded-full mx-auto mb-3"></div>
        Loading your personal dashboard...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Month Selector */}
      <div className="glass-panel rounded-2xl p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 border border-white/80">
        <div>
          <h2 className="text-lg font-bold text-[#16194F]">
            My Personal Dashboard {data?.profile?.name ? `— ${data.profile.name}` : ''}
          </h2>
          <p className="text-xs text-slate-500">
            Authenticated self-service portal ({data?.profile?.employee_id} · {data?.profile?.department} · {data?.profile?.designation})
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 bg-white/70 p-1 rounded-xl border border-slate-200">
            <button
              type="button"
              onClick={() => setSelectedMonth((m) => shiftMonth(m, -1))}
              className="cursor-pointer p-1.5 rounded-lg hover:bg-slate-100 text-slate-600"
              title="Previous Month"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <input
              type="month"
              value={selectedMonth}
              max={currentMonth}
              onChange={(e) => { if (e.target.value) setSelectedMonth(e.target.value); }}
              className="glass-input px-2.5 py-1 rounded-lg text-xs font-bold text-[#16194F]"
            />
            <button
              type="button"
              disabled={selectedMonth >= currentMonth}
              onClick={() => setSelectedMonth((m) => { const n = shiftMonth(m, 1); return n > currentMonth ? currentMonth : n; })}
              className="cursor-pointer p-1.5 rounded-lg hover:bg-slate-100 disabled:opacity-40 text-slate-600"
              title="Next Month"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          <div className="flex items-center gap-1 bg-white/70 p-1 rounded-xl border border-slate-200 text-xs font-bold">
            {(['overview', 'leave', 'documents', 'profile'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setSubTab(t)}
                className={`cursor-pointer px-3 py-1.5 rounded-lg capitalize transition-colors ${
                  subTab === t ? 'bg-[#16194F] text-white' : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {t === 'overview' ? 'Attendance' : t === 'leave' ? 'Apply Leave' : t === 'documents' ? 'My Documents' : 'My Profile'}
              </button>
            ))}
          </div>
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

      {data && subTab === 'overview' && (
        <>
          {/* Today's Attendance Action Strip */}
          <div className="glass-card rounded-2xl p-4 border border-white/90 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <Clock className="w-5 h-5 text-[#00A3E0]" />
              <div className="text-xs">
                <div className="font-bold text-[#16194F]">Today&apos;s Attendance Status</div>
                <div className="text-slate-500">
                  {data.today_record
                    ? `Status: ${data.today_record.status} · In: ${data.today_record.check_in || '-'} · Out: ${data.today_record.check_out || '-'}`
                    : 'Not checked in yet today.'}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={actionBusy || Boolean(data.today_record?.is_checked_in)}
                onClick={handleCheckIn}
                className="cursor-pointer px-4 py-2 rounded-xl text-xs font-bold bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white flex items-center gap-1.5"
              >
                <LogIn className="w-3.5 h-3.5" />
                <span>Check In</span>
              </button>
              <button
                type="button"
                disabled={actionBusy || !data.today_record?.is_checked_in || Boolean(data.today_record?.is_checked_out)}
                onClick={handleCheckOut}
                className="cursor-pointer px-4 py-2 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] disabled:opacity-40 text-white flex items-center gap-1.5"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Check Out</span>
              </button>
            </div>
          </div>

          {/* KPI Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            {[
              { label: 'Present Days', val: data.kpis.recorded_present_days, color: 'text-emerald-600' },
              { label: 'Half Days', val: data.kpis.half_days, color: 'text-amber-600' },
              { label: 'Late Arrivals', val: data.kpis.late_arrivals, color: 'text-orange-600' },
              { label: 'Total Hours', val: `${data.kpis.total_working_hours} h`, color: 'text-indigo-600' },
              { label: 'Avg Daily Hours', val: `${data.kpis.average_daily_working_hours} h`, color: 'text-blue-600' },
              { label: 'Approved Leaves', val: data.kpis.approved_leaves, color: 'text-teal-600' },
            ].map((kpi, idx) => (
              <div key={idx} className="glass-card rounded-xl p-3 border border-white/80">
                <span className="text-[10px] font-semibold text-slate-400 uppercase block">{kpi.label}</span>
                <span className={`text-lg font-black font-mono mt-0.5 block ${kpi.color}`}>{kpi.val}</span>
              </div>
            ))}
          </div>

          {/* Attendance History Table */}
          <div className="glass-panel rounded-2xl p-5 border border-white/80">
            <h3 className="text-sm font-bold text-[#16194F] mb-3 flex items-center gap-1.5">
              <Calendar className="w-4 h-4 text-[#00A3E0]" />
              <span>My Attendance History ({formatMonthLabel(selectedMonth)})</span>
            </h3>
            {data.attendance_history.length === 0 ? (
              <p className="text-xs text-slate-400 italic py-6 text-center">
                No attendance records found for {formatMonthLabel(selectedMonth)}.
              </p>
            ) : (
              <div className="overflow-x-auto max-h-72">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 text-slate-400 font-semibold">
                      <th className="pb-2">Date</th>
                      <th className="pb-2">Status</th>
                      <th className="pb-2">Check-In</th>
                      <th className="pb-2">Check-Out</th>
                      <th className="pb-2 text-right">Hours</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.attendance_history.map((r: any) => (
                      <tr key={r.id}>
                        <td className="py-2 font-mono text-slate-700">{r.date}</td>
                        <td className="py-2 font-bold text-[#16194F]">{r.status}</td>
                        <td className="py-2 font-mono text-slate-600">{formatIST(r.check_in)}</td>
                        <td className="py-2 font-mono text-slate-600">{formatIST(r.check_out)}</td>
                        <td className="py-2 text-right font-mono font-bold text-slate-800">
                          {r.duration ? `${r.duration}h` : '-'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {subTab === 'leave' && (
        <div className="space-y-6">
          {/* My Leave Balances */}
          {leaveBalances?.balances && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {leaveBalances.balances.map((b: any) => (
                <div key={b.leave_type} className="glass-card rounded-2xl p-4 border border-white/80 flex items-center justify-between">
                  <div>
                    <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                      {b.name} ({b.year})
                    </span>
                    <div className="text-2xl font-black font-mono text-[#16194F] mt-0.5">
                      {b.available_days} <span className="text-xs font-semibold text-slate-500">days left</span>
                    </div>
                  </div>
                  <div className="text-right text-[11px] text-slate-500 space-y-0.5 font-mono">
                    <div>Quota: <strong className="text-slate-700">{b.opening_balance}</strong></div>
                    <div>Used: <strong className="text-amber-600">{b.used_days}</strong></div>
                    {b.adjusted_days !== 0 && (
                      <div>Adj: <strong className="text-indigo-600">{b.adjusted_days > 0 ? `+${b.adjusted_days}` : b.adjusted_days}</strong></div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="glass-panel rounded-2xl p-5 border border-white/80">
              <h3 className="text-sm font-bold text-[#16194F] mb-3 flex items-center gap-2">
                <FileUp className="w-4 h-4 text-amber-500" />
                <span>Submit Leave Request</span>
              </h3>
              <form onSubmit={handleLeaveSubmit} className="space-y-3.5">
                <div className="grid grid-cols-2 gap-2">
                  {([
                    { id: 'CL', label: 'Casual Leave (CL)' },
                    { id: 'MEDICAL', label: 'Medical Leave' },
                  ] as const).map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => {
                        setLeaveType(t.id);
                        if (t.id !== 'MEDICAL') setLeaveFile(null);
                      }}
                      className={`cursor-pointer py-2 px-3 rounded-xl text-xs font-bold border ${
                        leaveType === t.id
                          ? 'bg-[#16194F] text-white border-[#16194F]'
                          : 'bg-white text-slate-700 border-slate-200'
                      }`}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <input
                    type="date"
                    required
                    value={leaveStart}
                    onChange={(e) => setLeaveStart(e.target.value)}
                    className="glass-input px-3 py-2 rounded-xl text-xs"
                  />
                  <input
                    type="date"
                    required
                    value={leaveEnd}
                    onChange={(e) => setLeaveEnd(e.target.value)}
                    className="glass-input px-3 py-2 rounded-xl text-xs"
                  />
                </div>
                <textarea
                  required
                  rows={3}
                  value={leaveReason}
                  onChange={(e) => setLeaveReason(e.target.value)}
                  placeholder="Reason for leave..."
                  className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                />
                {leaveType === 'MEDICAL' && (
                  <div>
                    <label className="text-xs font-semibold text-slate-700 block mb-1">
                      Supporting Document * (PDF, JPG, PNG &lt; 5MB)
                    </label>
                    <input
                      type="file"
                      required
                      accept=".pdf,.png,.jpg,.jpeg"
                      onChange={(e) => setLeaveFile(e.target.files?.[0] || null)}
                      className="text-xs"
                    />
                  </div>
                )}
                <button
                  type="submit"
                  disabled={actionBusy}
                  className="cursor-pointer px-4 py-2 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] text-white"
                >
                  {actionBusy ? 'Submitting...' : 'Submit Leave Request'}
                </button>
              </form>
            </div>

            {/* My Leave History with Cancel */}
            <div className="glass-panel rounded-2xl p-5 border border-white/80">
              <h3 className="text-sm font-bold text-[#16194F] mb-3">
                My Leave History ({formatMonthLabel(selectedMonth)})
              </h3>
              {!data?.leave_history || data.leave_history.length === 0 ? (
                <p className="text-xs text-slate-400 italic py-6 text-center">
                  No leave requests for this month.
                </p>
              ) : (
                <div className="space-y-2.5 max-h-80 overflow-y-auto">
                  {data.leave_history.map((l: any) => (
                    <div key={l.id} className="p-3 rounded-xl bg-white/70 border border-slate-200 flex items-center justify-between gap-2 text-xs">
                      <div>
                        <div className="font-bold text-[#16194F]">
                          {l.leave_type} · {l.start_date} to {l.end_date}
                        </div>
                        <div className="text-slate-500 text-[11px]">{l.reason}</div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          l.status === 'APPROVED' ? 'bg-emerald-100 text-emerald-700' :
                          l.status === 'PENDING' ? 'bg-amber-100 text-amber-700' :
                          l.status === 'CANCELLED' ? 'bg-slate-200 text-slate-600' :
                          'bg-red-100 text-red-700'
                        }`}>
                          {l.status}
                        </span>
                        {(l.status === 'PENDING' || l.status === 'APPROVED') && (
                          <button
                            type="button"
                            disabled={actionBusy}
                            onClick={() => handleCancelLeave(l.id)}
                            className="cursor-pointer px-2 py-1 rounded-lg text-[10px] font-bold bg-red-50 hover:bg-red-100 text-red-600 border border-red-200"
                          >
                            Cancel
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {subTab === 'documents' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="glass-panel rounded-2xl p-5 border border-white/80">
            <h3 className="text-sm font-bold text-[#16194F] mb-3 flex items-center gap-2">
              <FileUp className="w-4 h-4 text-[#00A3E0]" />
              <span>Upload Personal Document</span>
            </h3>
            <form onSubmit={handleUploadDocument} className="space-y-3">
              <select
                value={docCategory}
                onChange={(e) => setDocCategory(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs font-semibold text-[#16194F]"
              >
                <option value="ID_PROOF">ID Proof</option>
                <option value="EDUCATION">Education Certificate</option>
                <option value="EXPERIENCE">Experience / Relieving</option>
                <option value="MEDICAL">Medical Proof</option>
                <option value="OTHER">Other</option>
              </select>
              <input
                type="text"
                required
                value={docTitle}
                onChange={(e) => setDocTitle(e.target.value)}
                placeholder="Document title (e.g., Degree Certificate)"
                className="glass-input w-full px-3 py-2 rounded-xl text-xs"
              />
              <input
                type="file"
                required
                accept=".pdf,.png,.jpg,.jpeg"
                onChange={(e) => setDocFile(e.target.files?.[0] || null)}
                className="text-xs"
              />
              <button
                type="submit"
                disabled={actionBusy}
                className="cursor-pointer px-4 py-2 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] text-white"
              >
                {actionBusy ? 'Uploading...' : 'Upload Securely'}
              </button>
            </form>
          </div>

          <div className="glass-panel rounded-2xl p-5 border border-white/80">
            <h3 className="text-sm font-bold text-[#16194F] mb-3 flex items-center gap-2">
              <FolderOpen className="w-4 h-4 text-[#00A3E0]" />
              <span>My Documents ({documents.length})</span>
            </h3>
            {documents.length === 0 ? (
              <p className="text-xs text-slate-400 italic py-6 text-center">No documents uploaded yet.</p>
            ) : (
              <div className="space-y-2 max-h-72 overflow-y-auto">
                {documents.map((d) => (
                  <div key={d.id} className="p-2.5 rounded-xl bg-white/70 border border-slate-100 flex items-center justify-between text-xs">
                    <div>
                      <div className="font-bold text-[#16194F]">{d.title}</div>
                      <div className="text-[10px] text-slate-500">
                        {d.category} · {d.original_filename} ·{' '}
                        <span className="font-semibold text-indigo-700">{d.verification_status}</span>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => api.downloadMyDocument(d.id, d.original_filename)}
                      className="cursor-pointer inline-flex items-center gap-1 text-[11px] font-bold text-[#00A3E0] hover:underline"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>Download</span>
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="mt-5 pt-4 border-t border-slate-200/70">
              <h4 className="text-xs font-bold text-[#16194F] mb-2">My Issued Official Letters ({myLetters.length})</h4>
              {myLetters.length === 0 ? (
                <p className="text-xs text-slate-400 italic">No issued letters on file yet.</p>
              ) : (
                <div className="space-y-1.5">
                  {myLetters.map((l) => (
                    <div key={l.id} className="p-2 rounded-xl bg-white/70 border border-slate-100 flex items-center justify-between text-xs">
                      <div>
                        <span className="font-bold text-[#16194F]">{l.document_type}</span>{' '}
                        <span className="font-mono text-[10px] text-slate-500">({l.document_number})</span>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          api.downloadMyLetter(
                            l.id,
                            `${l.document_number}.${l.mime_type === 'application/pdf' ? 'pdf' : 'docx'}`
                          )
                        }
                        className="cursor-pointer inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 hover:underline"
                      >
                        <Download className="w-3.5 h-3.5" />
                        <span>Download</span>
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {subTab === 'profile' && profileData && (
        <div className="glass-panel rounded-2xl p-5 border border-white/80 max-w-2xl space-y-4">
          <h3 className="text-sm font-bold text-[#16194F] flex items-center gap-2">
            <UserIcon className="w-4 h-4 text-[#00A3E0]" />
            <span>My Profile &amp; Contact Information</span>
          </h3>
          <div className="grid grid-cols-2 gap-3 text-xs bg-white/60 p-3 rounded-xl border border-slate-100">
            <div><strong>Employee ID:</strong> {profileData.employee.employee_id}</div>
            <div><strong>Work Email:</strong> {profileData.employee.work_email}</div>
            <div><strong>Department:</strong> {profileData.employee.department}</div>
            <div><strong>Designation:</strong> {profileData.employee.designation}</div>
            <div><strong>Joined:</strong> {profileData.employee.date_of_joining}</div>
            <div><strong>Shift:</strong> {profileData.employee.schedule}</div>
          </div>
          <form onSubmit={handleSaveProfile} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-bold text-slate-700 block mb-1">Phone Number</label>
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                />
              </div>
              <div>
                <label className="text-xs font-bold text-slate-700 block mb-1">Personal Email</label>
                <input
                  type="email"
                  value={personalEmail}
                  onChange={(e) => setPersonalEmail(e.target.value)}
                  className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                />
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-bold text-slate-700 block mb-1">Blood Group</label>
                <input
                  type="text"
                  value={bloodGroup}
                  onChange={(e) => setBloodGroup(e.target.value)}
                  className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                />
              </div>
              <div>
                <label className="text-xs font-bold text-slate-700 block mb-1">Current Address</label>
                <input
                  type="text"
                  value={currentAddress}
                  onChange={(e) => setCurrentAddress(e.target.value)}
                  className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={actionBusy}
              className="cursor-pointer px-4 py-2 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] text-white flex items-center gap-1.5"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{actionBusy ? 'Saving...' : 'Save Contact Details'}</span>
            </button>
          </form>

          {/* Emergency Contacts */}
          <div className="pt-4 border-t border-slate-200/70 space-y-3">
            <h4 className="text-xs font-bold text-[#16194F]">Emergency Contacts</h4>
            {profileData.emergency_contacts?.length > 0 && (
              <div className="space-y-1.5">
                {profileData.emergency_contacts.map((c: any) => (
                  <div key={c.id} className="flex items-center justify-between p-2 rounded-xl bg-white/70 border border-slate-100 text-xs">
                    <span>
                      <strong>{c.contact_name}</strong> ({c.relationship_type}) — {c.phone_number}
                    </span>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.deleteMyEmergencyContact(c.id);
                        await loadDashboard();
                      }}
                      className="cursor-pointer text-rose-600 hover:text-rose-800 p-1"
                      title="Remove contact"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
            <form onSubmit={handleAddEmergencyContact} className="grid grid-cols-1 sm:grid-cols-4 gap-2">
              <input
                type="text"
                required
                value={ecName}
                onChange={(e) => setEcName(e.target.value)}
                placeholder="Contact Name"
                className="glass-input px-2.5 py-1.5 rounded-xl text-xs"
              />
              <input
                type="text"
                required
                value={ecRel}
                onChange={(e) => setEcRel(e.target.value)}
                placeholder="Relationship"
                className="glass-input px-2.5 py-1.5 rounded-xl text-xs"
              />
              <input
                type="text"
                required
                value={ecPhone}
                onChange={(e) => setEcPhone(e.target.value)}
                placeholder="Phone Number"
                className="glass-input px-2.5 py-1.5 rounded-xl text-xs"
              />
              <button
                type="submit"
                disabled={actionBusy}
                className="cursor-pointer px-3 py-1.5 rounded-xl text-xs font-bold bg-slate-800 hover:bg-slate-900 text-white"
              >
                Add Contact
              </button>
            </form>
          </div>

          <div className="pt-4 border-t border-slate-200/70 space-y-2.5">
            <h4 className="text-xs font-bold text-[#16194F]">
              My Issued Official Letters ({myLetters.length})
            </h4>
            {myLetters.length === 0 ? (
              <p className="text-xs text-slate-400 italic">No official letters issued to your profile yet.</p>
            ) : (
              <div className="space-y-1.5">
                {myLetters.map((l) => (
                  <div key={l.id} className="p-2.5 rounded-xl bg-white/75 border border-slate-200 flex items-center justify-between text-xs">
                    <div>
                      <span className="font-bold text-[#16194F]">{l.document_type.replace(/_/g, ' ')}</span>{' '}
                      <span className="font-mono text-[10px] text-slate-500">({l.document_number})</span>
                      {l.issued_at && (
                        <span className="text-[10px] text-slate-400 ml-2">
                          Issued {new Date(l.issued_at).toLocaleDateString()}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        api.downloadMyLetter(
                          l.id,
                          `${l.document_number}.${l.mime_type === 'application/pdf' ? 'pdf' : 'docx'}`
                        )
                      }
                      className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200 text-[11px] font-bold"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>Download</span>
                    </button>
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
