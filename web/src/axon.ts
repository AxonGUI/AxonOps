/**
 * 与 Python 侧的通道薄封装。
 *
 * 页面既可能跑在 Axon 窗口里（真通道），也可能被当成普通网页打开（无 AxonLib）——
 * 后者只用于文档截图，交互会静默失效，因此这里给出 isApp 供界面降级。
 */
import { AxonCall, AxonEvent, AxonInit, isAxonReady } from "axon-gui";

export const ready: Promise<unknown> = isAxonReady() ? Promise.resolve() : AxonInit();

export function hasBackend(): boolean {
  return isAxonReady();
}

export async function call<T = unknown>(
  controller: string,
  func: string,
  args: unknown[] = [],
): Promise<T> {
  await ready;
  return (await AxonCall.call({ controller_id: controller, func, args })) as T;
}

export function on(type: string, handler: (...args: unknown[]) => void): () => void {
  return AxonEvent.addListener(type, handler);
}

const decoder = new TextDecoder("utf-8");

/** base64 → 文本；多字节字符被切成两片时会丢弃半个字符，由下一帧补全。 */
export function decodeChunk(base64: string): string {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return decoder.decode(bytes, { stream: true });
}
