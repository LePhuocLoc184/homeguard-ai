import React, { useMemo, useState } from 'react';
import { BookOpen, Search, ShieldAlert, X } from 'lucide-react';
import Modal from './ui/Modal';
import Badge from './ui/Badge';
import { CAMERA_BRANDS } from '../data/cameraBrands';

const COMMON_STEPS = [
  'Đặt IP tĩnh (DHCP Reservation) cho camera trên Router Wi-Fi để không bị nhảy IP khi mất điện.',
  'Với đầu ghi NVR hoặc camera có nhiều kênh, xác định đúng số kênh (kênh 1, 2...; Hikvision NVR D1 → 101).',
  'Chọn phương thức nhẹ nhất: nếu camera có FTP/FTPS (Dahua, Hikvision, KBVision, Reolink), bật FTP đẩy ảnh chuyển động; nếu chỉ có RTSP (Tapo, Imou, Ezviz, Yoosee), chạy rtsp_bridge.py trên máy LAN.',
  'Chỉnh Sub-stream sang codec H.264 (thay vì H.265) để xem trên VLC, Safari iOS và bridge ổn định nhất.',
  'Test mở stream bằng VLC hoặc test nút Test FTP trước khi chuyển sang cấu hình vùng cấm (Zone Studio).',
];

const TROUBLESHOOT_ROWS = [
  ['401 / 403 / Sai mật khẩu', 'Sai Camera Account (Tapo), Safety Code (Imou), Verification Code (Ezviz), hoặc bị khóa 5p do sai quá 5 lần.', 'Kiểm tra tem đáy camera; đổi về FTP pass chỉ chữ+số nếu dùng firmware cũ.'],
  ['Timeout PASV / Không nhận file', 'FTP_PUBLIC_HOST còn để localhost hoặc tường lửa chặn dải cổng 30000-30010.', 'Đặt IP LAN/VPS vào FTP_PUBLIC_HOST trong .env và mở TCP 2121 + 30000-30010.'],
  ['SFTP / SSH handshake', 'Camera đang chọn nhầm SFTP (cổng 22) thay vì FTP (cổng 2121).', 'Chuyển giao thức trên camera về FTP hoặc FTPS Explicit.'],
  ['Ảnh hỏng / Truncated JPEG', 'Wi-Fi yếu, camera rớt gói tin khi đang gửi snapshot.', 'Giảm độ phân giải snapshot hoặc chuyển sang Sub-stream nhẹ hơn.'],
  ['Ezviz báo không mở được RTSP', 'Chưa bật Local RTSP trong cài đặt app Ezviz.', 'Mở app Ezviz → Cài đặt thiết bị → Cài đặt LAN → bật Local RTSP.'],
];

export default function CameraBrandsGuideModal({ open, onClose }) {
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return CAMERA_BRANDS;
    return CAMERA_BRANDS.filter(
      (b) =>
        b.name.toLowerCase().includes(q) ||
        b.subtitle.toLowerCase().includes(q) ||
        b.summary.toLowerCase().includes(q) ||
        b.recommendedBadge.toLowerCase().includes(q)
    );
  }, [query]);

  if (!open) return null;

  return (
    <Modal
      title="Hướng dẫn nhanh 10 hãng Camera & Tiêu chuẩn kết nối"
      subtitle="Tra cứu URL RTSP, FTP/FTPS, lưu ý mật khẩu đặc thù & xử lý lỗi tiếng Việt"
      onClose={onClose}
      maxWidth="max-w-4xl"
    >
      <div className="space-y-5 text-xs">
        {/* Search */}
        <div className="relative">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm hãng camera (VD: Ezviz, Tapo, Hikvision, ESP32...)"
            className="min-h-[42px] w-full rounded-xl border border-line bg-elevated pl-9 pr-9 text-xs text-ink"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="Xóa tìm kiếm"
              className="absolute right-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center text-muted hover:text-ink"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {/* Security & Codec Notices */}
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <div className="rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] p-3 text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047] space-y-1">
            <div className="flex items-center gap-1.5 font-semibold">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span>Không mở RTSP (554) & FTP thường qua Internet</span>
            </div>
            <p className="leading-relaxed">
              Luôn chạy RTSP Bridge trong mạng LAN hoặc dùng <strong>Tailscale / WireGuard VPN</strong> / <strong>FTPS (Explicit TLS)</strong> nếu đẩy ảnh từ xa về Cloud VPS.
            </p>
          </div>
          <div className="rounded-xl border border-line bg-subtle p-3 text-ink space-y-1">
            <div className="flex items-center gap-1.5 font-semibold">
              <BookOpen className="h-4 w-4 shrink-0 text-muted" />
              <span>Mẹo URL-Encoding & Codec H.264</span>
            </div>
            <p className="text-muted leading-relaxed">
              Ký tự đặc biệt (<code>@ : # % / ? &amp;</code>) trong mật khẩu phải mã hóa dạng <code>%40</code>, <code>%23</code>... Wizard ở Bước 2 tự làm việc này. Nên chọn <strong>H.264</strong> cho Sub-stream để tương thích tốt nhất.
            </p>
          </div>
        </div>

        {/* 5 Common Steps */}
        <div className="rounded-xl border border-line bg-subtle p-3.5 space-y-2">
          <h4 className="font-semibold text-ink">Quy trình 5 bước chuẩn cho mọi camera</h4>
          <ol className="list-decimal space-y-1 pl-4 text-muted leading-relaxed">
            {COMMON_STEPS.map((st, idx) => (
              <li key={idx}>{st}</li>
            ))}
          </ol>
        </div>

        {/* 10 Brands Catalog */}
        <div className="space-y-2">
          <h4 className="font-semibold text-ink">Danh mục {filtered.length} hãng / nguồn hỗ trợ</h4>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {filtered.map((b) => (
              <div key={b.id} className="rounded-xl border border-line bg-surface p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <span className="text-sm font-semibold text-ink">{b.name}</span>
                    <span className="ml-1.5 text-[11px] text-muted">{b.subtitle}</span>
                  </div>
                  <Badge tone={b.recommendedMode === 'ftp' ? 'green' : b.recommendedMode === 'http' ? 'indigo' : 'neutral'}>
                    {b.recommendedBadge}
                  </Badge>
                </div>
                <p className="text-[11px] text-muted">{b.summary}</p>
                {b.mainPath && (
                  <div className="rounded-lg border border-line bg-subtle px-2.5 py-1.5 text-[11px] space-y-0.5 tabular-nums">
                    <div>
                      <span className="text-muted">Main: </span>
                      <code className="break-all text-ink">{b.mainPath(1)}</code>
                    </div>
                    <div>
                      <span className="text-muted">Sub: </span>
                      <code className="break-all text-ink">{b.subPath(1)}</code>
                    </div>
                  </div>
                )}
                {b.ftpSteps && (
                  <p className="text-[11px] text-secondary">
                    <strong>FTP:</strong> {b.ftpSteps}
                  </p>
                )}
                <p className="text-[11px] text-[#854D0E] dark:text-[#FDE047]">{b.passwordWarning}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Troubleshooting Table */}
        <div className="space-y-2">
          <h4 className="font-semibold text-ink">Bảng xử lý sự cố tiếng Việt</h4>
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-line bg-subtle font-semibold text-ink">
                <tr>
                  <th className="py-2 px-3">Lỗi gặp phải</th>
                  <th className="py-2 px-3">Nguyên nhân</th>
                  <th className="py-2 px-3">Cách khắc phục</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {TROUBLESHOOT_ROWS.map(([err, cause, fix], i) => (
                  <tr key={i} className="bg-surface">
                    <td className="py-2 px-3 font-semibold text-ink">{err}</td>
                    <td className="py-2 px-3 text-muted">{cause}</td>
                    <td className="py-2 px-3 text-ink">{fix}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </Modal>
  );
}
