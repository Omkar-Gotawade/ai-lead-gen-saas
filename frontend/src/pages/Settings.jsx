import React, { useState, useEffect, useCallback } from 'react';
import {
  User,
  Mail,
  Lock,
  Save,
  Server,
  CheckCircle,
  AlertCircle,
  Key,
  Shield,
  Brain,
  Inbox
} from 'lucide-react';
import Mailboxes from './Mailboxes';
import {
  Card,
  CardHeader,
  CardTitle,
  CardContent,
  CardDescription,
  CardFooter,
} from '../components/ui/Card';
import Button from '../components/ui/Button';
import Input from '../components/ui/Input';
import PasswordInput from '../components/ui/PasswordInput';
import ConfirmDialog from '../components/ui/ConfirmDialog';
import { Tabs, TabList, Tab, TabPanel } from '../components/ui/Tabs';
import { useToast } from '../context/ToastContext';
import api from '../api';

const Settings = () => {
  const toast = useToast();
  const [loading, setLoading] = useState(false);

  // Profile State
  const [profile, setProfile] = useState({ email: '', full_name: '', role: '' });

  // Password State
  const [passwords, setPasswords] = useState({
    current_password: '',
    new_password: '',
    confirm_password: '',
  });

  // AI Configuration State
  const [aiConfig, setAiConfig] = useState({ api_key: '', has_key: false });

  /* ─── Data fetching ─────────────────────────────────────────── */
  const fetchProfile = useCallback(async () => {
    try {
      const res = await api.get('/auth/me');
      setProfile({
        email: res.data.email,
        full_name: res.data.full_name || '',
        role: res.data.role || 'user',
      });
    } catch {
      // Silently handled — user session is validated by ProtectedRoute
    }
  }, []);

  const fetchAiConfig = useCallback(async () => {
    try {
      const res = await api.get('/api/ai-config/me');
      if (res.data) {
        setAiConfig({ api_key: '', has_key: !!res.data.api_key });
      }
    } catch {
      // No AI config yet
    }
  }, []);

  useEffect(() => {
    fetchProfile();
    fetchAiConfig();
  }, [fetchProfile, fetchAiConfig]);

  /* ─── Handlers ──────────────────────────────────────────────── */
  const handleProfileUpdate = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      await api.put('/auth/profile', {
        full_name: profile.full_name,
        email: profile.email,
      });
      toast.success('Profile updated successfully');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Failed to update profile');
    } finally {
      setLoading(false);
    }
  };

  const handlePasswordChange = async (e) => {
    e.preventDefault();
    if (passwords.new_password !== passwords.confirm_password) {
      toast.error('New passwords do not match');
      return;
    }
    setLoading(true);
    try {
      await api.post('/auth/change-password', {
        current_password: passwords.current_password,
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

  const handleAiConfigSave = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const payload = {};
      if (aiConfig.api_key) {
        payload.api_key = aiConfig.api_key;
      } else if (!aiConfig.has_key) {
        toast.error('API key is required for AI configuration');
        setLoading(false);
        return;
      }
      await api.post('/api/ai-config/configure', payload);
      toast.success('AI configuration saved successfully');
      fetchAiConfig();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Failed to save AI configuration');
    } finally {
      setLoading(false);
    }
  };

  /* ─── Render ────────────────────────────────────────────────── */
  return (
    <div className="p-6 space-y-5 max-w-[1400px] mx-auto">
      <div>
        <h1 className="page-title">Settings</h1>
        <p className="page-subtitle mt-0.5">Manage your account and application preferences</p>
      </div>

      <Tabs defaultTab="profile">
        <TabList>
          <Tab id="profile" icon={User}>Profile</Tab>
          <Tab id="mailboxes" icon={Inbox}>Mailboxes</Tab>
          <Tab id="security" icon={Shield}>Security</Tab>
          <Tab id="ai" icon={Brain}>AI Configuration</Tab>
        </TabList>

        {/* ── Profile ── */}
        <TabPanel id="profile" className="pt-5">
          <Card>
            <CardHeader>
              <CardTitle>Profile Information</CardTitle>
              <CardDescription>Update your personal details.</CardDescription>
            </CardHeader>
            <form onSubmit={handleProfileUpdate}>
              <CardContent className="space-y-4">
                <Input
                  label="Full Name"
                  value={profile.full_name}
                  onChange={(e) => setProfile({ ...profile, full_name: e.target.value })}
                  placeholder="John Doe"
                />
                <Input
                  label="Email Address"
                  type="email"
                  value={profile.email}
                  onChange={(e) => setProfile({ ...profile, email: e.target.value })}
                  disabled
                  helperText="Email address cannot be changed directly."
                />
                <Input
                  label="Role"
                  value={profile.role}
                  disabled
                  className="bg-ink-50"
                />
              </CardContent>
              <CardFooter>
                <Button type="submit" isLoading={loading} icon={<Save className="w-4 h-4" />}>
                  Save Changes
                </Button>
              </CardFooter>
            </form>
          </Card>
        </TabPanel>

        {/* ── Mailboxes ── */}
        <TabPanel id="mailboxes" className="pt-5">
          <Mailboxes />
        </TabPanel>

        {/* ── Security ── */}
        <TabPanel id="security" className="pt-5">
          <Card>
            <CardHeader>
              <CardTitle>Password</CardTitle>
              <CardDescription>Change your account password.</CardDescription>
            </CardHeader>
            <form onSubmit={handlePasswordChange}>
              <CardContent className="space-y-4">
                <PasswordInput
                  label="Current Password"
                  value={passwords.current_password}
                  onChange={(e) => setPasswords({ ...passwords, current_password: e.target.value })}
                  required
                />
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <PasswordInput
                    label="New Password"
                    value={passwords.new_password}
                    onChange={(e) => setPasswords({ ...passwords, new_password: e.target.value })}
                    required
                  />
                  <PasswordInput
                    label="Confirm New Password"
                    value={passwords.confirm_password}
                    onChange={(e) =>
                      setPasswords({ ...passwords, confirm_password: e.target.value })
                    }
                    required
                  />
                </div>
              </CardContent>
              <CardFooter>
                <Button type="submit" isLoading={loading} icon={<Lock className="w-4 h-4" />}>
                  Update Password
                </Button>
              </CardFooter>
            </form>
          </Card>
        </TabPanel>

        {/* ── AI Configuration ── */}
        <TabPanel id="ai" className="pt-5">
          <div className="space-y-6">
            <div
                className="flex items-start gap-3 px-4 py-3 rounded-xl text-sm"
                style={{ background: 'rgba(245,158,11,0.07)', border: '1px solid rgba(245,158,11,0.18)' }}
              >
                <Brain className="h-4 w-4 mt-0.5 shrink-0" style={{ color: '#f59e0b' }} />
                <p style={{ color: '#6b7290' }}>
                  Configure AI providers for email personalization and content generation. API keys
                  are encrypted and stored securely.
                </p>
              </div>

            <Card>
              <CardHeader>
                <CardTitle>AI Provider Configuration</CardTitle>
                <CardDescription>Configure API keys for AI-powered email generation.</CardDescription>
              </CardHeader>
              <form onSubmit={handleAiConfigSave}>
                <CardContent className="space-y-4">
                  <PasswordInput
                    label="AI API Key"
                    value={aiConfig.api_key}
                    onChange={(e) => setAiConfig({ ...aiConfig, api_key: e.target.value })}
                    placeholder={aiConfig.has_key ? '••••••••' : 'Enter your API key'}
                    helperText={
                      aiConfig.has_key
                        ? '✓ Configured — Leave blank to keep current key'
                        : 'Enter your Gemini, OpenAI, or Anthropic API key'
                    }
                    required={!aiConfig.has_key}
                  />
                  <div
                    className="p-4 rounded-xl"
                    style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.06)' }}
                  >
                    <h4 className="text-sm font-semibold mb-2" style={{ color: '#e8eaf5' }}>
                      How API Keys Are Used
                    </h4>
                    <ul className="text-sm space-y-1 list-disc list-inside" style={{ color: '#4a5168' }}>
                      <li>Generate personalized email content based on lead information</li>
                      <li>Create follow-up sequences with AI assistance</li>
                      <li>Optimize subject lines and email bodies</li>
                      <li>All API keys are encrypted before storage</li>
                    </ul>
                  </div>
                </CardContent>
                <CardFooter>
                  <Button type="submit" isLoading={loading} icon={<Save className="w-4 h-4" />}>
                    Save AI Configuration
                  </Button>
                </CardFooter>
              </form>
            </Card>
          </div>
        </TabPanel>
      </Tabs>
    </div>
  );
};

export default Settings;
