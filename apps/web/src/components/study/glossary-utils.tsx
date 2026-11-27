"use client";

import type { ConceptGlossaryItem } from "@/lib/types";

export interface GlossaryColorTheme {
  stroke: string;
  badgeBg: string;
  badgeBorder: string;
  badgeText: string;
  tokenBg: string;
  tokenBorder: string;
  tokenText: string;
}

export const GLOSSARY_PALETTE: GlossaryColorTheme[] = [
  {
    stroke: "#FBBF24", // amber-400
    badgeBg: "rgba(251, 191, 36, 0.12)",
    badgeBorder: "rgba(251, 191, 36, 0.40)",
    badgeText: "#FDE68A",
    tokenBg: "rgba(251, 191, 36, 0.16)",
    tokenBorder: "rgba(251, 191, 36, 0.65)",
    tokenText: "#FEF3C7",
  },
  {
    stroke: "#FB7185", // rose-400
    badgeBg: "rgba(251, 113, 133, 0.12)",
    badgeBorder: "rgba(251, 113, 133, 0.40)",
    badgeText: "#FECDD3",
    tokenBg: "rgba(251, 113, 133, 0.16)",
    tokenBorder: "rgba(251, 113, 133, 0.65)",
    tokenText: "#FFE4E6",
  },
  {
    stroke: "#F472B6", // pink-400
    badgeBg: "rgba(244, 114, 182, 0.12)",
    badgeBorder: "rgba(244, 114, 182, 0.40)",
    badgeText: "#FBCFE8",
    tokenBg: "rgba(244, 114, 182, 0.16)",
    tokenBorder: "rgba(244, 114, 182, 0.65)",
    tokenText: "#FCE7F3",
  },
  {
    stroke: "#38BDF8", // sky-400
    badgeBg: "rgba(56, 189, 248, 0.12)",
    badgeBorder: "rgba(56, 189, 248, 0.40)",
    badgeText: "#BAE6FD",
    tokenBg: "rgba(56, 189, 248, 0.16)",
    tokenBorder: "rgba(56, 189, 248, 0.65)",
    tokenText: "#E0F2FE",
  },
  {
    stroke: "#34D399", // emerald-400
    badgeBg: "rgba(52, 211, 153, 0.12)",
    badgeBorder: "rgba(52, 211, 153, 0.40)",
    badgeText: "#A7F3D0",
    tokenBg: "rgba(52, 211, 153, 0.16)",
    tokenBorder: "rgba(52, 211, 153, 0.65)",
    tokenText: "#D1FAE5",
  },
  {
    stroke: "#A78BFA", // violet-400
    badgeBg: "rgba(167, 139, 250, 0.12)",
    badgeBorder: "rgba(167, 139, 250, 0.40)",
    badgeText: "#DDD6FE",
    tokenBg: "rgba(167, 139, 250, 0.16)",
    tokenBorder: "rgba(167, 139, 250, 0.65)",
    tokenText: "#EDE9FE",
  },
  {
    stroke: "#FB923C", // orange-400
    badgeBg: "rgba(251, 146, 60, 0.12)",
    badgeBorder: "rgba(251, 146, 60, 0.40)",
    badgeText: "#FED7AA",
    tokenBg: "rgba(251, 146, 60, 0.16)",
    tokenBorder: "rgba(251, 146, 60, 0.65)",
    tokenText: "#FFEDD5",
  },
  {
    stroke: "#2DD4BF", // teal-400
    badgeBg: "rgba(45, 212, 191, 0.12)",
    badgeBorder: "rgba(45, 212, 191, 0.40)",
    badgeText: "#99F6E4",
    tokenBg: "rgba(45, 212, 191, 0.16)",
    tokenBorder: "rgba(45, 212, 191, 0.65)",
    tokenText: "#CCFBF1",
  },
];

export function getGlossaryColor(index: number): GlossaryColorTheme {
  return GLOSSARY_PALETTE[index % GLOSSARY_PALETTE.length];
}

export interface TokenMatch {
  start: number;
  end: number;
  item: ConceptGlossaryItem;
  colorIndex: number;
}

export interface IndexedGlossaryItem {
  item: ConceptGlossaryItem;
  colorIndex: number;
}

/**
 * Splits glossary items into left vs right rails based on whether each
 * item's primary token appears in the left half or right half of the code.
 */
export function partitionGlossaryByCodeHalf(
  code: string,
  items: ConceptGlossaryItem[]
): { left: IndexedGlossaryItem[]; right: IndexedGlossaryItem[] } {
  const lines = code.split("\n");
  const maxLen = Math.max(
    1,
    ...lines.map((l) => l.trimEnd().length)
  );
  const midpoint = maxLen / 2;
  const byLine = computePrimaryTokenMatches(lines, items);

  const sideByTerm = new Map<string, "left" | "right">();
  byLine.forEach((matches) => {
    for (const m of matches) {
      const tokenCenter = (m.start + m.end) / 2;
      sideByTerm.set(m.item.term, tokenCenter < midpoint ? "left" : "right");
    }
  });

  const left: IndexedGlossaryItem[] = [];
  const right: IndexedGlossaryItem[] = [];

  items.forEach((item, colorIndex) => {
    const side = sideByTerm.get(item.term);
    if (side === "left") {
      left.push({ item, colorIndex });
    } else if (side === "right") {
      right.push({ item, colorIndex });
    } else {
      // Unmatched fallback: balance on the shorter rail
      if (left.length <= right.length) {
        left.push({ item, colorIndex });
      } else {
        right.push({ item, colorIndex });
      }
    }
  });

  return { left, right };
}

/**
 * Finds the first non-overlapping occurrence of each glossary item across the
 * full code block, returning a per-line map of token ranges so each card
 * connects cleanly to its primary appearance in the code.
 */
export function computePrimaryTokenMatches(
  lines: string[],
  items: ConceptGlossaryItem[]
): Map<number, TokenMatch[]> {
  const byLine = new Map<number, TokenMatch[]>();
  const matchedTerms = new Set<string>();

  items.forEach((item, colorIndex) => {
    const needle = (item.match ?? item.term).trim();
    if (!needle) return;
    const needleLower = needle.toLowerCase();

    for (let lineIdx = 0; lineIdx < lines.length; lineIdx++) {
      if (matchedTerms.has(item.term)) break;
      const lineLower = lines[lineIdx].toLowerCase();
      let searchFrom = 0;

      while (searchFrom < lineLower.length) {
        const idx = lineLower.indexOf(needleLower, searchFrom);
        if (idx === -1) break;
        const end = idx + needle.length;
        const existing = byLine.get(lineIdx) ?? [];
        const overlaps = existing.some(
          (m) => !(end <= m.start || idx >= m.end)
        );
        if (!overlaps) {
          existing.push({ start: idx, end, item, colorIndex });
          existing.sort((a, b) => a.start - b.start);
          byLine.set(lineIdx, existing);
          matchedTerms.add(item.term);
          break;
        }
        searchFrom = idx + 1;
      }
    }
  });

  return byLine;
}

export function renderCodeLineWithGlossaryTokens({
  line,
  matches,
  focusedTerm,
  onSelectTerm,
  onHoverTerm,
}: {
  line: string;
  matches: TokenMatch[];
  focusedTerm?: string | null;
  onSelectTerm?: (item: ConceptGlossaryItem) => void;
  onHoverTerm?: (term: string | null) => void;
}): React.ReactNode {
  if (!line) return " ";
  if (matches.length === 0) return line;

  const nodes: React.ReactNode[] = [];
  let cursor = 0;

  for (const m of matches) {
    if (m.start > cursor) {
      nodes.push(line.slice(cursor, m.start));
    }
    const color = getGlossaryColor(m.colorIndex);
    const isFocused = focusedTerm === m.item.term;
    const hasOtherFocus = Boolean(focusedTerm) && !isFocused;

    nodes.push(
      <span
        key={`${m.item.term}-${m.start}`}
        role="button"
        tabIndex={0}
        data-glossary-token={m.item.term}
        data-testid={`code-token-${m.item.term}`}
        title={`${m.item.term}: ${m.item.title}`}
        onClick={() => onSelectTerm?.(m.item)}
        onMouseEnter={() => onHoverTerm?.(m.item.term)}
        onMouseLeave={() => onHoverTerm?.(null)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onSelectTerm?.(m.item);
          }
        }}
        style={{
          backgroundColor: isFocused
            ? color.tokenBg
            : hasOtherFocus
              ? "transparent"
              : color.badgeBg,
          borderColor: isFocused
            ? color.stroke
            : hasOtherFocus
              ? "rgba(255,255,255,0.12)"
              : color.tokenBorder,
          color: isFocused ? color.tokenText : undefined,
          boxShadow: isFocused ? `0 0 0 2px ${color.badgeBg}, 0 0 12px ${color.badgeBorder}` : undefined,
        }}
        className="inline-block cursor-pointer rounded-[5px] border px-1 py-0 transition-all duration-150"
      >
        {line.slice(m.start, m.end)}
      </span>
    );
    cursor = m.end;
  }

  if (cursor < line.length) {
    nodes.push(line.slice(cursor));
  }

  return nodes;
}
