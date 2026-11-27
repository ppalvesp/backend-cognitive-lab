"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

export type CodeFontScale = "sm" | "md" | "lg";

const STORAGE_KEY = "bcl_reading_comfort_v1";

const FONT_PX: Record<CodeFontScale, string> = {
  sm: "13px",
  md: "14.5px",
  lg: "16px",
};

interface ReadingComfortContextValue {
  codeFontScale: CodeFontScale;
  setCodeFontScale: (scale: CodeFontScale) => void;
  warmNight: boolean;
  toggleWarmNight: () => void;
}

const ReadingComfortContext = createContext<ReadingComfortContextValue>({
  codeFontScale: "md",
  setCodeFontScale: () => {},
  warmNight: false,
  toggleWarmNight: () => {},
});

export function ReadingComfortProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [codeFontScale, setCodeFontScaleState] = useState<CodeFontScale>("md");
  const [warmNight, setWarmNight] = useState(false);

  const applyToDom = useCallback((scale: CodeFontScale, warm: boolean) => {
    if (typeof document === "undefined") return;
    const root = document.documentElement;
    root.style.setProperty("--code-font-size", FONT_PX[scale]);
    if (warm) {
      root.setAttribute("data-theme", "warm-dark");
    } else {
      root.removeAttribute("data-theme");
    }
  }, []);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as {
          codeFontScale?: CodeFontScale;
          warmNight?: boolean;
        };
        const scale: CodeFontScale =
          parsed.codeFontScale === "sm" ||
          parsed.codeFontScale === "md" ||
          parsed.codeFontScale === "lg"
            ? parsed.codeFontScale
            : "md";
        const warm = Boolean(parsed.warmNight);
        setCodeFontScaleState(scale);
        setWarmNight(warm);
        applyToDom(scale, warm);
        return;
      }
    } catch {
      // ignore storage errors
    }
    applyToDom("md", false);
  }, [applyToDom]);

  const persist = useCallback((scale: CodeFontScale, warm: boolean) => {
    try {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ codeFontScale: scale, warmNight: warm })
      );
    } catch {
      // ignore
    }
  }, []);

  const setCodeFontScale = useCallback(
    (scale: CodeFontScale) => {
      setCodeFontScaleState(scale);
      applyToDom(scale, warmNight);
      persist(scale, warmNight);
    },
    [applyToDom, persist, warmNight]
  );

  const toggleWarmNight = useCallback(() => {
    setWarmNight((prev) => {
      const next = !prev;
      applyToDom(codeFontScale, next);
      persist(codeFontScale, next);
      return next;
    });
  }, [applyToDom, codeFontScale, persist]);

  const value = useMemo(
    () => ({
      codeFontScale,
      setCodeFontScale,
      warmNight,
      toggleWarmNight,
    }),
    [codeFontScale, setCodeFontScale, warmNight, toggleWarmNight]
  );

  return (
    <ReadingComfortContext.Provider value={value}>
      {children}
    </ReadingComfortContext.Provider>
  );
}

export function useReadingComfort(): ReadingComfortContextValue {
  return useContext(ReadingComfortContext);
}
