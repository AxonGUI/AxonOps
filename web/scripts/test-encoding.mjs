/**
 * 终端编码的单测（不需要浏览器，Node 24 直接跑 TypeScript）。
 *
 * 跑法：node scripts/test-encoding.mjs
 */
import { bytesFromBase64, createDecoder, decodeBase64, ENCODINGS, labelOf, normalizeEncoding } from "../src/encoding.ts";
import { RawRing } from "../src/rawRing.ts";

let failures = 0;
function check(name, ok, detail = "") {
  if (ok) {
    console.log(`  PASS  ${name}`);
  } else {
    failures += 1;
    console.log(`  FAIL  ${name}${detail ? ` — ${detail}` : ""}`);
  }
}

const b64 = (bytes) => Buffer.from(Uint8Array.from(bytes)).toString("base64");
const bytesOf = (text) => Array.from(new TextEncoder().encode(text));

console.log("[encoding] 编码名收敛");
check("gbk → gbk", normalizeEncoding("gbk") === "gbk");
check("GB2312 → gbk", normalizeEncoding("GB2312") === "gbk");
check("gb18030 → gbk", normalizeEncoding("gb18030") === "gbk");
check("cp936 → gbk", normalizeEncoding("cp936") === "gbk");
check("utf8 → utf-8", normalizeEncoding("utf8") === "utf-8");
check("UTF-8 → utf-8", normalizeEncoding(" UTF-8 ") === "utf-8");
check("iso-8859-1 → latin1", normalizeEncoding("iso-8859-1") === "latin1");
check("乱写按 utf-8", normalizeEncoding("gb18030x") === "utf-8");
check("三种都有标签", ENCODINGS.every((item) => labelOf(item.value).length > 0));

console.log("[encoding] 解码");
const gbkBytes = [0xd6, 0xd0, 0xce, 0xc4]; // 中文
const gbk = decodeBase64(b64(gbkBytes), "gbk");
check("GBK 解出「中文」", gbk.text === "中文", JSON.stringify(gbk.text));

const utf8 = decodeBase64(b64(bytesOf("终端")), "utf-8");
check("UTF-8 解出「终端」", utf8.text === "终端", JSON.stringify(utf8.text));

const latin = decodeBase64(b64([0xe9, 0x20, 0x41]), "latin1");
check("Latin-1 解出 é A", latin.text === "é A", JSON.stringify(latin.text));

const wrong = decodeBase64(b64(gbkBytes), "utf-8");
check("GBK 字节按 UTF-8 解是乱码（证明切换有意义）", wrong.text !== "中文");

console.log("[encoding] 跨块的多字节字符");
const decoder = createDecoder("gbk");
const first = decodeBase64(b64([0xd6]), "gbk", decoder);
const second = decodeBase64(b64([0xd0, 0xce, 0xc4]), "gbk", first.decoder);
check("被切断的「中」能拼回来", first.text + second.text === "中文", JSON.stringify(first.text + second.text));

console.log("[encoding] Base64 往返（后端的载荷形态）");
const chunk = b64(bytesOf("hello"));
check("ASCII 往返", decodeBase64(chunk, "utf-8").text === "hello");

console.log("[encoding] 原始字节环（切编码重放用）");
const ring = new RawRing(10);
ring.push(bytesOf("abc"));
ring.push(bytesOf("de"));
check("两块拼接", new TextDecoder().decode(ring.concat()) === "abcde");
check("size 累计", ring.size === 5);
ring.push(bytesOf("fghijklm")); // 5 + 8 = 13 > 10 → 丢最旧
check("超限丢最旧的整块", new TextDecoder().decode(ring.concat()) === "defghijklm", new TextDecoder().decode(ring.concat()));
const big = new RawRing(4);
big.push(bytesOf("0123456789"));
check("单块超限只留尾部", new TextDecoder().decode(big.concat()) === "6789", new TextDecoder().decode(big.concat()));
big.reset();
check("reset 清空", big.size === 0 && big.concat().length === 0);
check("base64 → bytes", new TextDecoder().decode(bytesFromBase64(b64(bytesOf("hi")))) === "hi");

if (failures > 0) {
  console.log(`\n[encoding] ${failures} 条失败`);
  process.exitCode = 1;
} else {
  console.log("\n[encoding] 全部通过");
}
