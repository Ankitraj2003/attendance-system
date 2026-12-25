import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  AlertCircle,
  Clock,
  Download,
  FileCheck,
  Search,
  UserCheck,
  XCircle,
  ChevronDown,
  ChevronUp,
  Phone,
  Mail,
  MapPin,
  HeartPulse,
  ShieldAlert,
  BellRing,
  Send,
  Megaphone,
} from 'lucide-react';
import { api } from '../api';

export const ComplianceTrackerSection: React.FC = () => {
  const [summary, setSummary] = useState<any | null>(null);
  const [rows, setRows] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyDocId, setBusyDocId] = useState<number | null>(null);
  const [filterStatus, setFilterStatus] = useState<'ALL' | 'PENDING_REVIEW' | 'INCOMPLETE' | 'COMPLETE'>('ALL');
  const [search, setSearch] = useState('');
  const [expandedEmp, setExpandedEmp] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sendingNotif, setSendingNotif] = useState(false);
  const [showComposer, setShowComposer] = useState(false);
  const [notifMode, setNotifMode] = useState<'SINGLE' | 'ALL'>('SINGLE');
  const [notifEmpId, setNotifEmpId] = useState('');
  const [notifTitle, setNotifTitle] = useState('');
  const [notifMessage, setNotifMessage] = useState('');

  const loadTracker = async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await api.getHrComplianceTracker();
      setSummary(res.summary);
      setRows(res.employees || []);
      // Auto-expand the first employee with pending documents if none expanded yet
      if (!expandedEmp) {
        const firstPending = (res.employees || []).find((e: any) => e.docs_pending > 0);
        if (firstPending) setExpandedEmp(firstPending.employee_id);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load profile & document compliance tracker');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTracker();
  }, []);

  const handleRemindIncomplete = async () => {
    try {
      setSendingNotif(true);
      setError(null);
      setNotice(null);
      const res = await api.remindIncompleteProfiles();
      setNotice(res.message);
    } catch (err: any) {
      setError(err.message || 'Failed to send reminder notifications');
    } finally {
      setSendingNotif(false);
    }
  };

  const handleSendCustomNotif = async (e: React.FormEvent) => {
    e.preventDefault();
    if (notifMode === 'SINGLE' && !notifEmpId) {
      setError('Please select an employee.');
      return;
    }
    try {
      setSendingNotif(true);
      setError(null);
      setNotice(null);
      const res = await api.sendNotification({
        target_mode: notifMode,
        employee_id: notifMode === 'SINGLE' ? notifEmpId : undefined,
        title: notifTitle,
        message: notifMessage,
      });
      setNotice(res.message);
      setNotifTitle('');
      setNotifMessage('');
      setShowComposer(false);
    } catch (err: any) {
      setError(err.message || 'Failed to send notification');
    } finally {
      setSendingNotif(false);
    }
  };

  const handleVerify = async (docId: number, status: 'VERIFIED' | 'REJECTED') => {
    try {
      setBusyDocId(docId);
      setError(null);
      setNotice(null);
      await api.verifyHrDocument(docId, status);
      setNotice(`Document marked as ${status}. Employee has been notified.`);
      await loadTracker();
    } catch (err: any) {
      setError(err.message || 'Failed to update document status');
    } finally {
      setBusyDocId(null);
    }
  };

  const filtered = rows.filter((r) => {
    if (filterStatus !== 'ALL' && r.overall_status !== filterStatus) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      return (
        r.name.toLowerCase().includes(q) ||
        r.employee_id.toLowerCase().includes(q) ||
        (r.department || '').toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="space-y-6">
      <div className="glass-panel rounded-2xl p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 border border-white/80">
        <div>
          <h2 className="text-lg font-bold text-[#16194F]">Profile &amp; Document Compliance Tracker</h2>
          <p className="text-xs text-slate-500">
            Track which employees completed their personal profile, emergency contacts, and required documents (ID Proof &amp; Education), and verify or reject pending uploads.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={sendingNotif}
            onClick={handleRemindIncomplete}
            className="cursor-pointer px-3 py-1.5 rounded-xl text-xs font-bold bg-amber-500 hover:bg-amber-600 disabled:opacity-40 text-white flex items-center gap-1.5 shadow-xs"
          >
            <BellRing className="w-3.5 h-3.5" />
            <span>Remind All Incomplete</span>
          </button>
          <button
            type="button"
            onClick={() => setShowComposer((v) => !v)}
            className="cursor-pointer px-3 py-1.5 rounded-xl text-xs font-bold bg-[#00A3E0] hover:bg-[#0284C7] text-white flex items-center gap-1.5 shadow-xs"
          >
            <Send className="w-3.5 h-3.5" />
            <span>Send / Broadcast Notification</span>
          </button>
          <button
            type="button"
            onClick={loadTracker}
            className="cursor-pointer px-3 py-1.5 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] text-white"
          >
            Refresh
          </button>
        </div>
      </div>

      {/* Custom & Broadcast Notification Composer */}
      {showComposer && (
        <div className="glass-panel rounded-2xl p-5 border border-white/90 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-[#16194F] flex items-center gap-2">
              <Megaphone className="w-4 h-4 text-[#00A3E0]" />
              <span>Send Custom Notification or Broadcast to All Employees</span>
            </h3>
            <div className="flex items-center gap-1 bg-white/80 p-1 rounded-xl border border-slate-200 text-xs font-bold">
              <button
                type="button"
                onClick={() => setNotifMode('SINGLE')}
                className={`cursor-pointer px-3 py-1 rounded-lg ${notifMode === 'SINGLE' ? 'bg-[#16194F] text-white' : 'text-slate-600'}`}
              >
                Single Employee
              </button>
              <button
                type="button"
                onClick={() => setNotifMode('ALL')}
                className={`cursor-pointer px-3 py-1 rounded-lg ${notifMode === 'ALL' ? 'bg-[#16194F] text-white' : 'text-slate-600'}`}
              >
                All Active Employees
              </button>
            </div>
          </div>
          <form onSubmit={handleSendCustomNotif} className="space-y-3">
            {notifMode === 'SINGLE' && (
              <select
                required
                value={notifEmpId}
                onChange={(e) => setNotifEmpId(e.target.value)}
                className="glass-input w-full px-3 py-2 rounded-xl text-xs"
              >
                <option value="">Select Employee...</option>
                {rows.map((emp) => (
                  <option key={emp.employee_id} value={emp.employee_id}>
                    {emp.employee_id} — {emp.name} ({emp.department})
                  </option>
                ))}
              </select>
            )}
            <input
              type="text"
              required
              placeholder="Notification Title (e.g. Submit Pending ID Proof / Company Announcement)"
              value={notifTitle}
              onChange={(e) => setNotifTitle(e.target.value)}
              className="glass-input w-full px-3 py-2 rounded-xl text-xs"
            />
            <textarea
              required
              rows={3}
              placeholder="Write your notification message..."
              value={notifMessage}
              onChange={(e) => setNotifMessage(e.target.value)}
              className="glass-input w-full px-3 py-2 rounded-xl text-xs"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowComposer(false)}
                className="cursor-pointer px-3 py-1.5 rounded-xl text-xs font-bold text-slate-600 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={sendingNotif}
                className="cursor-pointer px-4 py-1.5 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] disabled:opacity-40 text-white flex items-center gap-1.5"
              >
                <Send className="w-3.5 h-3.5" />
                <span>{sendingNotif ? 'Sending...' : notifMode === 'ALL' ? 'Broadcast to All Employees' : 'Send to Employee'}</span>
              </button>
            </div>
          </form>
        </div>
      )}

      {/* KPI Summary Strip */}
      {summary && (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {[
            { label: 'Total Employees', val: summary.total_employees, color: 'text-[#16194F]' },
            { label: 'Fully Complete', val: summary.complete, color: 'text-emerald-600' },
            { label: 'Pending HR Review', val: summary.pending_review, color: 'text-amber-600' },
            { label: 'Incomplete Profile/Docs', val: summary.incomplete, color: 'text-red-600' },
            { label: 'Pending Documents', val: summary.total_pending_docs, color: 'text-indigo-600' },
          ].map((k) => (
            <div key={k.label} className="glass-card rounded-xl p-3 border border-white/80">
              <span className="text-[10px] font-bold uppercase text-slate-400 block">{k.label}</span>
              <span className={`text-xl font-black font-mono mt-0.5 block ${k.color}`}>{k.val}</span>
            </div>
          ))}
        </div>
      )}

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

      {/* Filters & Search */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 bg-white/75 p-1 rounded-xl border border-slate-200 text-xs font-bold">
          {([
            { id: 'ALL', label: 'All' },
            { id: 'PENDING_REVIEW', label: 'Pending Review' },
            { id: 'INCOMPLETE', label: 'Incomplete' },
            { id: 'COMPLETE', label: 'Complete' },
          ] as const).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setFilterStatus(tab.id)}
              className={`cursor-pointer px-3 py-1.5 rounded-lg transition-colors ${
                filterStatus === tab.id ? 'bg-[#16194F] text-white' : 'text-slate-600 hover:bg-slate-100'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search employee name, ID, dept..."
            className="glass-input pl-9 pr-3 py-2 rounded-xl text-xs w-full sm:w-64"
          />
        </div>
      </div>

      {/* Tracker List */}
      {loading ? (
        <div className="py-12 text-center text-xs text-slate-400">Loading compliance tracker...</div>
      ) : filtered.length === 0 ? (
        <div className="glass-panel rounded-2xl p-8 text-center text-xs text-slate-400 italic">
          No employees match this filter.
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((emp) => {
            const isOpen = expandedEmp === emp.employee_id;
            return (
              <div key={emp.employee_id} className="glass-panel rounded-2xl border border-white/80 overflow-hidden">
                <button
                  type="button"
                  onClick={() => setExpandedEmp(isOpen ? null : emp.employee_id)}
                  className="cursor-pointer w-full p-4 flex flex-col md:flex-row md:items-center justify-between gap-3 text-left hover:bg-white/40 transition-colors"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-xl bg-[#16194F] text-amber-300 font-bold text-xs flex items-center justify-center shrink-0">
                      {emp.name.slice(0, 2).toUpperCase()}
                    </div>
                    <div>
                      <div className="text-sm font-bold text-[#16194F]">
                        {emp.name} <span className="font-mono text-xs text-slate-400">({emp.employee_id})</span>
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {emp.department} · {emp.designation}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
                    <span className={`px-2.5 py-1 rounded-lg border ${
                      emp.profile_complete ? 'bg-emerald-50 border-emerald-200 text-emerald-700' : 'bg-amber-50 border-amber-200 text-amber-700'
                    }`}>
                      Profile: {emp.profile_filled_count}/{emp.profile_total_fields}
                    </span>
                    <span className={`px-2.5 py-1 rounded-lg border ${
                      emp.emergency_contacts.length > 0 ? 'bg-emerald-50 border-emerald-200 text-emerald-700' : 'bg-slate-100 border-slate-200 text-slate-600'
                    }`}>
                      Emergency: {emp.emergency_contacts.length}
                    </span>
                    <span className={`px-2.5 py-1 rounded-lg border ${
                      emp.docs_pending > 0
                        ? 'bg-indigo-50 border-indigo-200 text-indigo-700'
                        : emp.missing_required_categories.length === 0
                        ? 'bg-emerald-50 border-emerald-200 text-emerald-700'
                        : 'bg-red-50 border-red-200 text-red-700'
                    }`}>
                      Docs: {emp.docs_verified} Verified · {emp.docs_pending} Pending
                    </span>
                    <span className={`px-2.5 py-1 rounded-full text-[10px] ${
                      emp.overall_status === 'COMPLETE'
                        ? 'bg-emerald-100 text-emerald-800'
                        : emp.overall_status === 'PENDING_REVIEW'
                        ? 'bg-amber-100 text-amber-800'
                        : 'bg-red-100 text-red-700'
                    }`}>
                      {emp.overall_status === 'COMPLETE' ? 'COMPLETE' : emp.overall_status === 'PENDING_REVIEW' ? 'PENDING REVIEW' : 'INCOMPLETE'}
                    </span>
                    {isOpen ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />}
                  </div>
                </button>

                {isOpen && (
                  <div className="px-4 pb-4 pt-2 border-t border-slate-200/70 bg-white/50 grid grid-cols-1 lg:grid-cols-2 gap-4">
                    {/* Left: Submitted Profile & Emergency Contacts */}
                    <div className="space-y-3">
                      <h4 className="text-xs font-bold text-[#16194F] flex items-center gap-1.5">
                        <UserCheck className="w-3.5 h-3.5 text-[#00A3E0]" />
                        <span>Employee Profile Details</span>
                      </h4>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs bg-white p-3 rounded-xl border border-slate-200">
                        <div className="flex items-center gap-1.5 text-slate-700">
                          <Phone className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          <span>{emp.profile_details.phone_number || <em className="text-slate-400">Not filled</em>}</span>
                        </div>
                        <div className="flex items-center gap-1.5 text-slate-700">
                          <Mail className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          <span className="truncate">{emp.profile_details.personal_email || <em className="text-slate-400">Not filled</em>}</span>
                        </div>
                        <div className="flex items-center gap-1.5 text-slate-700 sm:col-span-2">
                          <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          <span>{emp.profile_details.current_address || <em className="text-slate-400">Address not filled</em>}</span>
                        </div>
                        <div className="flex items-center gap-1.5 text-slate-700">
                          <HeartPulse className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          <span>Blood Group: {emp.profile_details.blood_group || <em className="text-slate-400">Not set</em>}</span>
                        </div>
                      </div>

                      <div>
                        <div className="text-[11px] font-bold text-slate-600 mb-1">Emergency Contacts ({emp.emergency_contacts.length})</div>
                        {emp.emergency_contacts.length === 0 ? (
                          <p className="text-[11px] text-slate-400 italic">No emergency contacts submitted yet.</p>
                        ) : (
                          <div className="space-y-1">
                            {emp.emergency_contacts.map((c: any) => (
                              <div key={c.id} className="text-xs bg-white px-3 py-1.5 rounded-lg border border-slate-200 flex justify-between">
                                <span className="font-semibold text-[#16194F]">{c.contact_name} ({c.relationship_type})</span>
                                <span className="font-mono text-slate-600">{c.phone_number}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      {emp.missing_required_categories.length > 0 && (
                        <div className="p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-[11px] text-amber-800 flex items-center gap-1.5">
                          <ShieldAlert className="w-4 h-4 shrink-0 text-amber-600" />
                          <span>Missing required document(s): <strong>{emp.missing_required_categories.join(', ')}</strong></span>
                        </div>
                      )}
                    </div>

                    {/* Right: Uploaded Documents with Verify / Reject / Download */}
                    <div className="space-y-3">
                      <h4 className="text-xs font-bold text-[#16194F] flex items-center gap-1.5">
                        <FileCheck className="w-3.5 h-3.5 text-emerald-600" />
                        <span>Uploaded Documents ({emp.documents.length})</span>
                      </h4>
                      {emp.documents.length === 0 ? (
                        <p className="text-xs text-slate-400 italic bg-white p-4 rounded-xl border border-slate-200 text-center">
                          No documents uploaded by this employee yet.
                        </p>
                      ) : (
                        <div className="space-y-2 max-h-64 overflow-y-auto">
                          {emp.documents.map((doc: any) => (
                            <div key={doc.id} className="p-3 rounded-xl bg-white border border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                              <div className="min-w-0">
                                <div className="font-bold text-[#16194F] truncate">{doc.title}</div>
                                <div className="text-[11px] text-slate-500 truncate">
                                  {doc.category} · {doc.original_filename} ·{' '}
                                  <span className={`font-bold ${
                                    doc.verification_status === 'VERIFIED'
                                      ? 'text-emerald-600'
                                      : doc.verification_status === 'REJECTED'
                                      ? 'text-red-600'
                                      : 'text-indigo-600'
                                  }`}>
                                    {doc.verification_status}
                                  </span>
                                </div>
                              </div>
                              <div className="flex items-center gap-1.5 shrink-0">
                                <button
                                  type="button"
                                  onClick={() => api.downloadHrDocument(doc.id, doc.original_filename)}
                                  className="cursor-pointer px-2 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold flex items-center gap-1 text-[11px]"
                                  title="Download & inspect document"
                                >
                                  <Download className="w-3 h-3" /> View
                                </button>
                                {doc.verification_status !== 'VERIFIED' && (
                                  <button
                                    type="button"
                                    disabled={busyDocId === doc.id}
                                    onClick={() => handleVerify(doc.id, 'VERIFIED')}
                                    className="cursor-pointer px-2 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white font-bold flex items-center gap-1 text-[11px]"
                                  >
                                    <CheckCircle2 className="w-3 h-3" /> Verify
                                  </button>
                                )}
                                {doc.verification_status !== 'REJECTED' && (
                                  <button
                                    type="button"
                                    disabled={busyDocId === doc.id}
                                    onClick={() => handleVerify(doc.id, 'REJECTED')}
                                    className="cursor-pointer px-2 py-1 rounded-lg bg-red-50 hover:bg-red-100 disabled:opacity-40 text-red-600 border border-red-200 font-bold flex items-center gap-1 text-[11px]"
                                  >
                                    <XCircle className="w-3 h-3" /> Reject
                                  </button>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
