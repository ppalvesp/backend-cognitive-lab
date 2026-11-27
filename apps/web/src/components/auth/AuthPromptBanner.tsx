"use client";

export function AuthPromptBanner({ contextLabel: _contextLabel }: { contextLabel: string }) {
  // Single-user local mode: no authentication prompt required
  void _contextLabel;
  return null;
}
