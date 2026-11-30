/**
 * 记录页里的「块」：命令、输出、传输这三种内容长得不一样，编辑时也得看得出区别。
 *
 * 用 TipTap 的 Node 而不是纯 `<pre>`：kind 存在节点属性里，落盘进 HTML 的
 * `data-kind`，重开时 parseHTML 能原样恢复；M3 的插件可以按 kind 注册渲染器。
 */
import { Node, mergeAttributes } from "@tiptap/core";

export type BlockKind = "command" | "output" | "transfer" | "note" | "test";

export const AxonBlock = Node.create({
  name: "axonBlock",
  group: "block",
  content: "text*",
  marks: "",
  code: true,
  defining: true,

  addAttributes() {
    return {
      kind: {
        default: "output" as BlockKind,
        parseHTML: (element) => element.getAttribute("data-kind") || "output",
        renderHTML: (attributes) => ({ "data-kind": attributes.kind }),
      },
    };
  },

  parseHTML() {
    return [{ tag: "pre[data-kind]" }, { tag: "pre" }];
  },

  renderHTML({ node, HTMLAttributes }) {
    const kind = String(node.attrs.kind || "output");
    return [
      "pre",
      mergeAttributes(HTMLAttributes, { class: `axon-block axon-${kind}` }),
      0,
    ];
  },
});
