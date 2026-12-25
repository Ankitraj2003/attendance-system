import React, { useEffect, useState } from 'react';
import { Briefcase, UserPlus, CheckSquare, CheckCircle2, AlertCircle, RefreshCw } from 'lucide-react';
import { api } from '../api';

const STAGES = ['APPLIED', 'SCREENING', 'INTERVIEW', 'SELECTED', 'OFFERED', 'HIRED', 'REJECTED'];

export const RecruitmentSection: React.FC = () => {
  const [tab, setTab] = useState<'jobs' | 'pipeline' | 'onboarding'>('jobs');
  const [jobs, setJobs] = useState<any[]>([]);
  const [candidates, setCandidates] = useState<any[]>([]);
  const [applications, setApplications] = useState<any[]>([]);
  const [tasks, setTasks] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // New Job form
  const [jobTitle, setJobTitle] = useState('');
  const [jobDept, setJobDept] = useState('Engineering');
  const [jobType, setJobType] = useState('FULL_TIME');
  const [jobVacancies, setJobVacancies] = useState(1);

  // New Candidate + Application form
  const [candName, setCandName] = useState('');
  const [candEmail, setCandEmail] = useState('');
  const [candPhone, setCandPhone] = useState('');
  const [candType, setCandType] = useState('EMPLOYEE');
  const [selectedJobId, setSelectedJobId] = useState<string>('');

  const loadAll = async () => {
    try {
      setLoading(true);
      setError(null);
      const [j, c, a, t] = await Promise.all([
        api.getJobOpenings(),
        api.getCandidates(),
        api.getApplications(),
        api.getOnboardingTasks(),
      ]);
      setJobs(j);
      setCandidates(c);
      setApplications(a);
      setTasks(t);
      if (!selectedJobId && j.length > 0) setSelectedJobId(String(j[0].id));
    } catch (err: any) {
      setError(err.message || 'Failed to load recruitment data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleCreateJob = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setError(null);
      setNotice(null);
      await api.createJobOpening({
        title: jobTitle.trim(),
        department: jobDept.trim(),
        employment_type: jobType,
        vacancies: Number(jobVacancies) || 1,
      });
      setJobTitle('');
      setNotice('Job opening created.');
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Failed to create job opening');
    }
  };

  const handleAddCandidateAndApply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedJobId) {
      setError('Create or select a job opening first.');
      return;
    }
    try {
      setError(null);
      setNotice(null);
      const created = await api.createCandidate({
        full_name: candName.trim(),
        email: candEmail.trim(),
        phone: candPhone.trim() || undefined,
        candidate_type: candType,
      });
      await api.createApplication({
        candidate_id: created.id,
        job_opening_id: Number(selectedJobId),
      });
      setCandName('');
      setCandEmail('');
      setCandPhone('');
      setNotice('Candidate added to pipeline.');
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Failed to add candidate');
    }
  };

  const handleConvert = async (app: any) => {
    const empId = window.prompt(`Enter new Employee/Intern ID for ${app.candidate_name} (e.g., EXP-201 or INT-101):`);
    if (!empId) return;
    const workEmail = window.prompt('Enter verified company work email:', app.candidate_email || '');
    if (!workEmail) return;
    try {
      setError(null);
      setNotice(null);
      const res = await api.convertApplicationToEmployee(app.id, {
        employee_id: empId.trim(),
        employee_number: empId.trim().replace(/[^A-Za-z0-9]/g, ''),
        work_email: workEmail.trim(),
        designation: app.job_title || 'Associate',
        date_of_joining: new Date().toISOString().slice(0, 10),
        employment_status: app.employment_type,
      });
      setNotice(res.message);
      await loadAll();
    } catch (err: any) {
      setError(err.message || 'Conversion failed');
    }
  };

  return (
    <div className="space-y-6">
      <div className="glass-panel rounded-2xl p-5 border border-white/80 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-[#16194F] flex items-center gap-2">
            <Briefcase className="w-5 h-5 text-[#00A3E0]" />
            <span>Recruitment, Interns &amp; Onboarding</span>
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Manage employee &amp; intern openings, candidate pipeline, approved joining conversion, and onboarding checklists.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1 bg-white/70 p-1 rounded-xl border border-slate-200 text-xs font-bold">
            {([
              { id: 'jobs', label: `Openings (${jobs.length})` },
              { id: 'pipeline', label: `Pipeline (${applications.length})` },
              { id: 'onboarding', label: `Onboarding (${tasks.length})` },
            ] as const).map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`cursor-pointer px-3 py-1.5 rounded-lg transition-colors ${
                  tab === t.id ? 'bg-[#16194F] text-white' : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={loadAll}
            className="cursor-pointer p-2 rounded-xl bg-white/80 hover:bg-slate-50 text-slate-600 border border-slate-200"
            title="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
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
        <div className="py-12 text-center text-xs text-slate-400">Loading recruitment &amp; onboarding records...</div>
      ) : (
        <>
          {tab === 'jobs' && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="glass-panel rounded-2xl p-5 border border-white/80">
                <h3 className="text-sm font-bold text-[#16194F] mb-3">Create Job / Intern Opening</h3>
                <form onSubmit={handleCreateJob} className="space-y-3">
                  <input
                    type="text"
                    required
                    value={jobTitle}
                    onChange={(e) => setJobTitle(e.target.value)}
                    placeholder="Role title (e.g., Backend Intern)"
                    className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                  />
                  <input
                    type="text"
                    required
                    value={jobDept}
                    onChange={(e) => setJobDept(e.target.value)}
                    placeholder="Department"
                    className="glass-input w-full px-3 py-2 rounded-xl text-xs"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <select
                      value={jobType}
                      onChange={(e) => setJobType(e.target.value)}
                      className="glass-input px-3 py-2 rounded-xl text-xs font-semibold text-[#16194F]"
                    >
                      <option value="FULL_TIME">Full-Time</option>
                      <option value="INTERN">Intern</option>
                      <option value="CONTRACT">Contract</option>
                      <option value="PART_TIME">Part-Time</option>
                    </select>
                    <input
                      type="number"
                      min={1}
                      value={jobVacancies}
                      onChange={(e) => setJobVacancies(Number(e.target.value))}
                      className="glass-input px-3 py-2 rounded-xl text-xs"
                    />
                  </div>
                  <button type="submit" className="cursor-pointer w-full py-2 rounded-xl text-xs font-bold bg-[#16194F] text-white">
                    Create Opening
                  </button>
                </form>
              </div>

              <div className="lg:col-span-2 glass-panel rounded-2xl p-5 border border-white/80">
                <h3 className="text-sm font-bold text-[#16194F] mb-3">Active Openings</h3>
                {jobs.length === 0 ? (
                  <p className="text-xs text-slate-400 italic py-6 text-center">No openings created yet.</p>
                ) : (
                  <div className="space-y-2">
                    {jobs.map((j) => (
                      <div key={j.id} className="p-3 rounded-xl bg-white/70 border border-slate-100 flex items-center justify-between text-xs">
                        <div>
                          <div className="font-bold text-[#16194F]">{j.title}</div>
                          <div className="text-[11px] text-slate-500">
                            {j.department} · {j.employment_type} · {j.vacancies} vacancy(ies)
                          </div>
                        </div>
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold">
                          {j.status}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === 'pipeline' && (
            <div className="space-y-6">
              <div className="glass-panel rounded-2xl p-5 border border-white/80">
                <h3 className="text-sm font-bold text-[#16194F] mb-3 flex items-center gap-1.5">
                  <UserPlus className="w-4 h-4 text-[#00A3E0]" />
                  <span>Add Candidate to Pipeline ({candidates.length} total)</span>
                </h3>
                <form onSubmit={handleAddCandidateAndApply} className="grid grid-cols-1 sm:grid-cols-6 gap-2.5">
                  <input
                    type="text"
                    required
                    value={candName}
                    onChange={(e) => setCandName(e.target.value)}
                    placeholder="Full Name"
                    className="glass-input px-3 py-2 rounded-xl text-xs"
                  />
                  <input
                    type="email"
                    required
                    value={candEmail}
                    onChange={(e) => setCandEmail(e.target.value)}
                    placeholder="Email"
                    className="glass-input px-3 py-2 rounded-xl text-xs"
                  />
                  <input
                    type="text"
                    value={candPhone}
                    onChange={(e) => setCandPhone(e.target.value)}
                    placeholder="Phone (optional)"
                    className="glass-input px-3 py-2 rounded-xl text-xs"
                  />
                  <select
                    value={candType}
                    onChange={(e) => setCandType(e.target.value)}
                    className="glass-input px-3 py-2 rounded-xl text-xs font-semibold"
                  >
                    <option value="EMPLOYEE">Employee</option>
                    <option value="INTERN">Intern</option>
                  </select>
                  <select
                    value={selectedJobId}
                    onChange={(e) => setSelectedJobId(e.target.value)}
                    className="glass-input px-3 py-2 rounded-xl text-xs font-semibold"
                  >
                    {jobs.map((j) => (
                      <option key={j.id} value={j.id}>{j.title}</option>
                    ))}
                  </select>
                  <button type="submit" className="cursor-pointer py-2 px-3 rounded-xl text-xs font-bold bg-[#16194F] text-white">
                    Add Candidate
                  </button>
                </form>
              </div>

              <div className="glass-panel rounded-2xl p-5 border border-white/80 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 text-slate-400 font-semibold">
                      <th className="pb-2">Candidate</th>
                      <th className="pb-2">Opening</th>
                      <th className="pb-2">Type</th>
                      <th className="pb-2">Stage</th>
                      <th className="pb-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {applications.map((a) => (
                      <tr key={a.id} className="hover:bg-white/60">
                        <td className="py-2.5">
                          <div className="font-bold text-[#16194F]">{a.candidate_name}</div>
                          <div className="text-[10px] text-slate-500">{a.candidate_email}</div>
                        </td>
                        <td className="py-2.5 text-slate-700">{a.job_title} ({a.department})</td>
                        <td className="py-2.5 font-mono text-[11px]">{a.employment_type}</td>
                        <td className="py-2.5">
                          <select
                            value={a.stage}
                            disabled={Boolean(a.converted_employee_id)}
                            onChange={async (e) => {
                              await api.updateApplicationStage(a.id, e.target.value);
                              await loadAll();
                            }}
                            className="glass-input px-2 py-1 rounded-lg text-[11px] font-bold text-[#16194F]"
                          >
                            {STAGES.map((s) => (
                              <option key={s} value={s}>{s}</option>
                            ))}
                          </select>
                        </td>
                        <td className="py-2.5 text-right">
                          {a.converted_employee_id ? (
                            <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">
                              Hired ({a.converted_employee_id})
                            </span>
                          ) : (a.stage === 'SELECTED' || a.stage === 'OFFERED') ? (
                            <button
                              type="button"
                              onClick={() => handleConvert(a)}
                              className="cursor-pointer px-3 py-1 rounded-lg text-[11px] font-bold bg-emerald-600 hover:bg-emerald-700 text-white"
                            >
                              Convert to Employee
                            </button>
                          ) : (
                            <span className="text-[10px] text-slate-400">Advance to SELECTED/OFFERED</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {tab === 'onboarding' && (
            <div className="glass-panel rounded-2xl p-5 border border-white/80">
              <h3 className="text-sm font-bold text-[#16194F] mb-3 flex items-center gap-1.5">
                <CheckSquare className="w-4 h-4 text-[#00A3E0]" />
                <span>Onboarding Checklists</span>
              </h3>
              {tasks.length === 0 ? (
                <p className="text-xs text-slate-400 italic py-6 text-center">No onboarding tasks yet.</p>
              ) : (
                <div className="space-y-2">
                  {tasks.map((t) => (
                    <div key={t.id} className="p-3 rounded-xl bg-white/70 border border-slate-100 flex items-center justify-between text-xs">
                      <div>
                        <div className={`font-bold ${t.status === 'COMPLETED' ? 'line-through text-slate-400' : 'text-[#16194F]'}`}>
                          {t.task_title}
                        </div>
                        <div className="text-[10px] text-slate-500">
                          {t.employee_id || 'Candidate'} · {t.category} {t.due_date ? `· Due ${t.due_date}` : ''}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.updateOnboardingTask(t.id, t.status === 'COMPLETED' ? 'PENDING' : 'COMPLETED');
                          await loadAll();
                        }}
                        className={`cursor-pointer px-3 py-1 rounded-lg text-[11px] font-bold ${
                          t.status === 'COMPLETED'
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-slate-100 hover:bg-slate-200 text-slate-700'
                        }`}
                      >
                        {t.status === 'COMPLETED' ? 'Completed' : 'Mark Done'}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};
