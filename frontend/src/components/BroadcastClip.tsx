// 导播剪辑：精选回合 mp4 生成与播放
// 状态机：none →(生成按钮)→ pending/running(轮询) → success(<video>) / failed(错误+重试)
import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Button, Space, Spin, Typography } from "antd";
import { apiGet, apiPost } from "../api/client";

interface BroadcastStatus {
  status: "none" | "pending" | "running" | "success" | "failed" | string;
  error?: string | null;
  video?: string | null;
}

export function BroadcastClip({ matchId, pollMs = 2000 }: { matchId: number; pollMs?: number }) {
  const [st, setSt] = useState<BroadcastStatus | null>(null);
  const [creating, setCreating] = useState(false);
  const timer = useRef<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      setSt(await apiGet<BroadcastStatus>(`/api/matches/${matchId}/broadcast`));
    } catch {
      setSt({ status: "none" });
    }
  }, [matchId]);

  useEffect(() => {
    void refresh();
    return () => {
      if (timer.current) window.clearInterval(timer.current);
    };
  }, [refresh]);

  // 轮询：任务进行中每 pollMs 拉一次状态
  useEffect(() => {
    if (st?.status === "pending" || st?.status === "running") {
      timer.current = window.setInterval(() => void refresh(), pollMs);
      return () => {
        if (timer.current) window.clearInterval(timer.current);
      };
    }
    return undefined;
  }, [st?.status, pollMs, refresh]);

  const create = async () => {
    setCreating(true);
    try {
      await apiPost(`/api/matches/${matchId}/broadcast`);
      setSt({ status: "pending" });
    } catch (e) {
      setSt({ status: "failed", error: e instanceof Error ? e.message : String(e) });
    } finally {
      setCreating(false);
    }
  };

  if (st === null) return <Spin />;
  const videoSrc = `${import.meta.env.BASE_URL}api/matches/${matchId}/broadcast/video`.replace("//api", "/api");

  if (st.status === "success") {
    return (
      <div>
        <video
          data-testid="broadcast-video"
          src={videoSrc}
          controls
          style={{ width: "100%", maxHeight: 480 }}
        />
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          精选 ≤4 个关键回合（高光/转折点），约 2.5 倍速集锦
        </Typography.Text>
      </div>
    );
  }
  if (st.status === "failed") {
    return (
      <div>
        <Alert type="error" message="导播剪辑失败" description={st.error || "未知错误"} />
        <Space style={{ marginTop: 12 }}>
          <Button onClick={() => void create()}>重试</Button>
        </Space>
      </div>
    );
  }
  if (st.status === "pending" || st.status === "running") {
    return (
      <div style={{ textAlign: "center", padding: 24 }}>
        <Spin tip="正在渲染关键回合（CPU 密集，约 1-3 分钟）...">
          <div style={{ minHeight: 60 }} />
        </Spin>
      </div>
    );
  }
  // none
  return (
    <div style={{ textAlign: "center", padding: 16 }}>
      <Button type="primary" loading={creating} onClick={() => void create()}>
        生成导播剪辑
      </Button>
      <div style={{ marginTop: 8 }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          自动挑 3-5 个关键回合合成赛事播报风格 mp4（约 2-3 分钟）
        </Typography.Text>
      </div>
    </div>
  );
}
