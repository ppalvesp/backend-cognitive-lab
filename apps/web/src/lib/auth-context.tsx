"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  fetchCurrentUser,
  loginLearner,
  registerLearner,
  updateOnboardingLevel,
} from "@/lib/api";
import type {
  ExperienceLevel,
  UserOnboardingResponse,
  UserProfile,
} from "@/lib/types";

const STORAGE_KEY = "backend_cognitive_lab_auth_v1";

interface StoredAuthSession {
  token: string;
  user: UserProfile;
}

interface AuthContextValue {
  user: UserProfile | null;
  token: string | null;
  isLoading: boolean;
  isOnboardingOpen: boolean;
  openOnboarding: () => void;
  closeOnboarding: () => void;
  login: (email: string, password: string) => Promise<void>;
  register: (
    name: string,
    email: string,
    password: string,
    experienceLevel?: ExperienceLevel
  ) => Promise<void>;
  quickStartSession: (experienceLevel?: ExperienceLevel) => Promise<string>;
  configureExperienceLevel: (
    level: ExperienceLevel
  ) => Promise<UserOnboardingResponse>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isOnboardingOpen, setIsOnboardingOpen] = useState(false);

  const persistSession = useCallback(
    (nextToken: string, nextUser: UserProfile) => {
      setToken(nextToken);
      setUser(nextUser);
      try {
        const payload: StoredAuthSession = {
          token: nextToken,
          user: nextUser,
        };
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
      } catch {
        // Ignore storage quota issues
      }
    },
    []
  );

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore
    }
  }, []);

  useEffect(() => {
    let active = true;
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        setIsLoading(false);
        return;
      }
      const parsed = JSON.parse(raw) as StoredAuthSession;
      if (!parsed.token) {
        setIsLoading(false);
        return;
      }
      setToken(parsed.token);
      setUser(parsed.user);

      fetchCurrentUser(parsed.token)
        .then((verifiedUser) => {
          if (!active) return;
          persistSession(parsed.token, verifiedUser);
        })
        .catch(() => {
          if (!active) return;
          if (typeof navigator !== "undefined" && navigator.onLine) {
            logout();
          }
        })
        .finally(() => {
          if (active) setIsLoading(false);
        });
    } catch {
      setIsLoading(false);
    }
    return () => {
      active = false;
    };
  }, [logout, persistSession]);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await loginLearner({ email, password });
      persistSession(res.access_token, res.user);
    },
    [persistSession]
  );

  const register = useCallback(
    async (
      name: string,
      email: string,
      password: string,
      experienceLevel: ExperienceLevel = "beginner"
    ) => {
      const res = await registerLearner({
        name,
        email,
        password,
        experience_level: experienceLevel,
        onboarding_completed: true,
      });
      persistSession(res.access_token, res.user);
    },
    [persistSession]
  );

  const quickStartSession = useCallback(
    async (experienceLevel: ExperienceLevel = "beginner"): Promise<string> => {
      const stamp = Math.random().toString(36).slice(2, 8);
      const email = `dev_${stamp}@backendlab.dev`;
      const password = `LabSession!${stamp}2026`;
      const res = await registerLearner({
        name:
          experienceLevel === "zero"
            ? `Explorador Ponto Zero (${stamp.toUpperCase()})`
            : `Engenheiro Backend (${stamp.toUpperCase()})`,
        email,
        password,
        experience_level: experienceLevel,
        onboarding_completed: true,
      });
      persistSession(res.access_token, res.user);
      return res.access_token;
    },
    [persistSession]
  );

  const configureExperienceLevel = useCallback(
    async (level: ExperienceLevel): Promise<UserOnboardingResponse> => {
      const activeToken = token ?? (await quickStartSession(level));
      const updated = await updateOnboardingLevel({
        token: activeToken,
        experienceLevel: level,
      });
      persistSession(activeToken, updated.user);
      return updated;
    },
    [token, quickStartSession, persistSession]
  );

  const openOnboarding = useCallback(() => setIsOnboardingOpen(true), []);
  const closeOnboarding = useCallback(() => setIsOnboardingOpen(false), []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      isLoading,
      isOnboardingOpen,
      openOnboarding,
      closeOnboarding,
      login,
      register,
      quickStartSession,
      configureExperienceLevel,
      logout,
    }),
    [
      user,
      token,
      isLoading,
      isOnboardingOpen,
      openOnboarding,
      closeOnboarding,
      login,
      register,
      quickStartSession,
      configureExperienceLevel,
      logout,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
