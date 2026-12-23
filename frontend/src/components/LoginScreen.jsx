import React, { useState } from 'react';
import { ShieldCheck, Lock, UserPlus, LogIn } from 'lucide-react';
import { api } from '../api/client';
import Button from './ui/Button';

export default function LoginScreen({ needsSetup, onSuccess }) {
  const [username, setUsername] = useState(needsSetup ? 'admin' : '');
  const [password, setPassword] = useState('');
  const [confirmPass, setConfirmPass] = useState('');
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
      const user = needsSetup
        ? await api.setupAdmin({ username, password })
        : await api.login({ username, password });
      onSuccess(user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <div className="glass-panel w-full max-w-md rounded-3xl p-6 shadow-2xl space-y-5">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-indigo-600/20 text-indigo-400 ring-1 ring-indigo-500/30">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-ink">HomeGuard AI</h1>
            <p className="text-xs text-muted">
              {needsSetup
                ? 'Khởi tạo tài khoản Quản trị (Admin) đầu tiên'
                : 'Đăng nhập để truy cập Trung tâm giám sát'}
            </p>
          </div>
        </div>

        {needsSetup && (
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200 leading-relaxed">
            Lần chạy đầu tiên: Hãy tạo tài khoản Admin (tối thiểu 8 ký tự). Trang này sẽ tự khóa sau khi khởi tạo xong.
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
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
              className="w-full rounded-xl border border-line bg-elevated px-3.5 py-2.5 text-sm text-ink focus:border-indigo-500 focus:outline-none"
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
              className="w-full rounded-xl border border-line bg-elevated px-3.5 py-2.5 text-sm text-ink focus:border-indigo-500 focus:outline-none"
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
                className="w-full rounded-xl border border-line bg-elevated px-3.5 py-2.5 text-sm text-ink focus:border-indigo-500 focus:outline-none"
              />
            </div>
          )}

          <Button type="submit" disabled={loading} className="w-full py-2.5">
            {needsSetup ? <UserPlus className="h-4 w-4" /> : <LogIn className="h-4 w-4" />}
            <span>
              {loading
                ? 'Đang xử lý...'
                : needsSetup
                  ? 'Tạo tài khoản Admin & Bắt đầu'
                  : 'Đăng nhập'}
            </span>
          </Button>
        </form>

        <div className="flex items-center justify-center gap-1.5 text-[11px] text-muted">
          <Lock className="h-3 w-3" />
          <span>Bảo mật phiên HttpOnly Cookie • scrypt + HMAC-SHA256</span>
        </div>
      </div>
    </div>
  );
}
