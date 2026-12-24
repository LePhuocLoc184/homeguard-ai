import React, { useState } from 'react';
import { ShieldAlert, KeyRound } from 'lucide-react';
import Modal from './ui/Modal';
import Button from './ui/Button';
import { api } from '../api/client';

export default function SudoModal({ open, totpEnabled, onClose, onUnlocked }) {
  const [password, setPassword] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  if (!open) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      await api.reauth({
        password: password || undefined,
        otp_code: otpCode || undefined,
      });
      setPassword('');
      setOtpCode('');
      onUnlocked();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal
      title="Xác thực lại (Sudo Mode — 5 phút)"
      subtitle="Thao tác nhạy cảm yêu cầu xác nhận mật khẩu hoặc mã 2FA của Quản trị viên."
      onClose={onClose}
      maxWidth="max-w-md"
    >
      <form onSubmit={handleSubmit} className="space-y-3.5">
        {error && (
          <div className="flex items-center gap-2 rounded-lg border border-[#E95D3A]/45 bg-[#FEF2F2] px-3 py-2 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {totpEnabled && (
          <div>
            <label className="mb-1 block text-xs font-medium text-muted">
              Mã 2FA 6 số (hoặc nhập mật khẩu bên dưới)
            </label>
            <input
              type="text"
              autoFocus
              inputMode="numeric"
              placeholder="123456"
              value={otpCode}
              onChange={(e) => setOtpCode(e.target.value)}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink tabular-nums"
            />
          </div>
        )}

        <div>
          <label className="mb-1 block text-xs font-medium text-muted">
            Mật khẩu tài khoản
          </label>
          <input
            type="password"
            autoFocus={!totpEnabled}
            placeholder="••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink"
          />
        </div>

        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="secondary" onClick={onClose}>
            Hủy
          </Button>
          <Button type="submit" disabled={loading || (!password && !otpCode)}>
            <KeyRound className="h-4 w-4" />
            <span>{loading ? 'Đang kiểm tra...' : 'Mở khóa 5 phút'}</span>
          </Button>
        </div>
      </form>
    </Modal>
  );
}
