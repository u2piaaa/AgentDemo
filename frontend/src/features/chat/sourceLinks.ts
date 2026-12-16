import type { Element, ElementContent, Root } from "hast";

export type SourceLinks = {
  titles: Map<number, string>;
  show: (number: number) => void;
  web?: { titles: Map<string, string>; show: (id: string) => void };
};

const literal = new Set(["a", "code", "pre", "blockquote", "kbd", "samp"]);

// Work on the parsed text nodes only. Raw HTML stays disabled in MessageContent.
export function linkSourceNumbers() {
  return (tree: Root) => {
    function visit(parent: Element) {
      if (literal.has(parent.tagName)) return;
      const children: ElementContent[] = [];
      for (const child of parent.children) {
        if (child.type !== "text" || !child.value.includes("[")) {
          if (child.type === "element") visit(child);
          children.push(child);
          continue;
        }
        let start = 0;
        for (const match of child.value.matchAll(/\[(W?[1-9]\d?)\]/gu)) {
          const left = child.value.slice(start, match.index);
          if (left) children.push({type: "text", value: left});
          children.push({
            type: "element", tagName: "cite", properties: {value: match[1]},
            children: [{type: "text", value: match[0]}],
          });
          start = match.index! + match[0].length;
        }
        if (start < child.value.length) children.push({type: "text", value: child.value.slice(start)});
      }
      parent.children = children;
    }
    for (const child of tree.children) {
      if (child.type === "element") visit(child);
    }
  };
}
