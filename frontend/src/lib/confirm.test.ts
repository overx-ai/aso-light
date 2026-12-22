import ts from "typescript";
import { describe, expect, it, vi } from "vitest";

import { answerConfirm, confirmAction } from "@/lib/confirm";

const SOURCES = import.meta.glob<string>("/src/**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
});
const NATIVE_CONFIRM = /^((window|globalThis)\.)?confirm$/;

function nativeConfirmCalls(path: string, code: string): string[] {
  const source = ts.createSourceFile(path, code, ts.ScriptTarget.Latest, true);
  const calls: string[] = [];
  const visit = (node: ts.Node): void => {
    if (
      ts.isCallExpression(node) &&
      NATIVE_CONFIRM.test(node.expression.getText())
    ) {
      const { line } = source.getLineAndCharacterOfPosition(node.getStart());
      calls.push(`${path}:${line + 1}`);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return calls;
}

describe("confirmAction", () => {
  const ask = () => {
    const onConfirm = vi.fn();
    confirmAction({
      title: "Post reply",
      message: "Post it?",
      confirmLabel: "Post reply",
      onConfirm,
    });
    return onConfirm;
  };

  it("runs the action once when the confirm button is clicked twice", () => {
    const onConfirm = ask();
    expect(onConfirm).not.toHaveBeenCalled();
    answerConfirm(true);
    answerConfirm(true);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("does not run a cancelled action when the fading button is clicked", () => {
    const onConfirm = ask();
    answerConfirm(false);
    answerConfirm(true);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});

describe("native confirm()", () => {
  it("is not called anywhere in src", () => {
    const paths = Object.keys(SOURCES);
    expect(paths).toContain("/src/main.tsx");
    expect(paths.flatMap((p) => nativeConfirmCalls(p, SOURCES[p]))).toEqual([]);
  });
});
