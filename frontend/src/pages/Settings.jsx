import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  User,
  Mail,
  Lock,
  Save,
  Server,
  CheckCircle2,
  AlertCircle,
  Key,
  Shield,
  Brain,
  ShieldCheck,
  Zap,
  Sparkles
} from 'lucide-react';
import Button from '../components/ui/Button';
import Input from '../components/ui/Input';
import PasswordInput from '../components/ui/PasswordInput';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import api from '../api';
import BusinessProfileForm from '../components/BusinessProfileForm';

const Settings = () => {
  const toast = useToast();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [activeTab, setActiveTab] = useState('profile');

  // Profile State
  const [profile, setProfile] = useState({ email: '', full_name: '', role: '' });
  const [originalEmail, setOriginalEmail] = useState('');
  const [profilePassword, setProfilePassword] = useState('');

  // Password State
  const [passwords, setPasswords] = useState({
    current_password: '',
    new_password: '',
    confirm_password: '',
  });

  // AI Configuration State
  const [aiConfig, setAiConfig] = useState({ provider: 'Google Gemini', model: '', is_configured: false });

  /* ─── Data fetching ─────────────────────────────────────────── */
  const fetchProfile = useCallback(async () => {
    try {
      const res = await api.get('/auth/me');
      setProfile({
        email: res.data.email,
        full_name: res.data.full_name || '',
        role: res.data.role || 'user',
      });
      setOriginalEmail(res.data.email || '');
    } catch {
      // Silently handled — user session is validated by ProtectedRoute
    }
  }, []);

  const fetchAiConfig = useCallback(async () => {
    try {
      const res = await api.get('/api/ai-config/me');
      if (res.data) {
        setAiConfig({
          provider: res.data.provider || 'Google Gemini',
          model: res.data.model || '',
          is_configured: Boolean(res.data.is_configured),
        });
      }
    } catch {
      // No AI config available
    }
  }, []);

  useEffect(() => {
    fetchProfile();
    fetchAiConfig();
  }, [fetchProfile, fetchAiConfig]);

  /* ─── Handlers ──────────────────────────────────────────────── */
  const normalizedProfileEmail = profile.email.trim().toLowerCase();
  const emailChanged = Boolean(originalEmail) && normalizedProfileEmail !== originalEmail.trim().toLowerCase();

  const handleProfileUpdate = async (e) => {
    e.preventDefault();
    if (emailChanged && !profilePassword) {
      toast.error('Current password is required to change your email address');
      return;
    }
    setLoading(true);
    try {
      const res = await api.put('/auth/profile', {
        full_name: profile.full_name,
        ...(emailChanged
          ? { email: normalizedProfileEmail, current_password: profilePassword }
          : {}),
      });
      setProfilePassword('');
      if (res.data?.reauthentication_required) {
        toast.success(res.data?.message || 'Email updated. Please log in again with your new email address.');
        logout();
        navigate('/login', { replace: true });
        return;
      }
      setOriginalEmail(res.data?.email || normalizedProfileEmail);
      toast.success('Profile updated successfully');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Failed to update profile');
    } finally {
      setLoading(false);
    }
  };

  const handlePasswordChange = async (e) => {
    e.preventDefault();
    if (passwords.new_password.length < 8) {
      toast.error('New password must be at least 8 characters');
      return;
    }
    if (passwords.new_password !== passwords.confirm_password) {
      toast.error('New passwords do not match');
      return;
    }
    setLoading(true);
    try {
      await api.post('/auth/change-password', {
        old_password: passwords.current_password,
        new_password: passwords.new_password,
      });
      toast.success('Password changed successfully');
      setPasswords({ current_password: '', new_password: '', confirm_password: '' });
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Failed to change password');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8">

      {/* ── Page Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
              System Configuration
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            <span className="text-xs text-ink-400 font-medium">Encrypted Vault</span>
          </div>
          <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            Account & Security Settings
          </h1>
          <p className="text-sm text-ink-500 mt-1">
            Manage your workspace credentials, password encryption, and generative AI API keys.
          </p>
        </div>
      </div>

      {/* ── Tab Bar Navigation ── */}
      <div className="flex items-center gap-2 p-1.5 rounded-2xl bg-surface-1 border border-border-subtle w-fit">
        {[
          { id: 'profile', label: 'User Profile', icon: User },
          { id: 'business', label: 'Business Profile', icon: Sparkles },
          { id: 'security', label: 'Security & Auth', icon: ShieldCheck },
          { id: 'ai', label: 'AI Intelligence LLM', icon: Brain },
        ].map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setActiveTab(id)}
            className={`px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition-all ${activeTab === id
                ? 'bg-surface-0 text-brand-600 shadow-sm border border-border-subtle'
                : 'text-ink-500 hover:text-ink-900'
              }`}
          >
            <Icon className="w-4 h-4" />
            <span>{label}</span>
          </button>
        ))}
      </div>

      {/* ── Tab 1: Profile ── */}
      {activeTab === 'profile' && (
        <div className="glass-card rounded-3xl p-6 md:p-8 space-y-6 max-w-2xl">
          <div className="flex items-center gap-3 pb-4 border-b border-border-subtle">
            <div className="w-10 h-10 rounded-2xl bg-brand-500/10 text-brand-600 flex items-center justify-center font-bold">
              <User className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-display font-bold text-ink-900 text-base">
                Personal Information
              </h3>
              <p className="text-xs text-ink-400">Update your name and primary workspace identity</p>
            </div>
          </div>

          <form onSubmit={handleProfileUpdate} className="space-y-4">
            <Input
              label="Full Name"
              value={profile.full_name}
              onChange={(e) => setProfile({ ...profile, full_name: e.target.value })}
              placeholder="Alex Morgan"
            />
            <Input
              label="Email Address"
              type="email"
              value={profile.email}
              onChange={(e) => setProfile({ ...profile, email: e.target.value })}
              required
              helperText="Changing your email requires your current password and will require signing in again."
            />
            {emailChanged && (
              <PasswordInput
                label="Current Password (required to change email)"
                value={profilePassword}
                onChange={(e) => setProfilePassword(e.target.value)}
                required
              />
            )}
            <Input
              label="Access Role"
              value={profile.role?.toUpperCase()}
              disabled
            />

            <div className="pt-4 flex justify-end">
              <button
                type="submit"
                disabled={loading}
                className="btn-primary-glow px-6 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white text-xs font-bold flex items-center gap-2 transition-all shadow-md disabled:opacity-50"
              >
                <Save className="w-4 h-4" />
                <span>{loading ? 'Saving...' : 'Save Profile'}</span>
              </button>
            </div>
          </form>
        </div>
      )}

      {activeTab === 'business' && <BusinessProfileForm />}

      {/* ── Tab 2: Security ── */}
      {activeTab === 'security' && (
        <div className="glass-card rounded-3xl p-6 md:p-8 space-y-6 max-w-2xl">
          <div className="flex items-center gap-3 pb-4 border-b border-border-subtle">
            <div className="w-10 h-10 rounded-2xl bg-brand-500/10 text-brand-600 flex items-center justify-center font-bold">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-display font-bold text-ink-900 text-base">
                Password & Session Security
              </h3>
              <p className="text-xs text-ink-400">Ensure your account uses a strong, unique authentication token</p>
            </div>
          </div>

          <form onSubmit={handlePasswordChange} className="space-y-4">
            <PasswordInput
              label="Current Password"
              value={passwords.current_password}
              onChange={(e) => setPasswords({ ...passwords, current_password: e.target.value })}
              required
            />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <PasswordInput
                label="New Password"
                value={passwords.new_password}
                onChange={(e) => setPasswords({ ...passwords, new_password: e.target.value })}
                minLength={8}
                required
              />
              <PasswordInput
                label="Confirm New Password"
                value={passwords.confirm_password}
                onChange={(e) => setPasswords({ ...passwords, confirm_password: e.target.value })}
                minLength={8}
                required
              />
            </div>

            <div className="pt-4 flex justify-end">
              <button
                type="submit"
                disabled={loading}
                className="btn-primary-glow px-6 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white text-xs font-bold flex items-center gap-2 transition-all shadow-md disabled:opacity-50"
              >
                <Lock className="w-4 h-4" />
                <span>{loading ? 'Updating...' : 'Update Password'}</span>
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ── Tab 3: AI Config ── */}
      {activeTab === 'ai' && (
        <div className="glass-card rounded-3xl p-6 md:p-8 space-y-6 max-w-2xl">
          <div className="flex items-center gap-3 pb-4 border-b border-border-subtle">
            <div className="w-10 h-10 rounded-2xl bg-purple-500/10 text-purple-600 flex items-center justify-center font-bold">
              <Brain className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-display font-bold text-ink-900 text-base">
                Generative AI Integration
              </h3>
              <p className="text-xs text-ink-400">Server-managed AI provider status for sequence drafting and lead research</p>
            </div>
          </div>

          <div className="p-4 rounded-2xl bg-brand-500/10 border border-brand-500/20 flex items-start gap-3">
            <Sparkles className="w-4 h-4 text-brand-600 mt-0.5 shrink-0" />
            <p className="text-xs text-ink-700 leading-relaxed font-medium">
              AI credentials are managed by the server environment. Per-user custom API keys are not stored by this workspace.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="p-4 rounded-2xl bg-surface-1 border border-border-subtle">
              <div className="text-[11px] font-bold uppercase tracking-wider text-ink-400">Provider</div>
              <div className="mt-1 text-sm font-bold text-ink-900">{aiConfig.provider}</div>
            </div>
            <div className="p-4 rounded-2xl bg-surface-1 border border-border-subtle">
              <div className="text-[11px] font-bold uppercase tracking-wider text-ink-400">Model</div>
              <div className="mt-1 text-sm font-bold text-ink-900 font-mono">{aiConfig.model || 'Default'}</div>
            </div>
            <div className="p-4 rounded-2xl bg-surface-1 border border-border-subtle">
              <div className="text-[11px] font-bold uppercase tracking-wider text-ink-400">Status</div>
              <div className={`mt-1 text-sm font-bold ${aiConfig.is_configured ? 'text-emerald-600' : 'text-amber-600'}`}>
                {aiConfig.is_configured ? 'Configured' : 'Not configured'}
              </div>
            </div>
          </div>
        </div>
      )}

    </div>
  );
};

export default Settings;
