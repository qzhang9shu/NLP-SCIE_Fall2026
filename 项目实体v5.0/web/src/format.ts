export function shortId(id: string | null | undefined, length = 10): string {
  if (!id) return "";
  return id.length <= length ? id : `${id.slice(0, length)}…`;
}

export function prettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function formatMs(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatTimestamp(value: string | undefined | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.replace("T", " ").slice(5, 16);
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  });
}

export function truncate(text: string, length: number): string {
  if (text.length <= length) return text;
  return `${text.slice(0, length)}…`;
}

export const metricLabels: Record<string, string> = {
  selection: "工具选择准确率",
  invocation: "工具及参数完全正确率",
  completion: "任务完成率",
  exception: "异常处理成功率"
};

export const categoryLabels: Record<string, string> = {
  seats: "图书馆座位",
  menu: "食堂菜单",
  ambiguous: "口语与模糊表达",
  followup: "多轮追问",
  compound: "复合查询",
  fault: "参数异常与工具故障",
  boundary: "无关问题与能力边界"
};
