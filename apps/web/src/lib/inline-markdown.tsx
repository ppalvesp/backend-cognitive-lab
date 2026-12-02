import React from "react";

/**
 * Lightweight inline Markdown renderer for study/review prompts, options,
 * explanations, and hints. Renders `**bold**` and `` `inline code` `` cleanly
 * without raw asterisks or backticks leaking to the learner.
 */
export function renderInlineMarkdown(text: string): React.ReactNode[] {
  if (!text) return [];
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((segment, idx) => {
    if (segment.startsWith("**") && segment.endsWith("**")) {
      return (
        <strong key={idx} className="font-semibold text-slate-50">
          {segment.slice(2, -2)}
        </strong>
      );
    }
    if (segment.startsWith("`") && segment.endsWith("`")) {
      return (
        <code
          key={idx}
          className="rounded bg-white/[0.08] px-1.5 py-0.5 font-mono text-[0.9em] text-indigo-200"
        >
          {segment.slice(1, -1)}
        </code>
      );
    }
    return segment;
  });
}

export function formatArtifactMeta(
  contentJson: Record<string, unknown>,
  fallbackFilename: string
): { filename: string; languageLabel: string; monacoLang: string } {
  const rawLang = String(contentJson.language ?? "python")
    .trim()
    .toLowerCase();
  const explicitName = contentJson.artifact_name
    ? String(contentJson.artifact_name).trim()
    : "";

  const metaByLang: Record<
    string,
    { defaultFile: string; label: string; monaco: string }
  > = {
    python: {
      defaultFile: fallbackFilename,
      label: "Python",
      monaco: "python",
    },
    http: {
      defaultFile: "conversa_http.http",
      label: "Protocolo HTTP",
      monaco: "plaintext",
    },
    sql: {
      defaultFile: "consulta.sql",
      label: "PostgreSQL / SQL",
      monaco: "sql",
    },
    sh: {
      defaultFile: "terminal.sh",
      label: "Terminal / Git",
      monaco: "shell",
    },
    bash: {
      defaultFile: "terminal.sh",
      label: "Terminal / Git",
      monaco: "shell",
    },
    dockerfile: {
      defaultFile: "Dockerfile",
      label: "Docker",
      monaco: "dockerfile",
    },
    yaml: {
      defaultFile: "pipeline.yml",
      label: "YAML / Config",
      monaco: "yaml",
    },
    html: {
      defaultFile: "cliente_web.html",
      label: "HTML + Fetch",
      monaco: "html",
    },
    javascript: {
      defaultFile: "cliente_web.js",
      label: "JavaScript (Fetch)",
      monaco: "javascript",
    },
    dns: {
      defaultFile: "registros_dns.txt",
      label: "Registros DNS",
      monaco: "plaintext",
    },
  };

  const chosen = metaByLang[rawLang] ?? {
    defaultFile: fallbackFilename,
    label: rawLang.toUpperCase(),
    monaco: "plaintext",
  };

  return {
    filename: explicitName || chosen.defaultFile,
    languageLabel: chosen.label,
    monacoLang: chosen.monaco,
  };
}
