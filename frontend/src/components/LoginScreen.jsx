import React, { useState } from 'react';
import { ShieldCheck, Lock, UserPlus, LogIn, KeyRound } from 'lucide-react';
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
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <div className="glass-panel w-full max-w-md rounded-2xl p-6 shadow-2xl space-y-5">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-600/20 text-indigo-400 ring-1 ring-indigo-500/30">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-ink">HomeGuard AI Pro</h1>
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
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-300 leading-relaxed">
            Lần chạy đầu tiên: Hãy tạo tài khoản Admin (tối thiểu 8 ký tự). Trang này sẽ tự khóa sau khi khởi tạo xong.
          </div>
        )}

        {error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-400">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {!step2fa ? (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium text-muted">
                  Tên đăng nhập
                </label>
                <input
                  type="text"
                  required
                  autoFocus
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin"
                  className="w-full rounded-lg border border-line bg-elevated px-3.5 py-2.5 text-sm text-ink focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-muted">
                  Mật khẩu {needsSetup ? '(tối thiểu 8 ký tự)' : ''}
                </label>
                <input
                  type="password"
                  required
                  minLength={needsSetup ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-lg border border-line bg-elevated px-3.5 py-2.5 text-sm text-ink focus:border-indigo-500 focus:outline-none"
                />
              </div>

              {needsSetup && (
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">
                    Nhập lại mật khẩu
                  </label>
                  <input
                    type="password"
                    required
                    minLength={8}
                    value={confirmPass}
                    onChange={(e) => setConfirmPass(e.target.value)}
                    placeholder="••••••••"
                    className="w-full rounded-lg border border-line bg-elevated px-3.5 py-2.5 text-sm text-ink focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              )}
            </>
          ) : (
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">
                Mã Authenticator (6 số) hoặc Recovery Code (XXXX-XXXX)
              </label>
              <input
                type="text"
                required
                autoFocus
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value)}
                placeholder="123456"
                className="w-full rounded-lg border border-line bg-elevated px-3.5 py-2.5 text-center text-base font-semibold tracking-widest text-ink tabular-nums focus:border-indigo-500 focus:outline-none"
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
              className="w-full text-center text-xs text-muted hover:text-ink"
            >
              Quay lại nhập tài khoản khác
            </button>
          )}
        </form>

        <div className="flex items-center justify-center gap-1.5 text-[11px] text-muted">
          <Lock className="h-3 w-3" />
          <span>2FA TOTP • scrypt • CSRF Double-Submit • Hash-Chained Audit</span>
        </div>
      </div>
    </div>
  );
}
