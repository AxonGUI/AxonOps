/**
 * 原始字节环形缓冲。
 *
 * 切编码时要把「已经显示过的内容」按新编码重新解一遍——只保留解出来的
 * 字符串是做不到的（字符串里已经没有原始字节了）。所以终端收到什么就
 * 存什么，切编码时重放。
 *
 * 只丢最旧的整块；单块就超过容量时截掉它的开头，保留尾部。
 */
export class RawRing {
  private chunks: Uint8Array[] = [];
  private total = 0;
  private readonly limit: number;

  // 不用参数属性：单测用 `node` 的 strip-only 模式直接跑 .ts，
  // 那种写法（`constructor(private limit: number)`）在 strip-only 下是语法错误。
  constructor(limit: number) {
    this.limit = limit;
  }

  get size(): number {
    return this.total;
  }

  push(bytes: Uint8Array): void {
    if (bytes.length === 0) return;
    const chunk = bytes.length > this.limit ? bytes.slice(bytes.length - this.limit) : bytes;
    this.chunks.push(chunk);
    this.total += chunk.length;
    while (this.total > this.limit && this.chunks.length > 1) {
      const dropped = this.chunks.shift();
      if (!dropped) break;
      this.total -= dropped.length;
    }
  }

  concat(): Uint8Array {
    const out = new Uint8Array(this.total);
    let offset = 0;
    for (const chunk of this.chunks) {
      out.set(chunk, offset);
      offset += chunk.length;
    }
    return out;
  }

  reset(): void {
    this.chunks = [];
    this.total = 0;
  }
}
