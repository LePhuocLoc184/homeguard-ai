import React, { useState, useEffect } from 'react';
import { Shield, Lock, UserPlus, LogIn, KeyRound, Sun, Moon } from 'lucide-react';
import { api } from '../api/client';
import { applyThemePreference, getStoredThemePreference, resolveTheme } from '../utils/theme';
import Button from './ui/Button';
import Card from './ui/Card';
import { Input, FieldLabel } from './ui/Input';

export default function LoginScreen({ needsSetup, onSuccess }) {
  const [username, setUsername] = useState(needsSetup ? 'admin' : '');
  const [password, setPassword] = useState('');
  const [confirmPass, setConfirmPass] = useState('');
  const [step2fa, setStep2fa] = useState(false);
  const [otpCode, setOtpCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [isDark, setIsDark] = useState(() => resolveTheme(getStoredThemePreference()) === 'dark');

  useEffect(() => {
    setIsDark(resolveTheme(getStoredThemePreference()) === 'dark');
  }, []);

  const toggleTheme = () => {
    const next = isDark ? 'light' : 'dark';
    setIsDark(applyThemePreference(next) === 'dark');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (needsSetup && password !== confirmPass) {
      setError('Mật khẩu xác nhận không khớp.');
      return;
    }
    setLoading(true);
    try {
      if (needsSetup) {
        const user = await api.setupAdmin({ username, password });
        onSuccess(user);
      } else {
        const res = await api.login({
          username,
          password,
          otp_code: step2fa ? otpCode : undefined,
        });
        if (res.requires_2fa) {
          setStep2fa(true);
        } else if (res.user) {
          onSuccess(res.user);
        }
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="pt-safe pb-safe relative flex min-h-dvh items-center justify-center overflow-hidden bg-canvas px-4 py-8">
      {/* Subtle minimalist grid + soft top Electric Indigo ambient glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 opacity-[0.4] dark:opacity-[0.18]"
        style={{
          backgroundImage:
            'radial-gradient(var(--border-strong) 1px, transparent 1px)',
          backgroundSize: '24px 24px',
        }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-36 left-1/2 h-80 w-[34rem] -translate-x-1/2 rounded-full blur-3xl opacity-20 dark:opacity-15"
        style={{ backgroundColor: 'var(--accent)' }}
      />

      {/* Corner Light/Dark toggle */}
      <button
        type="button"
        onClick={toggleTheme}
        aria-label="Đổi giao diện Sáng / Tối"
        className="pressable fixed right-4 top-[max(1rem,env(safe-area-inset-top))] z-10 flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-surface text-muted shadow-[var(--shadow-sm)] hover:border-accent-border hover:text-ink"
      >
        {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </button>

      <Card elevated padding="p-6 sm:p-7" className="anim-scale-in relative z-10 w-full max-w-md space-y-5">
        <div className="flex items-center gap-3.5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-fg shadow-[var(--shadow-sm)]">
            <Shield className="h-5 w-5" strokeWidth={1.9} />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-ink">HomeGuard AI</h1>
            <p className="text-xs text-muted">
              {needsSetup
                ? 'Khởi tạo tài khoản Quản trị (Admin) đầu tiên'
                : step2fa
                  ? 'Xác thực 2 lớp (TOTP 6 số hoặc Mã khôi phục)'
                  : 'Đăng nhập Trung tâm giám sát an ninh'}
            </p>
          </div>
        </div>

        {needsSetup && (
          <div className="rounded-xl border border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] px-3.5 py-2.5 text-xs text-[var(--status-warn)] leading-relaxed">
            Lần chạy đầu tiên: Hãy tạo tài khoản Admin (tối thiểu 8 ký tự). Trang này sẽ tự khóa sau khi khởi tạo xong.
          </div>
        )}

        {error && (
          <div className="anim-slide-up rounded-xl border border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] px-3.5 py-2.5 text-xs font-medium text-[var(--status-danger)]">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {!step2fa ? (
            <div key="step-login" className="anim-slide-up space-y-3.5">
              <div>
                <FieldLabel htmlFor="hg-username">Tên đăng nhập</FieldLabel>
                <Input
                  id="hg-username"
                  type="text"
                  required
                  autoFocus
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin"
                />
              </div>

              <div>
                <FieldLabel htmlFor="hg-password">
                  Mật khẩu {needsSetup ? '(tối thiểu 8 ký tự)' : ''}
                </FieldLabel>
                <Input
                  id="hg-password"
                  type="password"
                  required
                  minLength={needsSetup ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </div>

              {needsSetup && (
                <div>
                  <FieldLabel htmlFor="hg-confirm">Nhập lại mật khẩu</FieldLabel>
                  <Input
                    id="hg-confirm"
                    type="password"
                    required
                    minLength={8}
                    value={confirmPass}
                    onChange={(e) => setConfirmPass(e.target.value)}
                    placeholder="••••••••"
                  />
                </div>
              )}
            </div>
          ) : (
            <div key="step-2fa" className="anim-slide-up">
              <FieldLabel htmlFor="hg-otp">
                Mã Authenticator (6 số) hoặc Recovery Code (XXXX-XXXX)
              </FieldLabel>
              <Input
                id="hg-otp"
                type="text"
                required
                autoFocus
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value)}
                placeholder="123456"
                className="text-center font-semibold tracking-widest tabular-nums"
              />
            </div>
          )}

          <Button type="submit" loading={loading} size="lg" className="w-full">
            {!loading &&
              (needsSetup ? (
                <UserPlus className="h-4 w-4" />
              ) : step2fa ? (
                <KeyRound className="h-4 w-4" />
              ) : (
                <LogIn className="h-4 w-4" />
              ))}
            <span>
              {loading
                ? 'Đang xác thực...'
                : needsSetup
                  ? 'Tạo tài khoản Admin & Bắt đầu'
                  : step2fa
                    ? 'Xác nhận mã 2FA'
                    : 'Đăng nhập'}
            </span>
          </Button>

          {step2fa && (
            <button
              type="button"
              onClick={() => {
                setStep2fa(false);
                setOtpCode('');
                setError('');
              }}
              className="w-full py-1.5 text-center text-xs font-medium text-accent-text hover:underline"
            >
              Quay lại nhập tài khoản khác
            </button>
          )}
        </form>

        <div className="flex items-center justify-center gap-1.5 border-t border-line pt-4 text-[11px] text-caption">
          <Lock className="h-3 w-3 shrink-0" />
          <span>2FA TOTP • scrypt • CSRF Double-Submit • Hash-Chained Audit</span>
        </div>
      </Card>
    </div>
  );
}
