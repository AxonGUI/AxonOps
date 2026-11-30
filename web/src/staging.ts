/**
 * 暂存区：终端里「值得留下」的片段先放这里，再由人决定何时传送到记录。
 *
 * 设计要点（docs/06-record.md）：终端只负责产出 OperationEvent，不直接写文档；
 * 传送是显式动作，避免「什么都自动写进去」。
 */
import { reactive } from "vue";

export type StagedKind = "command" | "output" | "note" | "test";

export type Staged = {
  id: number;
  kind: StagedKind;
  text: string;
  at: string;
};

let nextId = 1;

export const staging = reactive<{ items: Staged[] }>({ items: [] });

export function stage(kind: StagedKind, text: string): Staged | null {
  const body = text.replace(/\s+$/, "");
  if (!body) return null;
  // 最近 20 条，别让一条刷屏的输出把暂存区撑爆
  if (staging.items.length >= 20) staging.items.shift();
  const item: Staged = { id: nextId++, kind, text: body, at: new Date().toLocaleTimeString() };
  staging.items.push(item);
  return item;
}

export function takeStaged(): Staged[] {
  const taken = [...staging.items];
  staging.items.splice(0, staging.items.length);
  return taken;
}

export function clearStaged(): void {
  staging.items.splice(0, staging.items.length);
}
