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
  resetCurrentUserProfile,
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
  resetProfile: () => Promise<UserProfile>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [token, setToken] = useState<string | null>("local-single-user");
  const [isLoading, setIsLoading] = useState(true);
  const [isOnboardingOpen, setIsOnboardingOpen] = useState(false);

  const persistSession = useCallback(
    (nextToken: string, nextUser: UserProfile) => {
      setToken(nextToken || "local-single-user");
      setUser(nextUser);
      try {
        const payload: StoredAuthSession = {
          token: nextToken || "local-single-user",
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
    // In personal single-user mode, reload the local profile directly
    setToken("local-single-user");
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore
    }
  }, []);

  useEffect(() => {
    let active = true;
    // Automatically load the single local user profile from /api/v1/auth/me (no login required)
    fetchCurrentUser("")
      .then((localUser) => {
        if (!active) return;
        persistSession("local-single-user", localUser);
      })
      .catch(() => {
        // Offline fallback from cached local profile if available
        try {
          const raw = window.localStorage.getItem(STORAGE_KEY);
          if (raw) {
            const parsed = JSON.parse(raw) as StoredAuthSession;
            if (active && parsed.user) setUser(parsed.user);
          }
        } catch {
          // ignore
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [persistSession]);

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
    async (experienceLevel: ExperienceLevel = "zero"): Promise<string> => {
      const localUser = await fetchCurrentUser("");
      if (localUser.experience_level !== experienceLevel) {
        const updated = await updateOnboardingLevel({
          token: "",
          experienceLevel,
        });
        persistSession("local-single-user", updated.user);
      } else {
        persistSession("local-single-user", localUser);
      }
      return "local-single-user";
    },
    [persistSession]
  );

  const configureExperienceLevel = useCallback(
    async (level: ExperienceLevel): Promise<UserOnboardingResponse> => {
      const updated = await updateOnboardingLevel({
        token: "",
        experienceLevel: level,
      });
      persistSession("local-single-user", updated.user);
      return updated;
    },
    [persistSession]
  );

  const resetProfile = useCallback(async (): Promise<UserProfile> => {
    const resetUser = await resetCurrentUserProfile(token);
    try {
      window.localStorage.removeItem("bcl_last_study_v1");
    } catch {
      // Ignore storage errors
    }
    persistSession("local-single-user", resetUser);
    return resetUser;
  }, [persistSession, token]);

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
      resetProfile,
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
      resetProfile,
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
