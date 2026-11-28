"use client";

import Editor, { loader, type EditorProps } from "@monaco-editor/react";
import * as monaco from "monaco-editor";

// Configure Monaco to load 100% locally from bundled package (zero CDN requests)
loader.config({ monaco });

export default function LocalMonacoEditor(props: EditorProps) {
  return <Editor {...props} />;
}
