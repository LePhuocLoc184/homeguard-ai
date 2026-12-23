import React, { useState, useEffect, useCallback } from 'react';
import {
  Server,
  Trash2,
  Download,
  Shield,
  UserPlus,
  KeyRound,
  RefreshCw,
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import ConfirmDialog from './ui/ConfirmDialog';

export default function AdminSystemView({ currentUser, onToast }) {
  const [health, setHealth] = useState(null);
  const [auditLogs, setAuditLogs] = useState([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [auditFilter, setAuditFilter] = useState('');
  const [users, setUsers] = useState([]);
  const [newUser, setNewUser] = useState({ username: '', password: '', role: 'viewer' });
  const [pwdForm, setPwdForm] = useState({ current_password: '', new_password: '' });
  const [includeSnapshots, setIncludeSnapshots] = useState(false);
  const [confirmCleanup, setConfirmCleanup] = useState(false);

  const isAdmin = currentUser?.role === 'admin';

  const loadAdminData = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const [h, logs, u] = await Promise.all([
        api.getSystemHealth(),
        api.listAuditLogs({ action: auditFilter || undefined, limit: 30 }),
        api.listUsers(),
      ]);
      setHealth(h);
      setAuditLogs(logs.items || []);
      setAuditTotal(logs.total || 0);
      setUsers(u);
    } catch (err) {
      onToast('error', err.message);
    }
  }, [isAdmin, auditFilter, onToast]);

  useEffect(() => {
    loadAdminData();
  }, [loadAdminData]);

  const handleCleanup = async () => {
    setConfirmCleanup(false);
    try {
      const res = await api.triggerCleanup();
      onToast('success', `Đã dọn ${res.deleted_events} sự kiện cũ (giữ nguyên sự kiện gắn sao).`);
      await loadAdminData();
    } catch (err) {
      onToast('error', err.message);
    }
  };

  const handleCreateUser = async (e) => {
    e.preventDefault();
    try {
      await api.createUser(newUser);
      setNewUser({ username: '', password: '', role: 'viewer' });
      onToast('success', 'Đã tạo tài khoản gia đình mới.');
      await loadAdminData();
    } catch (err) {
      onToast('error', err.message);
    }
  };

  const handleChangeOwnPassword = async (e) => {
    e.preventDefault();
    try {
      const res = await api.changePassword(pwdForm);
      setPwdForm({ current_password: '', new_password: '' });
      onToast('success', res.message || 'Đã đổi mật khẩu.');
    } catch (err) {
      onToast('error', err.message);
    }
  };

  const fmtUptime = (sec = 0) => {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    return `${h}h ${m}m`;
  };

  return (
    <div className="space-y-6">
      {/* Own password change (available to both admin & viewer) */}
      <Card className="space-y-3">
        <div className="flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-indigo-400" />
          <h2 className="text-sm font-semibold text-ink">
            Đổi mật khẩu tài khoản ({currentUser?.username} • {currentUser?.role})
          </h2>
        </div>
        <form onSubmit={handleChangeOwnPassword} className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <input
            type="password"
            required
            placeholder="Mật khẩu hiện tại"
            value={pwdForm.current_password}
            onChange={(e) => setPwdForm({ ...pwdForm, current_password: e.target.value })}
            className="rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
          />
          <input
            type="password"
            required
            minLength={8}
            placeholder="Mật khẩu mới (>= 8 ký tự)"
            value={pwdForm.new_password}
            onChange={(e) => setPwdForm({ ...pwdForm, new_password: e.target.value })}
            className="rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
          />
          <Button type="submit" size="sm">
            Cập nhật mật khẩu
          </Button>
        </form>
      </Card>

      {isAdmin && (
        <>
          {/* System Health & Maintenance */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-7 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Server className="h-4 w-4 text-sky-400" />
                  <h2 className="text-sm font-semibold text-ink">
                    Tình trạng Cloud VPS & Models
                  </h2>
                </div>
                <Button variant="ghost" size="xs" onClick={loadAdminData}>
                  <RefreshCw className="h-3.5 w-3.5" />
                </Button>
              </div>

              {health && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 text-xs">
                  <div className="rounded-xl border border-line bg-elevated/60 p-3">
                    <div className="text-muted">RAM hệ thống</div>
                    <div className="mt-1 font-semibold text-ink">
                      {health.ram_used_mb}/{health.ram_total_mb} MB ({health.ram_percent}%)
                    </div>
                  </div>
                  <div className="rounded-xl border border-line bg-elevated/60 p-3">
                    <div className="text-muted">Đĩa trống</div>
                    <div className="mt-1 font-semibold text-ink">
                      {health.disk_free_gb}/{health.disk_total_gb} GB
                    </div>
                  </div>
                  <div className="rounded-xl border border-line bg-elevated/60 p-3">
                    <div className="text-muted">Uptime</div>
                    <div className="mt-1 font-semibold text-ink">
                      {fmtUptime(health.uptime_seconds)}
                    </div>
                  </div>
                  <div className="rounded-xl border border-line bg-elevated/60 p-3">
                    <div className="text-muted">SQLite DB</div>
                    <div className="mt-1 font-semibold text-ink">{health.db_size_mb} MB</div>
                  </div>
                  <div className="rounded-xl border border-line bg-elevated/60 p-3">
                    <div className="text-muted">Storage ảnh</div>
                    <div className="mt-1 font-semibold text-ink">{health.storage_size_mb} MB</div>
                  </div>
                  <div className="rounded-xl border border-line bg-elevated/60 p-3">
                    <div className="text-muted">AI Models</div>
                    <div className="mt-1 font-semibold text-ink truncate" title={health.yolo_model}>
                      {health.yolo_model} • Face {health.face_models_ready ? 'ON' : 'OFF'}
                    </div>
                  </div>
                </div>
              )}
            </Card>

            <Card className="lg:col-span-5 space-y-3">
              <h2 className="text-sm font-semibold text-ink">Bảo trì & Sao lưu</h2>
              <p className="text-xs text-muted">
                File sao lưu dùng SQLite Online Backup API (không bao gồm .env).
              </p>
              <label className="flex items-center gap-2 text-xs text-ink">
                <input
                  type="checkbox"
                  checked={includeSnapshots}
                  onChange={(e) => setIncludeSnapshots(e.target.checked)}
                />
                <span>Kèm toàn bộ ảnh snapshots (nặng hơn)</span>
              </label>
              <div className="flex flex-wrap gap-2">
                <a
                  href={api.backupUrl(includeSnapshots)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Tải Backup (.zip)</span>
                </a>
                <Button variant="danger" size="sm" onClick={() => setConfirmCleanup(true)}>
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Dọn ảnh cũ ngay</span>
                </Button>
              </div>
            </Card>
          </div>

          {/* Family Accounts */}
          <Card className="space-y-4">
            <div className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-emerald-400" />
              <h2 className="text-sm font-semibold text-ink">
                Tài khoản gia đình (admin / viewer)
              </h2>
            </div>

            <form onSubmit={handleCreateUser} className="grid grid-cols-1 gap-2.5 sm:grid-cols-4">
              <input
                type="text"
                required
                minLength={3}
                placeholder="Username (vd: nguoithan)"
                value={newUser.username}
                onChange={(e) => setNewUser({ ...newUser, username: e.target.value })}
                className="rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
              />
              <input
                type="password"
                required
                minLength={8}
                placeholder="Mật khẩu (>= 8 ký tự)"
                value={newUser.password}
                onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                className="rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
              />
              <select
                value={newUser.role}
                onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                className="rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
              >
                <option value="viewer">viewer (Chỉ xem & đổi chế độ)</option>
                <option value="admin">admin (Toàn quyền)</option>
              </select>
              <Button type="submit" size="sm">
                <UserPlus className="h-3.5 w-3.5" />
                <span>Thêm tài khoản</span>
              </Button>
            </form>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-line text-muted">
                  <tr>
                    <th className="py-2 pr-3">Username</th>
                    <th className="py-2 pr-3">Vai trò</th>
                    <th className="py-2 pr-3">Trạng thái</th>
                    <th className="py-2 pr-3">Đăng nhập cuối</th>
                    <th className="py-2">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="py-2 pr-3 font-medium text-ink">{u.username}</td>
                      <td className="py-2 pr-3">
                        <Badge tone={u.role === 'admin' ? 'indigo' : 'neutral'}>{u.role}</Badge>
                      </td>
                      <td className="py-2 pr-3">
                        <Badge tone={u.is_active ? 'green' : 'red'}>
                          {u.is_active ? 'Hoạt động' : 'Đã khóa'}
                        </Badge>
                      </td>
                      <td className="py-2 pr-3 text-muted">
                        {u.last_login_at
                          ? new Date(u.last_login_at).toLocaleString('vi-VN')
                          : 'Chưa từng'}
                      </td>
                      <td className="py-2">
                        {u.id !== currentUser.id && (
                          <Button
                            size="xs"
                            variant="secondary"
                            onClick={async () => {
                              await api.updateUser(u.id, { is_active: !u.is_active });
                              await loadAdminData();
                            }}
                          >
                            {u.is_active ? 'Khóa' : 'Mở khóa'}
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {/* Audit Logs */}
          <Card className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-ink">
                Nhật ký bảo mật (Audit Logs — {auditTotal})
              </h2>
              <select
                value={auditFilter}
                onChange={(e) => setAuditFilter(e.target.value)}
                className="rounded-xl border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
              >
                <option value="">Tất cả hành động</option>
                <option value="login_success">login_success</option>
                <option value="login_failed">login_failed</option>
                <option value="change_house_mode">change_house_mode</option>
                <option value="create_camera">create_camera</option>
                <option value="delete_camera">delete_camera</option>
                <option value="rotate_camera_credentials">rotate_camera_credentials</option>
                <option value="update_settings">update_settings</option>
                <option value="download_backup">download_backup</option>
              </select>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-line text-muted">
                  <tr>
                    <th className="py-2 pr-3">Thời gian</th>
                    <th className="py-2 pr-3">Tài khoản</th>
                    <th className="py-2 pr-3">Hành động</th>
                    <th className="py-2 pr-3">Đối tượng</th>
                    <th className="py-2 pr-3">IP</th>
                    <th className="py-2">Chi tiết</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="py-1.5 pr-3 text-muted whitespace-nowrap">
                        {new Date(log.created_at).toLocaleString('vi-VN')}
                      </td>
                      <td className="py-1.5 pr-3 font-medium text-ink">{log.username}</td>
                      <td className="py-1.5 pr-3">
                        <Badge tone={log.success ? 'neutral' : 'red'}>{log.action}</Badge>
                      </td>
                      <td className="py-1.5 pr-3 text-muted">{log.target}</td>
                      <td className="py-1.5 pr-3 text-muted">{log.ip_address}</td>
                      <td className="py-1.5 text-muted truncate max-w-xs">{log.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}

      <ConfirmDialog
        open={confirmCleanup}
        title="Dọn ảnh & sự kiện cũ ngay?"
        message="Hệ thống sẽ xóa các sự kiện và ảnh đã vượt quá số ngày lưu trữ (RETENTION_DAYS), nhưng vẫn GIỮ LẠI toàn bộ sự kiện đã gắn sao (Starred)."
        confirmLabel="Dọn ngay"
        danger
        onConfirm={handleCleanup}
        onCancel={() => setConfirmCleanup(false)}
      />
    </div>
  );
}
