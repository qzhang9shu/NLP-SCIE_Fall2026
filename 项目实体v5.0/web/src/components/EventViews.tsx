import {
  Card,
  Collapse,
  Empty,
  Flex,
  Space,
  Spin,
  Tag,
  Timeline,
  Typography
} from "antd";
import type { TraceEvent } from "../types";
import { formatMs, prettyJson, shortId } from "../format";

const EVENT_META: Record<string, { label: string; color: string }> = {
  user_input: { label: "用户提问", color: "gray" },
  tool_call: { label: "工具调用", color: "blue" },
  tool_result: { label: "工具结果", color: "green" },
  error: { label: "错误终止", color: "red" },
  final_answer: { label: "最终回答", color: "green" }
};

function summarizeResult(payload: any): string {
  if (!payload) return "";
  if (payload.ok) {
    const data = payload.data;
    if (data && typeof data.floor === "number") {
      return `成功 · 图书馆 ${data.floor} 楼剩余 ${data.available} 个空位`;
    }
    if (data && Array.isArray(data.menus)) {
      return `成功 · ${data.date} 返回 ${data.menus.length} 组菜单`;
    }
    return "成功";
  }
  return `失败 · ${payload.error?.code ?? "UNKNOWN"} · ${payload.error?.message ?? ""}`;
}

function EventContent({ event, detailed }: { event: TraceEvent; detailed: boolean }) {
  const meta = EVENT_META[event.type] ?? EVENT_META.final_answer;
  const payload = event.payload ?? {};
  return (
    <div>
      <Space size={8} wrap style={{ marginBottom: 4 }}>
        <Tag>{meta.label}</Tag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          +{formatMs(event.elapsed_ms)}
        </Typography.Text>
        {event.call_id && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            call {shortId(event.call_id, 14)}
          </Typography.Text>
        )}
      </Space>
      {event.type === "user_input" && (
        <Typography.Paragraph style={{ margin: 0, whiteSpace: "pre-wrap" }}>
          {payload.text}
        </Typography.Paragraph>
      )}
      {event.type === "tool_call" && (
        <>
          <Typography.Text code>{payload.name}</Typography.Text>
          <pre className="json-block">{prettyJson(payload.args)}</pre>
        </>
      )}
      {event.type === "tool_result" && (
        <>
          <Typography.Paragraph style={{ margin: 0 }}>{summarizeResult(payload)}</Typography.Paragraph>
          {detailed && payload.ok && (
            <pre className="json-block">{prettyJson(payload.data)}</pre>
          )}
          {!payload.ok && (
            <Typography.Paragraph type="danger" style={{ margin: "4px 0 0" }}>
              {payload.error?.message}
            </Typography.Paragraph>
          )}
        </>
      )}
      {event.type === "error" && (
        <Typography.Text type="danger">
          {payload.code}：{payload.message}
        </Typography.Text>
      )}
      {event.type === "final_answer" && (
        <Typography.Paragraph style={{ margin: 0, whiteSpace: "pre-wrap" }}>
          {payload.text}
        </Typography.Paragraph>
      )}
      {detailed && (
        <Collapse
          ghost
          size="small"
          items={[
            {
              key: "raw",
              label: "原始事件 JSON",
              children: <pre className="json-block">{prettyJson(event)}</pre>
            }
          ]}
        />
      )}
    </div>
  );
}

export function EventTimeline({
  events,
  detailed = false
}: {
  events: TraceEvent[];
  detailed?: boolean;
}) {
  return (
    <Timeline
      items={events.map((event) => ({
        key: `${event.trace_id}-${event.seq}`,
        color: EVENT_META[event.type]?.color ?? "gray",
        content: <EventContent event={event} detailed={detailed} />
      }))}
    />
  );
}

export function ProcessPanel({
  events,
  busy,
  pendingQuestion
}: {
  events: TraceEvent[];
  busy: boolean;
  pendingQuestion: string;
}) {
  return (
    <Card
      className="chat-panel"
      title="执行过程"
      extra={busy ? <Tag color="processing">执行中</Tag> : undefined}
      styles={{ body: { padding: 12, flex: 1, minHeight: 0, overflow: "auto" } }}
    >
      {!pendingQuestion && !events.length ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="提问后显示工具调用与结果。"
        />
      ) : (
        <EventTimeline events={events} />
      )}
      {busy && pendingQuestion && (
        <Flex justify="center" style={{ marginTop: 12 }}>
          <Spin size="small" />
        </Flex>
      )}
      <Typography.Text type="secondary" style={{ display: "block", marginTop: 12, fontSize: 12 }}>
        仅展示真实发生的事件，不展示模型内部推理。
      </Typography.Text>
    </Card>
  );
}
