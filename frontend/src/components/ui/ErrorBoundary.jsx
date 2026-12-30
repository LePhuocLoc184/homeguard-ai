import React from 'react';
import { AlertTriangle, Home, RotateCw } from 'lucide-react';
import Card from './Card';
import Button from './Button';

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error: error || new Error('Lỗi hiển thị trang.') };
  }

  componentDidCatch(error, info) {
    if (typeof console !== 'undefined' && console.error) {
      console.error('[HomeGuard ErrorBoundary]', error, info);
    }
  }

  componentDidUpdate(prevProps) {
    if (this.props.resetKey !== prevProps.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render() {
    if (!this.state.error) {
      return this.props.children;
    }

    const message =
      this.state.error?.message || String(this.state.error || 'Lỗi không xác định');

    return (
      <Card elevated className="mx-auto my-6 max-w-xl space-y-4 border border-[var(--status-danger-border)]">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--status-danger-soft)] text-[var(--status-danger)]">
            <AlertTriangle className="h-5 w-5" />
          </div>
          <div className="min-w-0 space-y-1">
            <h2 className="text-base font-semibold text-ink">
              Không thể hiển thị mục này
            </h2>
            <p className="text-xs leading-relaxed text-muted">
              Đã xảy ra lỗi giao diện cục bộ. Thanh điều hướng vẫn hoạt động bình thường — bạn có thể thử tải lại mục này hoặc quay về Trang chủ.
            </p>
          </div>
        </div>

        <pre className="overflow-x-auto rounded-xl border border-line bg-subtle px-3 py-2 font-mono text-[11px] text-secondary">
          {message}
        </pre>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="primary"
            onClick={() => this.setState({ error: null })}
          >
            <RotateCw className="h-3.5 w-3.5" />
            <span>Thử lại</span>
          </Button>
          {this.props.onGoHome && (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                this.setState({ error: null });
                this.props.onGoHome();
              }}
            >
              <Home className="h-3.5 w-3.5" />
              <span>Về Trang chủ</span>
            </Button>
          )}
        </div>
      </Card>
    );
  }
}
