import React, { useState } from 'react';
import { Shield, Lock, UserPlus, LogIn, KeyRound } from 'lucide-react';
import { api } from '../api/client';
import Button from './ui/Button';

export default function LoginScreen({ needsSetup, onSuccess }) {
  const [username, setUsername] = useState(needsSetup ? 'admin' : '');
  const [password, setPassword] = useState('');
  const [confirmPass, setConfirmPass] = useState('');
  const [step2fa, setStep2fa] = useState(false);
  const [otpCode, setOtpCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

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
    <div className="pt-safe pb-safe flex min-h-dvh items-center justify-center bg-subtle px-4 py-8">
      <div className="animate-fade-slide-up w-full max-w-md rounded-2xl border border-line bg-surface p-5 sm:p-6 shadow-elevated space-y-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]">
            <Shield className="h-5 w-5" strokeWidth={1.8} />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-ink">HomeGuard AI</h1>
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
          <div className="rounded-[10px] border border-[#FACC15]/60 bg-[#FEFCE8] px-3.5 py-2.5 text-xs text-[#854D0E] dark:bg-[#FACC15]/15 dark:text-[#FDE047] leading-relaxed">
            Lần chạy đầu tiên: Hãy tạo tài khoản Admin (tối thiểu 8 ký tự). Trang này sẽ tự khóa sau khi khởi tạo xong.
          </div>
        )}

        {error && (
          <div className="animate-fade-slide-up rounded-[10px] border border-[#E95D3A]/45 bg-[#FEF2F2] px-3.5 py-2.5 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {!step2fa ? (
            <div key="step-login" className="animate-fade-slide-up space-y-3.5">
              <div>
                <label className="mb-1 block text-xs font-medium text-secondary">
                  Tên đăng nhập
                </label>
                <input
                  type="text"
                  required
                  autoFocus
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin"
                  className="w-full rounded-[10px] border border-strong bg-surface px-3.5 py-2.5 text-sm text-ink focus:border-ink focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-secondary">
                  Mật khẩu {needsSetup ? '(tối thiểu 8 ký tự)' : ''}
                </label>
                <input
                  type="password"
                  required
                  minLength={needsSetup ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-[10px] border border-strong bg-surface px-3.5 py-2.5 text-sm text-ink focus:border-ink focus:outline-none"
                />
              </div>

              {needsSetup && (
                <div>
                  <label className="mb-1 block text-xs font-medium text-secondary">
                    Nhập lại mật khẩu
                  </label>
                  <input
                    type="password"
                    required
                    minLength={8}
                    value={confirmPass}
                    onChange={(e) => setConfirmPass(e.target.value)}
                    placeholder="••••••••"
                    className="w-full rounded-[10px] border border-strong bg-surface px-3.5 py-2.5 text-sm text-ink focus:border-ink focus:outline-none"
                  />
                </div>
              )}
            </div>
          ) : (
            <div key="step-2fa" className="animate-fade-slide-up">
              <label className="mb-1 block text-xs font-medium text-secondary">
                Mã Authenticator (6 số) hoặc Recovery Code (XXXX-XXXX)
              </label>
              <input
                type="text"
                required
                autoFocus
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value)}
                placeholder="123456"
                className="w-full rounded-[10px] border border-strong bg-surface px-3.5 py-2.5 text-center text-base font-semibold tracking-widest text-ink tabular-nums focus:border-ink focus:outline-none"
              />
            </div>
          )}

          <Button type="submit" disabled={loading} className="w-full py-2.5">
            {needsSetup ? (
              <UserPlus className="h-4 w-4" />
            ) : step2fa ? (
              <KeyRound className="h-4 w-4" />
            ) : (
              <LogIn className="h-4 w-4" />
            )}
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
              className="w-full py-1 text-center text-xs text-muted hover:text-ink"
            >
              Quay lại nhập tài khoản khác
            </button>
          )}
        </form>

        <div className="flex items-center justify-center gap-1.5 border-t border-line pt-4 text-[11px] text-caption">
          <Lock className="h-3 w-3 shrink-0" />
          <span>2FA TOTP • scrypt • CSRF Double-Submit • Hash-Chained Audit</span>
        </div>
      </div>
    </div>
  );
}
