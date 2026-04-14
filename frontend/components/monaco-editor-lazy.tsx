"use client";

import Editor, { loader, type EditorProps } from "@monaco-editor/react";

let didConfigure = false;

function ensureConfigured() {
  if (didConfigure) return;
  didConfigure = true;
  loader.config({
    paths: {
      vs: "/monaco-editor/dev/vs",
    },
  });
}

export default function MonacoEditorLazy(props: EditorProps) {
  ensureConfigured();
  return <Editor {...props} />;
}

