/**
 * useAudioCapture hook tests — consent-gated microphone access (REQ-01).
 * Critical: getUserMedia must NEVER be called when consentGranted=false.
 */

import { renderHook, act } from "@testing-library/react";
import "@testing-library/jest-dom";
import { RECORDING_LIMIT_MS, useAudioCapture } from "@/hooks/useAudioCapture";

const mockGetUserMedia = jest.fn();
const mockMediaRecorder = {
  start: jest.fn(),
  stop: jest.fn(),
  state: "inactive",
  ondataavailable: null as any,
  onstop: null as any,
};

beforeAll(() => {
  Object.defineProperty(global.navigator, "mediaDevices", {
    writable: true,
    value: { getUserMedia: mockGetUserMedia },
  });
  (global as any).MediaRecorder = jest.fn().mockImplementation(() => mockMediaRecorder);
  (global as any).MediaRecorder.isTypeSupported = jest.fn().mockReturnValue(true);
});

beforeEach(() => {
  jest.clearAllMocks();
  (global as any).MediaRecorder.isTypeSupported.mockReturnValue(true);
  mockMediaRecorder.state = "inactive";
  mockMediaRecorder.onstop = null;
  mockMediaRecorder.ondataavailable = null;
});

describe("useAudioCapture — consent gate (REQ-01)", () => {
  it("NEVER calls getUserMedia when consentGranted=false", async () => {
    const { result } = renderHook(() =>
      useAudioCapture({ consentGranted: false })
    );
    await act(async () => { await result.current.startRecording(); });
    expect(mockGetUserMedia).not.toHaveBeenCalled();
    expect(result.current.error).toBeTruthy();
    expect(result.current.error).toMatch(/consent/i);
  });

  it("calls getUserMedia when consentGranted=true", async () => {
    const mockStream = {
      getTracks: jest.fn().mockReturnValue([{ stop: jest.fn() }]),
    };
    mockGetUserMedia.mockResolvedValueOnce(mockStream);

    const { result } = renderHook(() =>
      useAudioCapture({ consentGranted: true })
    );
    await act(async () => { await result.current.startRecording(); });
    expect(mockGetUserMedia).toHaveBeenCalledTimes(1);
  });

  it("starts in idle state", () => {
    const { result } = renderHook(() =>
      useAudioCapture({ consentGranted: false })
    );
    expect(result.current.recordingState).toBe("idle");
    expect(result.current.error).toBeNull();
  });

  it("sets error state when getUserMedia denied", async () => {
    mockGetUserMedia.mockRejectedValueOnce(new Error("Permission denied"));
    const { result } = renderHook(() =>
      useAudioCapture({ consentGranted: true })
    );
    await act(async () => { await result.current.startRecording(); });
    expect(result.current.recordingState).toBe("error");
    expect(result.current.error).toMatch(/Permission denied/i);
  });

  it("stops and discards an active recording when consent is withdrawn", async () => {
    const stopTrack = jest.fn();
    const complete = jest.fn();
    mockGetUserMedia.mockResolvedValueOnce({ getTracks: () => [{ stop: stopTrack }] });
    const { result, rerender } = renderHook(({ consent }) =>
      useAudioCapture({ consentGranted: consent, onRecordingComplete: complete }),
      { initialProps: { consent: true } });
    await act(async () => { await result.current.startRecording(); });
    mockMediaRecorder.state = "recording";
    rerender({ consent: false });
    expect(mockMediaRecorder.stop).toHaveBeenCalled();
    expect(stopTrack).toHaveBeenCalled();
    act(() => { mockMediaRecorder.onstop?.(); });
    expect(complete).not.toHaveBeenCalled();
  });

  it("releases a delayed microphone grant after consent is withdrawn", async () => {
    let resolveStream!: (value: unknown) => void;
    const stopTrack = jest.fn();
    mockGetUserMedia.mockReturnValueOnce(new Promise(resolve => { resolveStream = resolve; }));
    const { result, rerender } = renderHook(({ consent }) => useAudioCapture({ consentGranted: consent }),
      { initialProps: { consent: true } });
    let request!: Promise<void>;
    act(() => { request = result.current.startRecording(); });
    rerender({ consent: false });
    await act(async () => { resolveStream({ getTracks: () => [{ stop: stopTrack }] }); await request; });
    expect(stopTrack).toHaveBeenCalled();
    expect(mockMediaRecorder.start).not.toHaveBeenCalled();
    expect(result.current.recordingState).toBe("idle");
  });

  it("ignores a delayed stop from an earlier recording after consent returns", async () => {
    const complete = jest.fn();
    mockGetUserMedia.mockResolvedValue({ getTracks: () => [{ stop: jest.fn() }] });
    const { result, rerender } = renderHook(({ consent }) =>
      useAudioCapture({ consentGranted: consent, onRecordingComplete: complete }),
      { initialProps: { consent: true } });
    await act(async () => { await result.current.startRecording(); });
    const oldStop = mockMediaRecorder.onstop;
    mockMediaRecorder.state = "recording";
    rerender({ consent: false });
    mockMediaRecorder.state = "inactive";
    rerender({ consent: true });
    await act(async () => { await result.current.startRecording(); });
    act(() => { oldStop?.(); });
    expect(complete).not.toHaveBeenCalled();
    expect(result.current.recordingState).toBe("recording");
  });

  it("stops an active recording before the five-minute server limit", async () => {
    jest.useFakeTimers();
    try {
      mockGetUserMedia.mockResolvedValueOnce({ getTracks: () => [{ stop: jest.fn() }] });
      const { result } = renderHook(() => useAudioCapture({ consentGranted: true }));
      await act(async () => { await result.current.startRecording(); });
      mockMediaRecorder.state = "recording";
      act(() => { jest.advanceTimersByTime(RECORDING_LIMIT_MS); });
      expect(mockMediaRecorder.stop).toHaveBeenCalledTimes(1);
      expect(result.current.recordingState).toBe("processing");
    } finally {
      jest.useRealTimers();
    }
  });

  it("uses a supported MP4 format when WebM is unavailable", async () => {
    const stream = { getTracks: () => [{ stop: jest.fn() }] };
    mockGetUserMedia.mockResolvedValueOnce(stream);
    (global as any).MediaRecorder.isTypeSupported.mockImplementation((type: string) => type === 'audio/mp4');
    const { result } = renderHook(() => useAudioCapture({ consentGranted: true }));
    await act(async () => { await result.current.startRecording(); });
    expect((global as any).MediaRecorder).toHaveBeenCalledWith(stream, { mimeType: 'audio/mp4' });
    expect(result.current.recordingState).toBe('recording');
  });

  it("explains unsupported formats without opening the microphone", async () => {
    (global as any).MediaRecorder.isTypeSupported.mockReturnValue(false);
    const { result } = renderHook(() => useAudioCapture({ consentGranted: true }));
    await act(async () => { await result.current.startRecording(); });
    expect(mockGetUserMedia).not.toHaveBeenCalled();
    expect(result.current.error).toMatch(/written visit note or another browser/i);
  });
});
