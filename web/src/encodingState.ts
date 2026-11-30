import { ref } from "vue";
import { normalizeEncoding, type Encoding } from "./encoding";

/**
 * 全局终端编码。
 *
 * 为什么不是每个终端面板自己一份：验收脚本从 App 层读 `__termText`，
 * 用户也常同时开好几个会话；界面上切一次就全换，比逐个切更符合直觉。
 */
export const encoding = ref<Encoding>("utf-8");

export function setEncoding(value: string): Encoding {
  encoding.value = normalizeEncoding(value);
  return encoding.value;
}
