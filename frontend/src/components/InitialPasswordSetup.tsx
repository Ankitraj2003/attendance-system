import React, { useState } from 'react';
import { KeyRound, Eye, EyeOff, CheckCircle2, AlertCircle, LogOut } from 'lucide-react';
import { api } from '../api';
import { User } from '../types';

interface InitialPasswordSetupProps {
  user: User;
  onCompleted: (updatedUser: User) => void;
  onLogout: () => void;
}

export const InitialPasswordSetup: React.FC<InitialPasswordSetupProps> = ({
  user,
  onCompleted,
  onLogout,
}) => {
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hasMinLength = newPassword.length >= 15;
  const passwordsMatch = newPassword.length > 0 && newPassword === confirmPassword;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!hasMinLength) {
      setError('New password must be at least 15 characters long.');
      return;
    }
    if (!passwordsMatch) {
      setError('New password and confirm password do not match.');
      return;
    }

    try {
      setSubmitting(true);
      setError(null);
      await api.setInitialPassword(newPassword, confirmPassword);
      const refreshedUser = await api.getMe();
      onCompleted(refreshedUser);
    } catch (err: any) {
      setError(err.message || 'Failed to save new password.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 sm:p-8 relative overflow-y-auto">
      <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-amber-200/40 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-cyan-200/40 rounded-full blur-3xl pointer-events-none" />

      <div className="glass-panel w-full max-w-md rounded-[28px] p-6 sm:p-8 border border-white/90 shadow-2xl relative z-10">
        <div className="flex items-center justify-between mb-5">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-2xl bg-amber-100 text-amber-700">
              <KeyRound className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-black text-[#16194F]">Create Your New Password</h2>
              <p className="text-xs text-slate-500">First-time setup for {user.email}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onLogout}
            className="cursor-pointer p-2 rounded-xl text-slate-400 hover:text-red-600 hover:bg-red-50 transition-colors"
            title="Sign Out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>

        <p className="text-xs text-slate-600 mb-4 bg-sky-50/80 border border-sky-100 rounded-xl p-3">
          You signed in with a one-time token. Please create your permanent password (minimum 15 characters) to continue to your dashboard.
        </p>

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-red-50 text-red-700 text-xs border border-red-200 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="text-xs font-bold text-slate-700 block mb-1">Create New Password</label>
            <div className="relative">
              <input
                type={showNew ? 'text' : 'password'}
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Min 15 characters (passphrases allowed)"
                autoComplete="new-password"
                className="glass-input w-full px-3 pr-10 py-2.5 rounded-xl text-xs font-medium"
              />
              <button
                type="button"
                onClick={() => setShowNew(!showNew)}
                className="cursor-pointer absolute right-3 top-2.5 text-slate-400 hover:text-slate-600"
              >
                {showNew ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="text-xs font-bold text-slate-700 block mb-1">Confirm Password</label>
            <div className="relative">
              <input
                type={showConfirm ? 'text' : 'password'}
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter your new password"
                autoComplete="new-password"
                className="glass-input w-full px-3 pr-10 py-2.5 rounded-xl text-xs font-medium"
              />
              <button
                type="button"
                onClick={() => setShowConfirm(!showConfirm)}
                className="cursor-pointer absolute right-3 top-2.5 text-slate-400 hover:text-slate-600"
              >
                {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 text-[11px] font-semibold">
            <span className={`flex items-center gap-1.5 ${hasMinLength ? 'text-emerald-700' : 'text-slate-400'}`}>
              <CheckCircle2 className="w-3.5 h-3.5" />
              Min 15 characters
            </span>
            <span className={`flex items-center gap-1.5 ${passwordsMatch ? 'text-emerald-700' : 'text-slate-400'}`}>
              <CheckCircle2 className="w-3.5 h-3.5" />
              Passwords match
            </span>
          </div>

          <button
            type="submit"
            disabled={submitting || !hasMinLength || !passwordsMatch}
            className="cursor-pointer w-full py-2.5 rounded-xl text-xs font-bold bg-[#16194F] hover:bg-[#1E2568] disabled:opacity-50 text-white shadow-sm transition-colors"
          >
            {submitting ? 'Saving Password...' : 'Save Password & Continue'}
          </button>
        </form>
      </div>
    </div>
  );
};
