"use client";

import { Sprout } from "lucide-react";
import { useAuth } from "@/lib/auth-context";

export function HomeOnboardingButton() {
  const { openOnboarding } = useAuth();
  return (
    <button
      type="button"
      onClick={openOnboarding}
      data-testid="home-zero-start-btn"
      className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-lg shadow-accent-strong/20 transition-colors hover:bg-indigo-500"
    >
      <Sprout className="h-4 w-4" />
      Nunca programei — começar do zero
    </button>
  );
}
