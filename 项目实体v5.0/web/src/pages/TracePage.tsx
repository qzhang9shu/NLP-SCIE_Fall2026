import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Flex,
  List,
  Row,
  Space,
  Statistic,
  Tag,
  Typography
} from "antd";
import { CopyOutlined, ReloadOutlined } from "@ant-design/icons";
import { PageContainer } from "@ant-design/pro-components";
import { api } from "../api";
import type { TraceEvent } from "../types";
import { EventTimeline } from "../components/EventViews";
import { ResultCards } from "../components/DataViews";
import { formatMs, shortId, truncate } from "../format";

interface TraceSummary {
  trace_id: string;
  title: string;
  event_count: number;
  last_type: string;
  elapsed_ms: number;
}

export default function TracePage() {
  const [traces, setTraces] = useState<TraceSummary[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");

  async function loadTraces(preferId?: string) {
    setLoading(true);
    setError("");
    try {
      const response = await api.traces();
      setTraces(response.traces);
      const nextId = preferId || selectedId || response.traces[0]?.trace_id || "";
      if (nextId) {
        setSelectedId(nextId);
        const detail = await api.trace(nextId);
        setEvents(detail.events);
      } else {
        setSelectedId("");
        setEvents([]);
      }
    } catch (caught: any) {
      setError(caught?.message || "加载执行记录失败");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTraces();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function selectTrace(id: string) {
    setSelectedId(id);
    setError("");
    try {
      const detail = await api.trace(id);
      setEvents(detail.events);
    } catch (caught: any) {
      setError(caught?.message || "加载执行记录失败");
    }
  }

  async function copyTrace() {
    if (!selectedId) return;
    try {
      await navigator.clipboard.writeText(selectedId);
      setCopied("已复制 trace_id");
      window.setTimeout(() => setCopied(""), 1800);
    } catch {
      setCopied("复制失败，请手动选择 trace_id");
    }
  }

  const selectedSummary = traces.find((item) => item.trace_id === selectedId);

  return (
    <PageContainer
      title="执行详情"
      subTitle="按事件顺序回放工具调用、返回结果与最终回答。"
      extra={
        <Space>
          <Tag>脱敏 JSONL</Tag>
          <Button
            icon={<ReloadOutlined />}
            onClick={() => loadTraces()}
            loading={loading}
          >
            刷新记录
          </Button>
        </Space>
      }
    >
      {error && (
        <Alert
          type="error"
          showIcon
          message={error}
          closable
          onClose={() => setError("")}
          style={{ marginBottom: 16 }}
        />
      )}
      <Row gutter={16}>
        <Col flex="320px">
          <Card title={`执行记录${traces.length ? ` (${traces.length})` : ""}`}>
            {traces.length === 0 && !loading ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="还没有执行记录。先在智能查询页提问一次。"
              />
            ) : (
              <List
                loading={loading}
                dataSource={traces}
                renderItem={(trace) => (
                  <List.Item
                    onClick={() => selectTrace(trace.trace_id)}
                    style={{
                      cursor: "pointer",
                      padding: "10px 12px",
                      borderRadius: 6,
                      background: trace.trace_id === selectedId ? "#e6f4ff" : undefined
                    }}
                  >
                    <List.Item.Meta
                      title={
                        <Typography.Text ellipsis style={{ maxWidth: 210 }}>
                          {truncate(trace.title || "未命名对话", 22)}
                        </Typography.Text>
                      }
                      description={
                        <Space size={8} wrap>
                          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            {shortId(trace.trace_id, 12)}
                          </Typography.Text>
                          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            {trace.event_count} 条事件 · {formatMs(trace.elapsed_ms)}
                          </Typography.Text>
                        </Space>
                      }
                    />
                  </List.Item>
                )}
              />
            )}
          </Card>
        </Col>
        <Col flex="auto">
          <Card>
            {!selectedId ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="选择一条执行记录查看完整事件"
              />
            ) : (
              <>
                <Flex
                  justify="space-between"
                  align="flex-start"
                  wrap
                  gap={16}
                  style={{ marginBottom: 16 }}
                >
                  <Space direction="vertical" size={6}>
                    <Typography.Title level={4} style={{ margin: 0 }}>
                      {selectedSummary?.title || "执行记录"}
                    </Typography.Title>
                    <Space size={8} wrap>
                      <Typography.Text code>{selectedId}</Typography.Text>
                      <Button size="small" icon={<CopyOutlined />} onClick={copyTrace}>
                        复制
                      </Button>
                      {copied && <Typography.Text type="secondary">{copied}</Typography.Text>}
                    </Space>
                  </Space>
                  <Space size={24}>
                    <Statistic
                      title="事件"
                      value={selectedSummary?.event_count ?? events.length}
                    />
                    <Statistic
                      title="总耗时"
                      value={formatMs(selectedSummary?.elapsed_ms ?? 0)}
                    />
                  </Space>
                </Flex>
                <ResultCards events={events} />
                <EventTimeline events={events} detailed />
              </>
            )}
          </Card>
        </Col>
      </Row>
    </PageContainer>
  );
}
