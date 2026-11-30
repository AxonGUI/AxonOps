/**
 * 记录页里的「块」：命令、输出、传输这三种内容长得不一样，编辑时也得看得出区别。
 *
 * 用 TipTap 的 Node 而不是纯 `<pre>`：kind 存在节点属性里，落盘进 HTML 的
 * `data-kind`，重开时 parseHTML 能原样恢复；插件按 kind 注册渲染器（`richBlocks.ts`）。
 */
import { Node, mergeAttributes } from "@tiptap/core";

import { getRichBlockRenderer } from "./richBlocks";

export type BlockKind = "command" | "output" | "transfer" | "note" | "test";

type NodeLike = { attrs: Record<string, unknown> };

export const AxonBlock = Node.create({
  name: "axonBlock",
  group: "block",
  content: "text*",
  marks: "",
  code: true,
  defining: true,
  // 块要能被拖动重排：ProseMirror 收到 draggable 才建拖拽会话
  draggable: true,

  addAttributes() {
    return {
      kind: {
        default: "output" as BlockKind,
        parseHTML: (element: HTMLElement) => element.getAttribute("data-kind") || "output",
        renderHTML: (attributes: Record<string, unknown>) => ({ "data-kind": attributes.kind }),
      },
    };
  },

  parseHTML() {
    return [{ tag: "pre[data-kind]" }, { tag: "pre" }];
  },

  renderHTML({ node, HTMLAttributes }: { node: NodeLike; HTMLAttributes: Record<string, unknown> }) {
    const kind = String(node.attrs.kind || "output");
    return ["pre", mergeAttributes(HTMLAttributes, { class: `axon-block axon-${kind}` }), 0];
  },

  /**
   * 自定义 node view：外壳（标题栏 + 正文 `pre`）。
   *
   * 为什么不用纯 renderHTML：插件要在块**外面**加标题栏/徽标，而 renderHTML
   * 只能产出一个 `<pre>`；插兄弟节点会打乱 ProseMirror 的模型。正文仍由
   * `contentDOM`（那个 `pre`）管，插件只碰外壳。
   */
  addNodeView() {
    return ({ node }: { node: NodeLike }) => {
      const kind = String(node.attrs.kind || "output");
      const wrap = document.createElement("div");
      wrap.className = "axon-block-wrap";
      wrap.dataset.kind = kind;
      const head = document.createElement("div");
      head.className = "axon-block-head";
      // 拖动提示：块本身是 draggable 的，这个手柄只是让人知道能拖
      const grip = document.createElement("span");
      grip.className = "axon-block-grip";
      grip.textContent = "⋮⋮";
      grip.title = "拖动排序";
      grip.contentEditable = "false";
      const pre = document.createElement("pre");
      pre.className = `axon-block axon-${kind}`;
      pre.dataset.kind = kind;
      wrap.append(grip, head, pre);

      const decorate = (): void => {
        head.replaceChildren();
        head.hidden = true;
        const render = getRichBlockRenderer(kind);
        if (!render) return;
        try {
          render({ kind, text: pre.textContent || "", el: wrap, head });
          head.hidden = head.childElementCount === 0;
        } catch (error) {
          // 插件渲染函数抛错不能把记录页带走：留一行可见的错误，正文照常可读
          head.hidden = false;
          head.textContent = `渲染器出错：${String((error as Error)?.message || error)}`;
        }
      };

      decorate();

      return {
        dom: wrap,
        contentDOM: pre,
        update: (updatedNode: NodeLike) => {
          if (String(updatedNode.attrs.kind || "output") !== kind) return false;
          decorate();
          return true;
        },
        destroy: () => undefined,
        // 装饰发生在 PM 更新之后；不把插件对 DOM 的改动当成文档变更
        ignoreMutation: () => true,
      };
    };
  },
});
