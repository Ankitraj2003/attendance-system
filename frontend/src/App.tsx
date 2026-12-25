import React, { useState, useEffect } from 'react';
import { Navbar } from './components/Navbar';
import { Sidebar } from './components/Sidebar';
import { LoginModal } from './components/LoginModal';
import { OverviewSection } from './components/OverviewSection';
import { AttendanceTableSection } from './components/AttendanceTableSection';
import { EmployeeManagementSection } from './components/EmployeeManagementSection';
import { IndividualEmployeeDashboard } from './components/IndividualEmployeeDashboard';
import { LeaveManagementSection } from './components/LeaveManagementSection';
import { AnalyticsSection } from './components/AnalyticsSection';
import { ReportsSection } from './components/ReportsSection';
import { WorkSchedulesSection } from './components/WorkSchedulesSection';
import { AuditLogsSection } from './components/AuditLogsSection';
import { UserManagementSection } from './components/UserManagementSection';
import { EmployeeSelfDashboard } from './components/EmployeeSelfDashboard';
import { InitialPasswordSetup } from './components/InitialPasswordSetup';
import { RecruitmentSection } from './components/RecruitmentSection';
import { LettersSection } from './components/LettersSection';
import { AssetsExitSection } from './components/AssetsExitSection';
import { ComplianceTrackerSection } from './components/ComplianceTrackerSection';
import { DocumentManagementSection } from './components/DocumentManagementSection';
import { AttendancePortal } from './components/AttendancePortal';
import { api, getAuthToken, removeAuthToken } from './api';
import { User } from './types';

export const App: React.FC = () => {
  const [user, setUser] = useState<User | null>(null);
  const [activeTab, setActiveTab] = useState<string>('overview');
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);
  const [loadingAuth, setLoadingAuth] = useState<boolean>(true);
  const [isRealtimeConnected, setIsRealtimeConnected] = useState<boolean>(false);

  // Portal view state
  const [showPortalModal, setShowPortalModal] = useState<boolean>(false);
  const [portalToken, setPortalToken] = useState<string>('');
  const [isDirectPortalLink, setIsDirectPortalLink] = useState<boolean>(false);

  // Selected employee for individual dashboard
  const [selectedEmployeeId, setSelectedEmployeeId] = useState<string>('EXP-101');

  // Real-time toast alert
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  // Check auth on load + handle ?token= deep-link for employees
  useEffect(() => {
    // Check for unique employee token in search (?token=...) or hash (#portal?token=...)
    let urlToken = new URLSearchParams(window.location.search).get('token');
    if (!urlToken && window.location.hash.includes('token=')) {
      const qIndex = window.location.hash.indexOf('?');
      if (qIndex !== -1) {
        urlToken = new URLSearchParams(window.location.hash.substring(qIndex)).get('token');
      } else {
        urlToken = new URLSearchParams(window.location.hash.substring(1)).get('token');
      }
    }

    if (urlToken) {
      setPortalToken(urlToken);
      setShowPortalModal(true);
      setIsDirectPortalLink(true);
      setLoadingAuth(false);
      return;
    }

    // Restore session via HttpOnly refresh cookie (no JWT stored in localStorage)
    api.refreshSession()
      .then((ok) => (ok || getAuthToken() ? api.getMe() : null))
      .then((userData) => {
        if (userData) {
          setUser(userData);
          if ((userData.role || '').toUpperCase() === 'EMPLOYEE') {
            setActiveTab('my-dashboard');
          }
        }
      })
      .catch(() => removeAuthToken())
      .finally(() => setLoadingAuth(false));
  }, []);

  // Connect to authenticated SSE stream only while logged in
  useEffect(() => {
    if (!user) {
      setIsRealtimeConnected(false);
      return;
    }
    let eventSource: EventSource | null = null;
    try {
      const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');
      eventSource = new EventSource(`${apiBaseUrl}/events/stream`, { withCredentials: true });
      eventSource.onopen = () => {
        setIsRealtimeConnected(true);
      };
      eventSource.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (payload.event === 'CHECK_IN') {
            setToastMessage(`🟢 Check-In: ${payload.data.name} (${payload.data.department})`);
            setTimeout(() => setToastMessage(null), 4000);
          } else if (payload.event === 'CHECK_OUT') {
            setToastMessage(`🔵 Check-Out: ${payload.data.name} (${payload.data.duration || 0} hrs)`);
            setTimeout(() => setToastMessage(null), 4000);
          } else if (payload.event === 'LEAVE_REQUEST_SUBMITTED') {
            setToastMessage(`🟡 New Leave Request: ${payload.data.name} (${payload.data.leave_type})`);
            setTimeout(() => setToastMessage(null), 4000);
          }
        } catch {
          // ignore keepalives
        }
      };
      eventSource.onerror = () => {
        setIsRealtimeConnected(false);
      };
    } catch (e) {
      console.warn('SSE stream error', e);
    }

    return () => {
      if (eventSource) eventSource.close();
    };
  }, [user]);

  const handleLogout = async () => {
    await api.logout();
    setUser(null);
  };

  const handleOpenIndividualDashboard = (empId: string) => {
    setSelectedEmployeeId(empId);
    setActiveTab('individual-dashboards');
  };

  const handleOpenPortalWithToken = (token: string) => {
    setPortalToken(token);
    setShowPortalModal(true);
  };

  if (loadingAuth) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="animate-spin w-8 h-8 border-3 border-[#00A3E0] border-t-transparent rounded-full"></div>
      </div>
    );
  }

  // If not logged in and not viewing portal, show Login
  if (!user && !showPortalModal) {
    return (
      <LoginModal
        onSuccess={(userData) => {
          setUser(userData);
          if ((userData?.role || '').toUpperCase() === 'EMPLOYEE') {
            setActiveTab('my-dashboard');
          } else {
            setActiveTab('overview');
          }
        }}
        onOpenPortal={() => setShowPortalModal(true)}
      />
    );
  }

  // Direct employee portal link (no admin UI needed)
  if (isDirectPortalLink && showPortalModal) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50/30 to-indigo-50/20 py-6">
        <AttendancePortal initialToken={portalToken} />
      </div>
    );
  }

  // Mandatory first-time password creation after one-time token login (not applicable to Super Admin)
  const isSuperAdminRole = ['SUPER_ADMIN', 'ADMIN'].includes((user?.role || '').toUpperCase());
  if (user && user.must_change_password && !isSuperAdminRole) {
    return (
      <InitialPasswordSetup
        user={user}
        onCompleted={(updatedUser) => {
          setUser(updatedUser);
          if ((updatedUser.role || '').toUpperCase() === 'EMPLOYEE') {
            setActiveTab('my-dashboard');
          } else {
            setActiveTab('overview');
          }
        }}
        onLogout={handleLogout}
      />
    );
  }

  return (
    <div className="min-h-screen flex flex-col bg-[#F8FAFC]">
      {/* Toast Notification */}
      {toastMessage && (
        <div className="fixed bottom-5 right-5 z-50 p-3.5 rounded-2xl glass-dropdown border border-white text-xs font-bold text-[#16194F] shadow-xl animate-bounce">
          {toastMessage}
        </div>
      )}

      {/* Top Navbar */}
      <Navbar
        user={user}
        onLogout={handleLogout}
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        isRealtimeConnected={isRealtimeConnected}
        onOpenPortalModal={() => setShowPortalModal(true)}
        isMobileMenuOpen={mobileMenuOpen}
        onToggleMobileMenu={() => setMobileMenuOpen(!mobileMenuOpen)}
      />

      <div className="flex-1 flex overflow-hidden">
        {/* Sidebar */}
        <Sidebar
          activeTab={activeTab}
          setActiveTab={setActiveTab}
          collapsed={sidebarCollapsed}
          setCollapsed={setSidebarCollapsed}
          mobileOpen={mobileMenuOpen}
          onCloseMobile={() => setMobileMenuOpen(false)}
          userRole={user?.role}
          permissions={user?.permissions}
        />

        {/* Main Content Area */}
        <main className="flex-1 overflow-y-auto p-3 sm:p-6 lg:p-8">
          <div className="max-w-7xl mx-auto">
            {activeTab === 'my-dashboard' && <EmployeeSelfDashboard />}

            {activeTab === 'overview' && (
              <OverviewSection
                onNavigateToTab={setActiveTab}
                onSelectEmployeeForDashboard={handleOpenIndividualDashboard}
              />
            )}

            {activeTab === 'attendance' && (
              <AttendanceTableSection
                onSelectEmployeeForDashboard={handleOpenIndividualDashboard}
              />
            )}

            {activeTab === 'employees' && (
              <EmployeeManagementSection
                onSelectEmployeeForDashboard={handleOpenIndividualDashboard}
                onOpenPortalWithToken={handleOpenPortalWithToken}
              />
            )}

            {activeTab === 'compliance-tracker' && <ComplianceTrackerSection />}

            {activeTab === 'recruitment' && <RecruitmentSection />}

            {activeTab === 'letters' && <LettersSection />}

            {activeTab === 'document-management' && <DocumentManagementSection />}

            {activeTab === 'assets-exit' && <AssetsExitSection />}

            {activeTab === 'users' && user && <UserManagementSection currentUser={user} />}

            {(activeTab === 'individual-dashboards' || activeTab === 'calendar') && (
              <IndividualEmployeeDashboard
                selectedEmployeeId={selectedEmployeeId}
                onBackToDirectory={() => setActiveTab('employees')}
              />
            )}

            {activeTab === 'leaves' && <LeaveManagementSection />}

            {activeTab === 'analytics' && <AnalyticsSection />}

            {activeTab === 'reports' && <ReportsSection />}

            {activeTab === 'schedules' && <WorkSchedulesSection />}

            {activeTab === 'audit-logs' && <AuditLogsSection />}
          </div>
        </main>
      </div>

      {/* Employee Attendance Portal Modal */}
      {showPortalModal && (
        <div className="fixed inset-0 z-50 overflow-y-auto bg-slate-900/50 backdrop-blur-md p-4 sm:p-6 flex items-center justify-center">
          <div className="w-full max-w-3xl">
            <AttendancePortal
              initialToken={portalToken}
              onClose={() => setShowPortalModal(false)}
            />
          </div>
        </div>
      )}
    </div>
  );
};

export default App;
