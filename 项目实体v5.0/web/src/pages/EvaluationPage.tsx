import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Card,
  Col,
  Collapse,
  Empty,
  Flex,
  Row,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
  theme
} from "antd";
import { PageContainer } from "@ant-design/pro-components";
import { api } from "../api";
import type { EvalSummary, MetricValue } from "../types";
import { categoryLabels, formatTimestamp, metricLabels } from "../format";

const SPLITS = [
  { key: "dev", label: "开发集", hint: "dev" },
  { key: "holdout", label: "留出集", hint: "holdout" }
];
const VARIANTS = [
  { key: "A" as const, label: "A · 基础提示词" },
  { key: "B" as const, label: "B · 优化提示词" }
];
const METRIC_KEYS = ["selection", "invocation", "completion", "exception"] as const;

function latestRun(runs: EvalSummary[], split: string, variant: "A" | "B"): EvalSummary | undefined {
  return runs
    .filter((run) => run.variant === variant && run.split.includes(split))
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
}

function rateText(metric: MetricValue | undefined): string {
  if (!metric || metric.total === 0) return "—";
  if (metric.rate === null) return "—";
  return `${(metric.rate * 100).toFixed(1)}%`;
}

export default function EvaluationPage() {
  const { token } = theme.useToken();
  const [runs, setRuns] = useState<EvalSummary[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const response = await api.evaluationSummaries();
        setRuns(response.runs);
        setSelectedRunId(response.runs[0]?.run_id ?? "");
      } catch (caught: any) {
        setError(caught?.message || "加载评测结果失败");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const selectedRun = useMemo(
    () => runs.find((run) => run.run_id === selectedRunId),
    [runs, selectedRunId]
  );

  const matrixRows = SPLITS.map((split) => ({
    key: split.key,
    label: split.label,
    hint: split.hint
  }));

  const matrixColumns = [
    {
      title: "数据集",
      key: "dataset",
      width: 130,
      render: (_: any, record: any) => (
        <Space direction="vertical" size={0}>
          <Typography.Text strong>{record.label}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {record.hint}
          </Typography.Text>
        </Space>
      )
    },
    ...VARIANTS.map((variant) => ({
      title: variant.label,
      key: variant.key,
      render: (_: any, record: any) => {
        const run = latestRun(runs, record.key, variant.key);
        if (!run) {
          return <Typography.Text type="secondary">未运行</Typography.Text>;
        }
        return (
          <Flex vertical gap={4}>
            <Flex justify="space-between" align="center">
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {formatTimestamp(run.created_at)}
              </Typography.Text>
              <Tag>{run.case_count} 条</Tag>
            </Flex>
            {METRIC_KEYS.map((metricKey) => {
              const metric = run.metrics[metricKey];
              return (
                <Flex justify="space-between" align="center" gap={12} key={metricKey}>
                  <Typography.Text type="secondary">
                    {metricLabels[metricKey]}
                  </Typography.Text>
                  <Space size={4}>
                    <Typography.Text strong>{rateText(metric)}</Typography.Text>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {metric ? `${metric.passed}/${metric.total}` : ""}
                    </Typography.Text>
                  </Space>
                </Flex>
              );
            })}
            {run.rule_version && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                规则 v{run.rule_version}
              </Typography.Text>
            )}
          </Flex>
        );
      },
      onCell: (record: any) => {
        const run = latestRun(runs, record.key, variant.key);
        return {
          onClick: run ? () => setSelectedRunId(run.run_id) : undefined,
          style: {
            cursor: run ? "pointer" : "default",
            background:
              run && run.run_id === selectedRunId ? token.colorPrimaryBg : undefined,
            verticalAlign: "top" as const
          }
        };
      }
    }))
  ];

  const categoryRows = selectedRun
    ? Object.entries(selectedRun.per_category ?? {}).map(([category, row]) => ({
        key: category,
        category: categoryLabels[category] ?? category,
        cases: row.cases,
        ...row
      }))
    : [];

  const categoryColumns = [
    { title: "类别", dataIndex: "category", key: "category" },
    { title: "用例", dataIndex: "cases", key: "cases", width: 80 },
    ...METRIC_KEYS.map((key) => ({
      title: metricLabels[key],
      key,
      render: (_: any, row: any) => {
        const metric: MetricValue | undefined = row[key];
        return metric && metric.total > 0 ? (
          <Space size={4}>
            <Typography.Text strong>{rateText(metric)}</Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {metric.passed}/{metric.total}
            </Typography.Text>
          </Space>
        ) : (
          "—"
        );
      }
    }))
  ];

  const runColumns = [
    {
      title: "Run ID",
      dataIndex: "run_id",
      key: "run_id",
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>
    },
    {
      title: "版本",
      dataIndex: "variant",
      key: "variant",
      width: 70,
      render: (value: string) => <Tag>{value}</Tag>
    },
    {
      title: "数据集",
      dataIndex: "split",
      key: "split",
      render: (value: string[]) => value.join(" / ")
    },
    { title: "用例", dataIndex: "case_count", key: "case_count", width: 80 },
    {
      title: "时间",
      dataIndex: "created_at",
      key: "created_at",
      render: (value: string) => formatTimestamp(value)
    },
    {
      title: "规则",
      dataIndex: "rule_version",
      key: "rule_version",
      render: (value: string) => `v${value}`
    }
  ];

  return (
    <PageContainer
      title="评测中心"
      subTitle="开发集与留出集的 A/B 真实运行结果。"
      extra={<Typography.Text type="secondary">期望答案不进入模型上下文</Typography.Text>}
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

      {loading ? (
        <Card>
          <Flex justify="center" style={{ padding: 32 }}>
            <Spin />
          </Flex>
        </Card>
      ) : runs.length === 0 ? (
        <Card>
          <Empty description="尚未运行评测">
            <Typography.Text type="secondary">
              在项目根目录执行 eval/run_eval.py 运行真实模型评测后刷新页面。
            </Typography.Text>
          </Empty>
        </Card>
      ) : (
        <>
          <Card
            title="开发集与留出集 · 提示词对照"
            extra={
              <Typography.Text type="secondary">
                同一模型、工具定义、数据快照与评分规则
              </Typography.Text>
            }
            style={{ marginBottom: 16 }}
          >
            <Table
              bordered
              pagination={false}
              rowKey="key"
              dataSource={matrixRows}
              columns={matrixColumns as any}
            />
            <Typography.Text
              type="secondary"
              style={{ display: "block", marginTop: 12, fontSize: 12 }}
            >
              目标值只作为课程设计目标，页面仅展示真实运行结果；标为“未运行”的组合尚未完成对应实验。
            </Typography.Text>
          </Card>

          {selectedRun && (
            <>
              <Card style={{ marginBottom: 16 }}>
                <Flex justify="space-between" align="flex-start" wrap gap={16}>
                  <Space direction="vertical" size={4}>
                    <Typography.Title level={5} style={{ margin: 0 }}>
                      {selectedRun.run_id}
                    </Typography.Title>
                    <Space wrap size={8}>
                      <Tag>{selectedRun.variant}</Tag>
                      <Typography.Text type="secondary">
                        {selectedRun.split.join(" / ")} · {selectedRun.case_count} 条用例 ·{" "}
                        {selectedRun.model.model} · 规则 v{selectedRun.rule_version} ·{" "}
                        {formatTimestamp(selectedRun.created_at)}
                      </Typography.Text>
                    </Space>
                  </Space>
                  <Row gutter={24}>
                    {METRIC_KEYS.map((key) => (
                      <Col key={key}>
                        <Statistic
                          title={metricLabels[key]}
                          value={rateText(selectedRun.metrics[key])}
                          valueStyle={{ fontSize: 20 }}
                          suffix={
                            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                              {selectedRun.metrics[key].passed}/
                              {selectedRun.metrics[key].total}
                            </Typography.Text>
                          }
                        />
                      </Col>
                    ))}
                  </Row>
                </Flex>
              </Card>

              <Row gutter={16} style={{ marginBottom: 16 }}>
                <Col xs={24} xl={14}>
                  <Card
                    title="分类指标"
                    extra={
                      <Typography.Text type="secondary">
                        误调用回合数：{selectedRun.unexpected_call_turns}
                      </Typography.Text>
                    }
                  >
                    <Table
                      size="small"
                      pagination={false}
                      rowKey="key"
                      dataSource={categoryRows}
                      columns={categoryColumns as any}
                    />
                  </Card>
                </Col>
                <Col xs={24} xl={10}>
                  <Card title={`失败用例与原因（${selectedRun.failures.length}）`}>
                    {selectedRun.failures.length === 0 ? (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description="本次运行没有失败用例。"
                      />
                    ) : (
                      <Collapse
                        items={selectedRun.failures.map((failure) => ({
                          key: failure.case_id,
                          label: (
                            <Flex wrap gap={8} align="center">
                              <Tag>{failure.case_id}</Tag>
                              <Typography.Text type="secondary">
                                {categoryLabels[failure.category] ?? failure.category}
                              </Typography.Text>
                              <Typography.Text>{failure.failure_reason}</Typography.Text>
                            </Flex>
                          ),
                          children: failure.actual.map((turn: any, index: number) => (
                            <div key={index}>
                              <Typography.Text strong>第 {index + 1} 回合</Typography.Text>
                              <pre className="json-block">
                                {JSON.stringify(
                                  {
                                    calls: turn.calls,
                                    answer: turn.answer,
                                    error_code: turn.error_code
                                  },
                                  null,
                                  2
                                )}
                              </pre>
                            </div>
                          ))
                        }))}
                      />
                    )}
                  </Card>
                </Col>
              </Row>

              <Card title={`全部运行记录（${runs.length}）`}>
                <Table
                  size="small"
                  pagination={false}
                  rowKey="run_id"
                  dataSource={runs}
                  columns={runColumns as any}
                  rowClassName={(record: EvalSummary) =>
                    record.run_id === selectedRunId ? "selected-row" : ""
                  }
                  onRow={(record: EvalSummary) => ({
                    onClick: () => setSelectedRunId(record.run_id),
                    style: { cursor: "pointer" }
                  })}
                />
              </Card>
            </>
          )}
        </>
      )}
    </PageContainer>
  );
}
