/**
 * 终端编码。
 *
 * 网络设备里 `display` 出来的中文常常是 GBK：按 UTF-8 解码会得到一串
 * `��`。这里只做「把字节块解成字符串」这一件事，界面上的切换在
 * TerminalPane 里，切换时要把已有缓冲重放一遍（否则旧内容还是乱码）。
 *
 * 为什么 GBK 一律走 `gb18030`：GB18030 是 GBK 的超集，TextDecoder 也认
 * 这个标签；反过来 `gbk` / `csgb2312` 这两个标签 Chromium 不认，new
 * TextDecoder("gbk") 直接抛 RangeError。
 */
export type Encoding = "utf-8" | "gbk" | "latin1";

export const ENCODINGS: { value: Encoding; label: string }[] = [
  { value: "utf-8", label: "UTF-8" },
  { value: "gbk", label: "GBK / GB18030" },
  { value: "latin1", label: "Latin-1" },
];

/** 把用户/后端给的编码名收敛成我们支持的三种；认不出来按 UTF-8（最不容易伤人）。 */
export function normalizeEncoding(raw: string): Encoding {
  const value = raw.trim().toLowerCase().replace(/_/g, "-");
  if (value === "gbk" || value === "gb2312" || value === "gb18030" || value === "cp936") return "gbk";
  if (value === "latin1" || value === "latin-1" || value === "iso-8859-1") return "latin1";
  return "utf-8";
}

function label(encoding: Encoding): string {
  if (encoding === "gbk") return "gb18030";
  if (encoding === "latin1") return "iso-8859-1";
  return "utf-8";
}

export function labelOf(encoding: Encoding): string {
  return ENCODINGS.find((item) => item.value === encoding)?.label ?? encoding;
}

/**
 * 一个编码一个解码器。带 `stream: true` 是因为一个多字节字符可能被切在
 * 两个数据块中间：不 stream 的话后半截会变成替换字符。
 */
export function createDecoder(encoding: Encoding): TextDecoder {
  return new TextDecoder(label(encoding), { fatal: false });
}

export function bytesFromBase64(base64: string): Uint8Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export function decodeBase64(base64: string, encoding: Encoding, decoder?: TextDecoder): { text: string; decoder: TextDecoder } {
  const active = decoder ?? createDecoder(encoding);
  return { text: active.decode(bytesFromBase64(base64), { stream: true }), decoder: active };
}
