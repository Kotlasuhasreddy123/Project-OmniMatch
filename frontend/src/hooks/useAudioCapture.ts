'use client';

/**
 * useAudioCapture — consent-gated ambient audio recording hook.
 *
 * SECURITY (REQ-01): getUserMedia() is NEVER called unless consentGranted is true.
 * The hook enforces this at the code level — not just UI level.
 */

import { useCallback, useEffect, useRef, useState } from "react";

export type RecordingState = "idle" | "requesting" | "recording" | "processing" | "error";
// Leave a small margin below the backend's five-minute decoded-audio limit.
export const RECORDING_LIMIT_MS = 295_000;

interface UseAudioCaptureOptions {
  /** Must be true before any microphone access is attempted. */
  consentGranted: boolean;
  /** Called when a recording chunk is ready. */
  onChunkReady?: (blob: Blob) => void;
  /** Called when recording stops with the complete audio blob. */
  onRecordingComplete?: (blob: Blob) => void;
}

interface UseAudioCaptureReturn {
  recordingState: RecordingState;
  startRecording: () => Promise<void>;
  stopRecording: () => void;
  error: string | null;
}

export function useAudioCapture({
  consentGranted,
  onChunkReady,
  onRecordingComplete,
}: UseAudioCaptureOptions): UseAudioCaptureReturn {
  const [recordingState, setRecordingState] = useState<RecordingState>("idle");
  const [error, setError] = useState<string | null>(null);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const consentRef = useRef(consentGranted);
  const requestRef = useRef(0);
  const pendingRef = useRef(false);
  const discardRef = useRef(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  consentRef.current = consentGranted;

  useEffect(() => {
    if (consentGranted) return;
    requestRef.current += 1;
    if (timerRef.current !== null) clearTimeout(timerRef.current);
    timerRef.current = null;
    pendingRef.current = false;
    discardRef.current = true;
    chunksRef.current = [];
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== "inactive") recorder.stop();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setRecordingState("idle");
  }, [consentGranted]);

  // Clean up stream on unmount
  useEffect(() => {
    return () => {
      consentRef.current = false;
      requestRef.current += 1;
      if (timerRef.current !== null) clearTimeout(timerRef.current);
      timerRef.current = null;
      discardRef.current = true;
      chunksRef.current = [];
      if (mediaRecorderRef.current?.state !== "inactive") mediaRecorderRef.current?.stop();
      streamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  const startRecording = useCallback(async () => {
    // HARD GUARD (REQ-01): refuse to access microphone without consent
    if (!consentRef.current) {
      setError(
        "Patient consent is required before audio recording can begin. " +
          "Please enable the consent toggle first."
      );
      return;
    }
    if (pendingRef.current || streamRef.current) return;

    setError(null);
    chunksRef.current = [];
    discardRef.current = false;
    const requestId = ++requestRef.current;
    pendingRef.current = true;
    setRecordingState("requesting");

    try {
      if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
        throw new Error("This browser cannot record audio. Use a written visit note or another browser.");
      }
      // These containers are also accepted by the backend audio endpoint.
      const mimeType = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus", "audio/ogg"]
        .find((type) => MediaRecorder.isTypeSupported(type));
      if (!mimeType) {
        throw new Error("This browser does not support a compatible recording format. Use a written visit note or another browser.");
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          sampleRate: 16000,
        },
      });

      if (!consentRef.current || requestId !== requestRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }

      streamRef.current = stream;

      const recorder = new MediaRecorder(stream, { mimeType });
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (e) => {
        if (requestId === requestRef.current && !discardRef.current && consentRef.current && e.data.size > 0) {
          chunksRef.current.push(e.data);
          onChunkReady?.(e.data);
        }
      };

      recorder.onstop = () => {
        if (requestId === requestRef.current && timerRef.current !== null) {
          clearTimeout(timerRef.current);
          timerRef.current = null;
        }
        // Release microphone access before invoking application callbacks.
        stream.getTracks().forEach((t) => t.stop());
        if (streamRef.current === stream) streamRef.current = null;
        if (requestId === requestRef.current) {
          const fullBlob = new Blob(chunksRef.current, { type: mimeType });
          chunksRef.current = [];
          setRecordingState("idle");
          if (!discardRef.current && consentRef.current) onRecordingComplete?.(fullBlob);
        }
      };

      recorder.start(3000); // emit chunk every 3 seconds
      setRecordingState("recording");
      timerRef.current = setTimeout(() => {
        if (requestId === requestRef.current && recorder.state === "recording") {
          recorder.stop();
          setRecordingState("processing");
        }
      }, RECORDING_LIMIT_MS);
    } catch (err) {
      if (requestId !== requestRef.current) return;
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      const msg =
        err instanceof Error ? err.message : "Microphone access denied.";
      setError(msg);
      setRecordingState("error");
    } finally {
      if (requestId === requestRef.current) pendingRef.current = false;
    }
  }, [onChunkReady, onRecordingComplete]);

  const stopRecording = useCallback(() => {
    if (
      mediaRecorderRef.current &&
      mediaRecorderRef.current.state !== "inactive"
    ) {
      if (timerRef.current !== null) clearTimeout(timerRef.current);
      timerRef.current = null;
      mediaRecorderRef.current.stop();
      setRecordingState("processing");
    }
  }, []);

  return { recordingState, startRecording, stopRecording, error };
}
