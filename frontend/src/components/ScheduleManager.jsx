import React, { useState, useEffect, useCallback } from 'react';
import { CalendarClock, Plus, Trash2, Power, Sparkles, Bell, Sliders, Users, RotateCcw, MoonStar } from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Button from './ui/Button';
import Badge from './ui/Badge';
import SegmentedControl from './ui/SegmentedControl';
import { formatDateTimeVN } from '../utils/datetime';

const DAYS = [
  { id: 0, label: 'T2' },
  { id: 1, label: 'T3' },
  { id: 2, label: 'T4' },
  { id: 3, label: 'T5' },
  { id: 4, label: 'T6' },
  { id: 5, label: 'T7' },
  { id: 6, label: 'CN' },
];

const MODE_LABELS = {
  home: 'Ở nhà (home)',
  away: 'Vắng nhà (away)',
  night: 'Ngủ đêm (night)',
  guest: 'Có khách (guest)',
  vacation: 'Vắng dài ngày (vacation)',
};

const SUB_TABS = [
  { id: 'schedules', label: 'Lịch & Vision LLM' },
  { id: 'profiles', label: 'Kịch bản giám sát (5 Modes)' },
  { id: 'presence', label: 'Hiện diện & Night-Watch' },
];

export default function ScheduleManager({ status, onStatusRefresh, isAdmin = true, onToast }) {
  const [subTab, setSubTab] = useState('schedules');
  const [schedules, setSchedules] = useState([]);
  const [name, setName] = useState('');
  const [targetMode, setTargetMode] = useState('night');
  const [triggerTime, setTriggerTime] = useState('23:00');
  const [days, setDays] = useState([0, 1, 2, 3, 4, 5, 6]);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [visionProvider, setVisionProvider] = useState(status?.vision_provider || 'mock');
  const [visionModel, setVisionModel] = useState(status?.vision_model || 'gemini-2.5-flash');
  const [enableOnYellow, setEnableOnYellow] = useState(status?.vision_enable_on_yellow || false);
  const [digestEnabled, setDigestEnabled] = useState(status?.daily_digest_enabled ?? true);
  const [digestTime, setDigestTime] = useState(status?.daily_digest_time || '21:00');

  const [profiles, setProfiles] = useState(() => status?.mode_profiles || {});
  const [savingProfiles, setSavingProfiles] = useState(false);

  const [presences, setPresences] = useState([]);
  const [presenceAutoSwitch, setPresenceAutoSwitch] = useState(status?.presence_auto_switch ?? true);
  const [nightWatchEnabled, setNightWatchEnabled] = useState(status?.night_watch_enabled ?? false);
  const [nightWatchTime, setNightWatchTime] = useState(status?.night_watch_time || '23:00');

  useEffect(() => {
    if (status) {
      setVisionProvider(status.vision_provider || 'mock');
      setVisionModel(status.vision_model || 'gemini-2.5-flash');
      setEnableOnYellow(Boolean(status.vision_enable_on_yellow));
      setDigestEnabled(Boolean(status.daily_digest_enabled));
      setDigestTime(status.daily_digest_time || '21:00');
      if (status.mode_profiles) setProfiles(status.mode_profiles);
      setPresenceAutoSwitch(status.presence_auto_switch ?? true);
      setNightWatchEnabled(Boolean(status.night_watch_enabled));
      setNightWatchTime(status.night_watch_time || '23:00');
    }
  }, [status]);

  const loadSchedules = useCallback(async () => {
    try {
      const data = await api.listSchedules();
      setSchedules(data);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  const loadPresence = useCallback(async () => {
    try {
      const rows = await api.listPresence();
      setPresences(rows || []);
    } catch {
      // ignore if viewer or unavailable
    }
  }, []);

  useEffect(() => {
    loadSchedules();
    loadPresence();
  }, [loadSchedules, loadPresence]);

  const toggleDay = (id) => {
    setDays((prev) =>
      prev.includes(id) ? prev.filter((d) => d !== id) : [...prev, id].sort()
    );
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await api.createSchedule({
        name,
        target_mode: targetMode,
        trigger_time: triggerTime,
        days_of_week: days,
        is_enabled: true,
      });
      setName('');
      if (onToast) onToast('success', 'Đã thêm lịch tự động.');
      await loadSchedules();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveVisionAndDigest = async () => {
    setError('');
    try {
      await api.updateSettings({
        vision_provider: visionProvider,
        vision_model: visionModel.trim() || 'gemini-2.5-flash',
        vision_enable_on_yellow: enableOnYellow,
        daily_digest_enabled: digestEnabled,
        daily_digest_time: digestTime,
      });
      if (onToast) onToast('success', 'Đã lưu cấu hình Vision LLM & Báo cáo ngày!');
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleProfileField = (modeKey, field, val) => {
    setProfiles((prev) => ({
      ...prev,
      [modeKey]: { ...(prev[modeKey] || {}), [field]: val },
    }));
  };

  const handleSaveProfiles = async () => {
    setSavingProfiles(true);
    setError('');
    try {
      const payload = {};
      Object.entries(profiles).forEach(([k, v]) => {
        payload[k] = {
          cooldown_multiplier: Number(v.cooldown_multiplier) || 1.0,
          escalation_delay_minutes: Number(v.escalation_delay_minutes) || 3,
          loitering_threshold_seconds: Number(v.loitering_threshold_seconds) || 90,
          fall_min_confidence: Number(v.fall_min_confidence) || 0.75,
          vision_enabled: Boolean(v.vision_enabled),
          tamper_alert_enabled: Boolean(v.tamper_alert_enabled),
          notify_min_level: v.notify_min_level === 'RED' ? 'RED' : 'YELLOW',
        };
      });
      await api.updateModeProfiles(payload);
      if (onToast) onToast('success', 'Đã cập nhật hồ sơ 5 chế độ giám sát.');
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingProfiles(false);
    }
  };

  const handleResetProfiles = async () => {
    setSavingProfiles(true);
    try {
      const updated = await api.resetModeProfiles();
      if (updated?.mode_profiles) setProfiles(updated.mode_profiles);
      if (onToast) onToast('info', 'Đã khôi phục mặc định 5 kịch bản giám sát.');
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingProfiles(false);
    }
  };

  const handleSavePresenceAndNightWatch = async () => {
    setError('');
    try {
      await api.updateSettings({
        presence_auto_switch: presenceAutoSwitch,
        night_watch_enabled: nightWatchEnabled,
        night_watch_time: nightWatchTime,
      });
      if (onToast) onToast('success', 'Đã lưu cài đặt Hiện diện & Night-Watch Check!');
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-6">
      <SegmentedControl
        options={SUB_TABS}
        value={subTab}
        onChange={setSubTab}
        scrollable
        accent
        className="w-full max-w-2xl"
      />

      {error && (
        <div className="rounded-xl border border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] px-4 py-2 text-xs text-[var(--status-danger)]">
          {error}
        </div>
      )}

      {subTab === 'schedules' && (
        <>
          {isAdmin && (
            <Card className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-muted" />
                  <h2 className="text-base font-semibold text-ink">
                    Cấu hình Vision LLM & Báo cáo hằng ngày
                  </h2>
                </div>
                {status && (
                  <span className="text-xs text-muted tabular-nums">
                    Quota hôm nay: <strong className="text-ink">{status.vision_daily_calls}/{status.vision_max_daily_calls}</strong> •
                    API Key: {status.vision_api_key_configured ? status.vision_api_key_masked : 'Chưa điền trong .env'}
                  </span>
                )}
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 items-end">
                <div>
                  <label className="mb-1 block text-xs text-muted">Provider</label>
                  <select
                    value={visionProvider}
                    onChange={(e) => setVisionProvider(e.target.value)}
                    className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
                  >
                    <option value="mock">mock (Giả lập)</option>
                    <option value="gemini">gemini (Google Gemini)</option>
                    <option value="openai_compatible">openai_compatible</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs text-muted">Model ID</label>
                  <input
                    type="text"
                    value={visionModel}
                    onChange={(e) => setVisionModel(e.target.value)}
                    className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs text-muted">Giờ gửi Daily Digest</label>
                  <div className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={digestEnabled}
                      onChange={(e) => setDigestEnabled(e.target.checked)}
                    />
                    <input
                      type="time"
                      value={digestTime}
                      onChange={(e) => setDigestTime(e.target.value)}
                      className="flex-1 rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
                    />
                  </div>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 text-xs text-ink">
                    <input
                      type="checkbox"
                      checked={enableOnYellow}
                      onChange={(e) => setEnableOnYellow(e.target.checked)}
                    />
                    <span>LLM cho YELLOW</span>
                  </label>
                  <Button size="sm" onClick={handleSaveVisionAndDigest}>
                    Lưu cài đặt
                  </Button>
                </div>
              </div>
            </Card>
          )}

          <Card className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs text-ink">
              <CalendarClock className="h-4 w-4 text-muted" />
              <span>Múi giờ chạy lịch tự động: <strong>Asia/Ho_Chi_Minh</strong></span>
            </div>
            {isAdmin && (
              <label className="flex items-center gap-2 text-xs text-ink">
                <Bell className="h-3.5 w-3.5 text-muted" />
                <input
                  type="checkbox"
                  checked={status?.schedule_notify_telegram ?? true}
                  onChange={async (e) => {
                    await api.updateSettings({ schedule_notify_telegram: e.target.checked });
                    if (onStatusRefresh) await onStatusRefresh();
                  }}
                />
                <span>
                  {status?.telegram_ui_hidden ?? true
                    ? 'Báo thông báo khi lịch tự đổi chế độ'
                    : 'Báo Telegram khi lịch tự đổi chế độ'}
                </span>
              </label>
            )}
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {isAdmin && (
              <div className="lg:col-span-4">
                <Card>
                  <form onSubmit={handleCreate} className="space-y-3.5">
                    <h2 className="text-base font-semibold text-ink">Thêm lịch chuyển chế độ</h2>
                    <div>
                      <label className="mb-1 block text-xs text-muted">Tên lịch *</label>
                      <input
                        type="text"
                        required
                        placeholder="VD: Bật Ngủ đêm"
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="mb-1 block text-xs text-muted">Chế độ đích</label>
                        <select
                          value={targetMode}
                          onChange={(e) => setTargetMode(e.target.value)}
                          className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                        >
                          <option value="home">Ở nhà (home)</option>
                          <option value="away">Vắng nhà (away)</option>
                          <option value="night">Ngủ đêm (night)</option>
                          <option value="guest">Có khách (guest)</option>
                          <option value="vacation">Du lịch (vacation)</option>
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-xs text-muted">Giờ</label>
                        <input
                          type="time"
                          value={triggerTime}
                          onChange={(e) => setTriggerTime(e.target.value)}
                          className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                        />
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {DAYS.map((d) => (
                        <button
                          key={d.id}
                          type="button"
                          onClick={() => toggleDay(d.id)}
                          className={`min-h-[36px] min-w-[36px] sm:min-h-0 sm:min-w-0 rounded-md px-2.5 py-1 text-xs font-medium ${
                            days.includes(d.id)
                              ? 'bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                              : 'border border-line bg-subtle text-muted'
                          }`}
                        >
                          {d.label}
                        </button>
                      ))}
                    </div>
                    <Button type="submit" disabled={submitting} className="w-full">
                      <Plus className="h-4 w-4" />
                      <span>Thêm lịch</span>
                    </Button>
                  </form>
                </Card>
              </div>
            )}

            <div className={`${isAdmin ? 'lg:col-span-8' : 'lg:col-span-12'} space-y-3`}>
              {schedules.map((s) => (
                <Card key={s.id} className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-lg font-bold text-ink tabular-nums">{s.trigger_time}</span>
                      <span className="text-sm font-semibold text-ink">{s.name}</span>
                      <Badge>→ {s.target_mode}</Badge>
                    </div>
                    <p className="mt-1 text-xs text-muted">
                      {s.days_of_week.map((d) => DAYS.find((x) => x.id === d)?.label).join(', ')}
                      {s.last_triggered_date ? ` • Chạy gần nhất: ${s.last_triggered_date}` : ''}
                    </p>
                  </div>
                  {isAdmin && (
                    <div className="flex items-center gap-2">
                      <Button
                        size="xs"
                        variant={s.is_enabled ? 'success' : 'secondary'}
                        onClick={async () => {
                          await api.updateSchedule(s.id, { is_enabled: !s.is_enabled });
                          await loadSchedules();
                        }}
                      >
                        <Power className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        size="xs"
                        variant="danger"
                        onClick={async () => {
                          await api.deleteSchedule(s.id);
                          await loadSchedules();
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  )}
                </Card>
              ))}
            </div>
          </div>
        </>
      )}

      {subTab === 'profiles' && (
        <Card className="p-0 overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
            <div className="flex items-center gap-2">
              <Sliders className="h-4 w-4 text-muted" />
              <div>
                <h2 className="text-base font-semibold text-ink">Kịch bản giám sát động (Mode Profiles)</h2>
                <p className="text-xs text-muted">
                  Tùy chỉnh hệ số Cooldown, Leo thang, Ngưỡng lảng vảng, Té ngã, Vision & Tamper theo từng chế độ
                </p>
              </div>
            </div>
            {isAdmin && (
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" disabled={savingProfiles} onClick={handleResetProfiles}>
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Khôi phục mặc định</span>
                </Button>
                <Button size="sm" disabled={savingProfiles} onClick={handleSaveProfiles}>
                  {savingProfiles ? 'Đang lưu...' : 'Lưu hồ sơ (Sudo)'}
                </Button>
              </div>
            )}
          </div>

          <div className="border-b border-line bg-subtle/40 px-4 py-1.5 text-[11px] text-muted md:hidden">
            ← Vuốt ngang bảng để xem & chỉnh đủ các cột thông số →
          </div>
          <div className="overflow-x-auto touch-scroll-x">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-line bg-subtle/60 text-[11px] font-semibold uppercase tracking-[0.05em] text-caption">
                <tr>
                  <th className="py-3 pl-5 pr-3">Chế độ</th>
                  <th className="py-3 px-2">Hệ số CD</th>
                  <th className="py-3 px-2">Leo thang (p)</th>
                  <th className="py-3 px-2">Lảng vảng (s)</th>
                  <th className="py-3 px-2">Té ngã min</th>
                  <th className="py-3 px-2">Báo từ mức</th>
                  <th className="py-3 px-2">Vision LLM</th>
                  <th className="py-3 pl-2 pr-5">Tamper</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line tabular-nums">
                {Object.keys(MODE_LABELS).map((modeKey) => {
                  const prof = profiles[modeKey] || {};
                  return (
                    <tr key={modeKey} className="hover:bg-subtle/40">
                      <td className="py-3 pl-5 pr-3 font-semibold text-ink whitespace-nowrap">
                        {MODE_LABELS[modeKey]}
                      </td>
                      <td className="py-2 px-2">
                        <input
                          type="number"
                          step="0.1"
                          min="0.2"
                          max="5"
                          disabled={!isAdmin}
                          value={prof.cooldown_multiplier ?? 1}
                          onChange={(e) => handleProfileField(modeKey, 'cooldown_multiplier', e.target.value)}
                          className="w-16 rounded-lg border border-line bg-elevated px-2 py-1 text-ink"
                        />
                      </td>
                      <td className="py-2 px-2">
                        <input
                          type="number"
                          min="1"
                          max="120"
                          disabled={!isAdmin}
                          value={prof.escalation_delay_minutes ?? 3}
                          onChange={(e) => handleProfileField(modeKey, 'escalation_delay_minutes', e.target.value)}
                          className="w-16 rounded-lg border border-line bg-elevated px-2 py-1 text-ink"
                        />
                      </td>
                      <td className="py-2 px-2">
                        <input
                          type="number"
                          min="15"
                          max="3600"
                          disabled={!isAdmin}
                          value={prof.loitering_threshold_seconds ?? 90}
                          onChange={(e) => handleProfileField(modeKey, 'loitering_threshold_seconds', e.target.value)}
                          className="w-20 rounded-lg border border-line bg-elevated px-2 py-1 text-ink"
                        />
                      </td>
                      <td className="py-2 px-2">
                        <input
                          type="number"
                          step="0.05"
                          min="0.4"
                          max="0.99"
                          disabled={!isAdmin}
                          value={prof.fall_min_confidence ?? 0.75}
                          onChange={(e) => handleProfileField(modeKey, 'fall_min_confidence', e.target.value)}
                          className="w-16 rounded-lg border border-line bg-elevated px-2 py-1 text-ink"
                        />
                      </td>
                      <td className="py-2 px-2">
                        <select
                          disabled={!isAdmin}
                          value={prof.notify_min_level || 'YELLOW'}
                          onChange={(e) => handleProfileField(modeKey, 'notify_min_level', e.target.value)}
                          className="rounded-lg border border-line bg-elevated px-2 py-1 text-ink"
                        >
                          <option value="YELLOW">YELLOW</option>
                          <option value="RED">RED</option>
                        </select>
                      </td>
                      <td className="py-2 px-2">
                        <input
                          type="checkbox"
                          disabled={!isAdmin}
                          checked={Boolean(prof.vision_enabled)}
                          onChange={(e) => handleProfileField(modeKey, 'vision_enabled', e.target.checked)}
                        />
                      </td>
                      <td className="py-2 pl-2 pr-5">
                        <input
                          type="checkbox"
                          disabled={!isAdmin}
                          checked={Boolean(prof.tamper_alert_enabled)}
                          onChange={(e) => handleProfileField(modeKey, 'tamper_alert_enabled', e.target.checked)}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {subTab === 'presence' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card className="space-y-4">
            <div className="flex items-center gap-2">
              <MoonStar className="h-4 w-4 text-muted" />
              <h2 className="text-base font-semibold text-ink">Night-Watch Check & Tự động Hiện diện</h2>
            </div>

            <div className="space-y-3 rounded-xl border border-line bg-subtle p-3.5 text-xs">
              <label className="flex items-center gap-2 font-medium text-ink">
                <input
                  type="checkbox"
                  disabled={!isAdmin}
                  checked={presenceAutoSwitch}
                  onChange={(e) => setPresenceAutoSwitch(e.target.checked)}
                />
                <span>Tự chuyển AWAY khi mọi thành viên đều ra ngoài & về HOME khi người đầu tiên về</span>
              </label>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <label className="flex items-center gap-2 font-medium text-ink">
                  <input
                    type="checkbox"
                    disabled={!isAdmin}
                    checked={nightWatchEnabled}
                    onChange={(e) => setNightWatchEnabled(e.target.checked)}
                  />
                  <span>Nhắc Night-Watch nếu vẫn Ở nhà (HOME) lúc:</span>
                </label>
                <input
                  type="time"
                  disabled={!isAdmin}
                  value={nightWatchTime}
                  onChange={(e) => setNightWatchTime(e.target.value)}
                  className="rounded-lg border border-line bg-canvas px-2.5 py-1 text-xs text-ink tabular-nums"
                />
              </div>

              {isAdmin && (
                <Button size="sm" onClick={handleSavePresenceAndNightWatch}>
                  Lưu cấu hình Hiện diện & Night-Watch
                </Button>
              )}
            </div>

            <p className="text-[11px] text-muted leading-relaxed">
              Dùng Token phạm vi <code>mode:write</code> (tạo ở Quản trị) gọi{' '}
              <code>POST /api/hooks/presence</code> với JSON{' '}
              <code>{`{"member_key":"bo","display_name":"Bố","is_home":false}`}</code> từ iPhone Shortcuts / Home Assistant.
            </p>
          </Card>

          <Card className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Users className="h-4 w-4 text-muted" />
                <h2 className="text-base font-semibold text-ink">Trạng thái thành viên ({presences.length})</h2>
              </div>
              <Button size="xs" variant="secondary" onClick={loadPresence}>
                Làm mới
              </Button>
            </div>

            {presences.length === 0 ? (
              <div className="rounded-xl border border-dashed border-line bg-subtle px-4 py-8 text-center text-xs text-muted">
                Chưa có thành viên nào gửi tín hiệu presence qua webhook.
              </div>
            ) : (
              <div className="divide-y divide-line">
                {presences.map((m) => (
                  <div key={m.member_key} className="flex items-center justify-between py-2.5 text-xs">
                    <div>
                      <div className="font-semibold text-ink">{m.display_name}</div>
                      <div className="text-[11px] text-muted tabular-nums">
                        <code>{m.member_key}</code> • {formatDateTimeVN(m.updated_at)}
                      </div>
                    </div>
                    <Badge tone={m.is_home ? 'green' : 'neutral'}>
                      {m.is_home ? 'Ở nhà' : 'Ra ngoài'}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
