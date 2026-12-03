// 导播剪辑组件场景测试
// 场景：
// 1. 初始 status=none → 显示「生成导播剪辑」按钮
// 2. 点击按钮 → POST 创建任务 → 轮询到 success → 渲染 <video>（src 指向鉴权视频流）
// 3. status=failed → 显示错误信息 + 可重试按钮
// 4. status=success 直接渲染 <video>
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BroadcastClip } from "./BroadcastClip";

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: (query: string) => ({
    matches: false, media: query, onchange: null,
    addListener: () => {}, removeListener: () => {},
    addEventListener: () => {}, removeEventListener: () => {}, dispatchEvent: () => false,
  }),
});

const mockGet = vi.fn();
const mockPost = vi.fn();
vi.mock("../api/client", () => ({
  apiGet: (...args: unknown[]) => mockGet(...args),
  apiPost: (...args: unknown[]) => mockPost(...args),
}));

describe("BroadcastClip", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
  });

  it("场景1：status=none 显示生成按钮", async () => {
    mockGet.mockResolvedValue({ status: "none" });
    render(<BroadcastClip matchId={42} />);
    await waitFor(() => expect(screen.getByText("生成导播剪辑")).toBeTruthy());
  });

  it("场景2：点击生成 → 轮询 success → 渲染视频", async () => {
    mockGet.mockResolvedValueOnce({ status: "none" });
    mockPost.mockResolvedValue({ task_id: 7, status: "pending" });
    const user = userEvent.setup();
    render(<BroadcastClip matchId={42} pollMs={10} />);
    await waitFor(() => screen.getByText("生成导播剪辑"));
    await user.click(screen.getByText("生成导播剪辑"));
    // 第二次 GET = 任务进行中，第三次 = success
    mockGet.mockResolvedValueOnce({ status: "running" });
    mockGet.mockResolvedValueOnce({
      status: "success",
      video: "42_broadcast.mp4",
    });
    await waitFor(
      () => {
        const v = screen.getByTestId("broadcast-video") as HTMLVideoElement;
        expect(v.src).toContain("/api/matches/42/broadcast/video");
      },
      { timeout: 3000 },
    );
    expect(mockPost).toHaveBeenCalledWith("/api/matches/42/broadcast");
  });

  it("场景3：failed 显示错误与重试", async () => {
    mockGet.mockResolvedValue({ status: "failed", error: "demo 文件缺失：先下载" });
    render(<BroadcastClip matchId={42} />);
    await waitFor(() => expect(screen.getByText(/demo 文件缺失/)).toBeTruthy());
    expect(screen.getByRole("button", { name: /重 试|重试/ })).toBeTruthy();
  });

  it("场景4：success 直接渲染视频", async () => {
    mockGet.mockResolvedValue({ status: "success", video: "42_broadcast.mp4" });
    render(<BroadcastClip matchId={42} />);
    await waitFor(() => {
      const v = screen.getByTestId("broadcast-video") as HTMLVideoElement;
      expect(v.src).toContain("/api/matches/42/broadcast/video");
    });
  });
});
