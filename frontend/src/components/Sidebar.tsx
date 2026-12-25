import React from 'react';
import {
  X,
  LayoutDashboard,
  CalendarCheck,
  Users,
  UserCheck,
  FileText,
  Calendar,
  BarChart3,
  FileSpreadsheet,
  Clock,
  ShieldCheck,
  UserCog,
  Briefcase,
  FileCheck,
  Laptop,
  ClipboardCheck,
  Files,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';

interface SidebarProps {
  activeTab: string;
  setActiveTab: (tab: string) => void;
  collapsed: boolean;
  setCollapsed: (collapsed: boolean) => void;
  pendingLeavesCount?: number;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
  userRole?: string;
  permissions?: string[];
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  setActiveTab,
  collapsed,
  setCollapsed,
  pendingLeavesCount = 0,
  mobileOpen = false,
  onCloseMobile,
  userRole = 'ADMIN',
  permissions = [],
}) => {
  const normRole = (userRole || '').toUpperCase() === 'ADMIN' ? 'SUPER_ADMIN' : (userRole || '').toUpperCase();
  const hasPerm = (code: string) => permissions.length === 0 || permissions.includes(code);

  const allMenuItems = [
    { id: 'my-dashboard', label: 'My Dashboard', icon: UserCheck, show: normRole === 'EMPLOYEE' || hasPerm('employee.read.self') },
    { id: 'overview', label: 'Overview', icon: LayoutDashboard, show: normRole !== 'EMPLOYEE' },
    { id: 'attendance', label: 'Attendance Management', icon: CalendarCheck, show: hasPerm('attendance.read.all') || hasPerm('attendance.read.team') },
    { id: 'employees', label: 'Employee Management', icon: Users, show: hasPerm('employee.read.all') || hasPerm('employee.read.team') },
    { id: 'compliance-tracker', label: 'Profile & Docs Tracker', icon: ClipboardCheck, show: hasPerm('employee.read.all') },
    { id: 'recruitment', label: 'Recruitment & Onboarding', icon: Briefcase, show: hasPerm('employee.read.all') },
    { id: 'letters', label: 'Letters & Templates', icon: FileCheck, show: hasPerm('document.issue') || hasPerm('document.template.manage') || normRole === 'AUDITOR' },
    { id: 'document-management', label: 'Document Management', icon: Files, show: hasPerm('document.issue') || hasPerm('document.template.manage') || normRole === 'AUDITOR' },
    { id: 'assets-exit', label: 'Assets & Exit', icon: Laptop, show: hasPerm('employee.read.all') },
    { id: 'users', label: 'Users & Roles', icon: UserCog, show: hasPerm('user.read') },
    { id: 'individual-dashboards', label: 'Individual Dashboards', icon: UserCheck, show: hasPerm('employee.read.all') || hasPerm('employee.read.team') },
    {
      id: 'leaves',
      label: 'Leave Management',
      icon: FileText,
      badge: pendingLeavesCount > 0 ? pendingLeavesCount : undefined,
      show: hasPerm('leave.approve') || normRole === 'AUDITOR',
    },
    { id: 'calendar', label: 'Attendance Calendar', icon: Calendar, show: hasPerm('attendance.read.all') || hasPerm('attendance.read.team') },
    { id: 'analytics', label: 'Analytics & Insights', icon: BarChart3, show: hasPerm('attendance.read.all') || normRole === 'AUDITOR' },
    { id: 'reports', label: 'Reports & Downloads', icon: FileSpreadsheet, show: hasPerm('export.create') },
    { id: 'schedules', label: 'Work Schedules', icon: Clock, show: normRole === 'SUPER_ADMIN' || normRole === 'HR_ADMIN' },
    { id: 'audit-logs', label: 'Audit Logs', icon: ShieldCheck, show: hasPerm('audit.read') },
  ];
  const menuItems = allMenuItems.filter((item) => item.show);

  return (
    <>
      {/* Mobile Drawer Backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/50 backdrop-blur-xs md:hidden animate-fade-in"
          onClick={onCloseMobile}
        />
      )}

      <aside
        className={`fixed md:relative inset-y-0 left-0 z-40 transition-all duration-300 ease-in-out glass-panel border-r border-white/60 flex flex-col justify-between shrink-0 ${
          mobileOpen ? 'translate-x-0 w-64 shadow-2xl' : '-translate-x-full md:translate-x-0'
        } ${collapsed ? 'md:w-20' : 'md:w-64'}`}
      >
        {/* Top nav items */}
        <div className="py-4 px-3 space-y-1.5 overflow-y-auto">
          {/* Mobile Header with Close button */}
          <div className="flex md:hidden items-center justify-between pb-3 mb-2 border-b border-slate-200/60 px-1">
            <div className="flex items-center space-x-2">
              <img src="/logo.png" alt="Logo" className="h-7 w-auto object-contain" />
              <span className="text-xs font-black text-[#16194F]">EXPANDIT</span>
            </div>
            <button
              onClick={onCloseMobile}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        {menuItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => { setActiveTab(item.id); if (onCloseMobile) onCloseMobile(); }}
              className={`cursor-pointer w-full flex items-center rounded-xl px-3 py-2.5 transition-all text-xs font-semibold group ${
                isActive
                  ? 'bg-gradient-to-r from-[#16194F] to-[#1E2568] text-white shadow-md shadow-indigo-950/10'
                  : 'text-slate-600 hover:text-[#16194F] hover:bg-white/80'
              }`}
              title={collapsed ? item.label : undefined}
            >
              <Icon
                className={`w-5 h-5 shrink-0 transition-transform ${
                  isActive ? 'text-[#F5BE2C]' : 'text-slate-400 group-hover:text-[#00A3E0]'
                }`}
              />

              {!collapsed && (
                <span className="ml-3 truncate tracking-tight">{item.label}</span>
              )}

              {item.badge !== undefined && (
                <span
                  className={`ml-auto text-[10px] font-bold px-2 py-0.5 rounded-full ${
                    isActive
                      ? 'bg-[#F5BE2C] text-[#16194F]'
                      : 'bg-amber-100 text-amber-800 border border-amber-300'
                  }`}
                >
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Collapse Toggle Footer */}
      <div className="p-3 border-t border-slate-200/50 flex items-center justify-between">
        {!collapsed && (
          <div className="px-2">
            <span className="text-[11px] font-semibold text-slate-400 block">Version 1.0</span>
            <span className="text-[10px] text-slate-400">Expandit Core</span>
          </div>
        )}
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="cursor-pointer p-2 rounded-lg bg-white/70 hover:bg-slate-100 text-slate-500 hover:text-slate-800 shadow-2xs border border-slate-200/60 transition-colors mx-auto"
          title={collapsed ? 'Expand Sidebar' : 'Collapse Sidebar'}
        >
          {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
        </button>
      </div>
    </aside>
    </>  );
};
