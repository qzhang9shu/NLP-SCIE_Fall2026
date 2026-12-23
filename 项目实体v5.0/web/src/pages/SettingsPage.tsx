import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  Alert,
  App as AntdApp,
  Button,
  Card,
  Col,
  Collapse,
  Divider,
  Flex,
  Form,
  Input,
  List,
  Row,
  Select,
  Space,
  Spin,
  Tag,
  Typography,
  theme
} from "antd";
import {
  BookOutlined,
  CheckCircleOutlined,
  CheckOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
  PlusOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  ThunderboltOutlined
} from "@ant-design/icons";
import { PageContainer } from "@ant-design/pro-components";
import { api } from "../api";
import type { CheckResult, ModelConfigItem, Preset } from "../types";
import { formatMs, truncate } from "../format";

interface FormState {
  provider: string;
  base_url: string;
  model: string;
  api_key: string;
  timeout_s: string;
  temperature: string;
  max_tokens: string;
}

const EMPTY_FORM: FormState = {
  provider: "opencode-go",
  base_url: "",
  model: "",
  api_key: "",
  timeout_s: "60",
  temperature: "",
  max_tokens: ""
};

function keyStatusLabel(config: ModelConfigItem | undefined): string {
  if (!config) return "新配置";
  if (config.key_source === "session") return "会话密钥已设置";
  if (config.key_source === "env") return "环境变量密钥";
  if (config.key_source === "not_required") return "无需密钥";
  return "未设置密钥";
}

function CheckPanel({
  title,
  icon,
  result,
  busy,
  onRun,
  buttonLabel
}: {
  title: string;
  icon: ReactNode;
  result: CheckResult | null;
  busy: boolean;
  onRun: () => void;
  buttonLabel: string;
}) {
  const { token } = theme.useToken();
  return (
    <Card
      size="small"
      title={title}
      extra={
        <Button icon={icon} onClick={onRun} loading={busy}>
          {buttonLabel}
        </Button>
      }
    >
      {!result ? (
        <Typography.Text type="secondary">
          {busy ? "正在请求模型服务，请稍候…" : "尚未检测。"}
        </Typography.Text>
      ) : (
        <Flex vertical gap={12}>
          <Alert
            type={result.ok ? "success" : "error"}
            showIcon
            message={
              <Flex justify="space-between" align="center">
                <span>{result.ok ? "检测通过" : "检测未通过"}</span>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {formatMs(result.latency_ms)}
                </Typography.Text>
              </Flex>
            }
          />
          <List
            size="small"
            dataSource={result.steps}
            renderItem={(step) => (
              <List.Item style={{ padding: "6px 0" }}>
                <Space align="start">
                  {step.ok ? (
                    <CheckCircleOutlined style={{ color: token.colorSuccess, marginTop: 2 }} />
                  ) : (
                    <CloseCircleOutlined style={{ color: token.colorError, marginTop: 2 }} />
                  )}
                  <div>
                    <Typography.Text strong>{step.name}</Typography.Text>
                    <br />
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {step.detail}
                    </Typography.Text>
                  </div>
                </Space>
              </List.Item>
            )}
          />
          {result.error && (
            <Alert
              type="error"
              showIcon
              message={
                <Space wrap>
                  <Typography.Text code>{result.error.code}</Typography.Text>
                  <span>{result.error.message}</span>
                  {result.error.retryable && <Tag>可重试</Tag>}
                </Space>
              }
            />
          )}
        </Flex>
      )}
    </Card>
  );
}

export default function SettingsPage() {
  const { message: messageApi } = AntdApp.useApp();
  const [presets, setPresets] = useState<Preset[]>([]);
  const [configs, setConfigs] = useState<ModelConfigItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [connectionResult, setConnectionResult] = useState<CheckResult | null>(null);
  const [toolsResult, setToolsResult] = useState<CheckResult | null>(null);
  const [testingConnection, setTestingConnection] = useState(false);
  const [testingTools, setTestingTools] = useState(false);
  const [modelOptions, setModelOptions] = useState<Array<{ id: string; name: string }>>([]);
  const [fetchingModels, setFetchingModels] = useState(false);
  const [modelFetchMessage, setModelFetchMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const selectedConfig = useMemo(
    () => configs.find((item) => item.id === selectedId),
    [configs, selectedId]
  );
  const preset = useMemo(
    () => presets.find((item) => item.id === form.provider),
    [presets, form.provider]
  );

  function formFromConfig(config: ModelConfigItem): FormState {
    return {
      provider: config.provider,
      base_url: config.base_url,
      model: config.model,
      api_key: "",
      timeout_s: String(config.timeout_s),
      temperature: config.temperature === null ? "" : String(config.temperature),
      max_tokens: config.max_tokens === null ? "" : String(config.max_tokens)
    };
  }

  function resetNewForm(providerId = "opencode-go") {
    const chosen = presets.find((item) => item.id === providerId) ?? presets[0];
    setSelectedId(null);
    setForm({
      provider: chosen?.id ?? providerId,
      base_url: chosen?.base_url ?? "",
      model: chosen?.default_model ?? "",
      api_key: "",
      timeout_s: "60",
      temperature: "",
      max_tokens: ""
    });
    setConnectionResult(null);
    setToolsResult(null);
    setModelOptions([]);
    setModelFetchMessage("");
    setError("");
  }

  useEffect(() => {
    (async () => {
      try {
        const [presetResponse, configResponse] = await Promise.all([api.presets(), api.configs()]);
        setPresets(presetResponse.presets);
        setConfigs(configResponse.configs);
        if (configResponse.configs.length > 0) {
          const first = configResponse.configs[0];
          setSelectedId(first.id);
          setForm(formFromConfig(first));
        } else {
          const chosen =
            presetResponse.presets.find((item) => item.id === "opencode-go") ??
            presetResponse.presets[0];
          setForm({
            provider: chosen?.id ?? "opencode-go",
            base_url: chosen?.base_url ?? "",
            model: chosen?.default_model ?? "",
            api_key: "",
            timeout_s: "60",
            temperature: "",
            max_tokens: ""
          });
        }
      } catch (caught: any) {
        setError(caught?.message || "加载模型配置失败");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  async function refreshConfigs(preferId?: string) {
    const response = await api.configs();
    setConfigs(response.configs);
    return response.configs.find((item) => item.id === preferId) ?? response.configs[0];
  }

  function chooseConfig(config: ModelConfigItem) {
    setSelectedId(config.id);
    setForm(formFromConfig(config));
    setConnectionResult(null);
    setToolsResult(null);
    setModelOptions([]);
    setModelFetchMessage("");
    setError("");
  }

  function onProviderChange(providerId: string) {
    const nextPreset = presets.find((item) => item.id === providerId);
    setForm((previous) => ({
      ...previous,
      provider: providerId,
      base_url: nextPreset?.base_url ?? "",
      model: nextPreset?.default_model ?? "",
      api_key: ""
    }));
    setConnectionResult(null);
    setToolsResult(null);
    setModelOptions([]);
    setModelFetchMessage("");
    setError("");
  }

  function buildPayload(includeConfigId: boolean): Record<string, unknown> | null {
    const timeout = Number(form.timeout_s);
    if (!form.base_url.trim()) {
      setError("请填写 API Base URL。");
      return null;
    }
    if (!form.model.trim()) {
      setError("请填写模型名称。");
      return null;
    }
    if (!Number.isFinite(timeout) || timeout < 5 || timeout > 120) {
      setError("请求超时需在 5 到 120 秒之间。");
      return null;
    }
    if (form.temperature.trim() !== "") {
      const temperature = Number(form.temperature);
      if (!Number.isFinite(temperature) || temperature < 0 || temperature > 2) {
        setError("温度需在 0 到 2 之间。");
        return null;
      }
    }
    if (form.max_tokens.trim() !== "") {
      const maxTokens = Number(form.max_tokens);
      if (!Number.isInteger(maxTokens) || maxTokens < 1 || maxTokens > 100000) {
        setError("最大输出长度需为正整数，且不超过 100000。");
        return null;
      }
    }
    const payload: Record<string, unknown> = {
      provider: form.provider,
      base_url: form.base_url.trim(),
      model: form.model.trim(),
      api_key: form.api_key.trim() ? form.api_key.trim() : null,
      timeout_s: timeout,
      temperature: form.temperature.trim() === "" ? null : Number(form.temperature),
      max_tokens: form.max_tokens.trim() === "" ? null : Number(form.max_tokens)
    };
    if (includeConfigId && selectedId) payload.config_id = selectedId;
    return payload;
  }

  async function saveConfig() {
    setError("");
    const payload = buildPayload(false);
    if (!payload) return;
    setSaving(true);
    try {
      const response = selectedId
        ? await api.updateConfig(selectedId, payload)
        : await api.createConfig(payload);
      const saved = response.config;
      setSelectedId(saved.id);
      const configsNow = await refreshConfigs(saved.id);
      const active = configsNow ?? saved;
      setConfigs((previous) => {
        const exists = previous.some((item) => item.id === saved.id);
        return exists
          ? previous.map((item) => (item.id === saved.id ? saved : item))
          : [...previous, saved];
      });
      setForm(formFromConfig(saved));
      setConnectionResult(null);
      setToolsResult(null);
      setModelOptions([]);
      setModelFetchMessage("");
      messageApi.success(`已保存「${active?.preset_name ?? saved.preset_name}」配置，密钥输入框已清空`);
    } catch (caught: any) {
      setError(caught?.message || "保存失败");
    } finally {
      setSaving(false);
    }
  }

  async function removeConfig() {
    if (!selectedId || !selectedConfig) return;
    if (!window.confirm(`删除配置「${selectedConfig.preset_name} · ${selectedConfig.model}」？`)) {
      return;
    }
    setError("");
    try {
      await api.deleteConfig(selectedId);
      const remaining = await refreshConfigs();
      if (remaining) {
        chooseConfig(remaining);
      } else {
        resetNewForm();
      }
      messageApi.success("配置已删除");
    } catch (caught: any) {
      setError(caught?.message || "删除失败");
    }
  }

  async function runConnectionTest() {
    setError("");
    setConnectionResult(null);
    const payload = buildPayload(true);
    if (!payload) return;
    setTestingConnection(true);
    try {
      const result = await api.testConnection(payload);
      setConnectionResult(result);
    } catch (caught: any) {
      setError(caught?.message || "连接检测失败");
    } finally {
      setTestingConnection(false);
    }
  }

  async function runToolsTest() {
    setError("");
    setToolsResult(null);
    const payload = buildPayload(true);
    if (!payload) return;
    setTestingTools(true);
    try {
      const result = await api.testTools(payload);
      setToolsResult(result);
    } catch (caught: any) {
      setError(caught?.message || "工具调用检测失败");
    } finally {
      setTestingTools(false);
    }
  }

  async function fetchModelList() {
    setError("");
    setModelOptions([]);
    setModelFetchMessage("");
    const payload = buildPayload(true);
    if (!payload) return;
    setFetchingModels(true);
    try {
      const result = await api.models(payload);
      if (result.ok) {
        setModelOptions(result.models);
        setModelFetchMessage(
          result.models.length ? "" : "接口没有返回可用模型，请手动填写模型名称。"
        );
      } else {
        setModelFetchMessage(
          `${result.error?.message || "获取模型列表失败"}，请手动填写模型名称。`
        );
      }
    } catch (caught: any) {
      setModelFetchMessage(
        `${caught?.message || "获取模型列表失败"}，请手动填写模型名称。`
      );
    } finally {
      setFetchingModels(false);
    }
  }

  const baseChanged =
    Boolean(selectedConfig) &&
    selectedConfig!.base_url.replace(/\/+$/, "") !==
      form.base_url.trim().replace(/\/+$/, "");
  const timeoutLabel = preset?.verified
    ? `已实测 · ${preset.verified_at ?? ""}`
    : preset?.id === "custom"
      ? "自定义兼容接口"
      : "配置模板 · 未实测";

  return (
    <PageContainer
      title="模型配置"
      subTitle="管理模型接口、模型名称与 API Key。"
      extra={
        <Typography.Text type="secondary">
          <SafetyCertificateOutlined /> 密钥不回显 · 仅会话内存
        </Typography.Text>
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

      <Row gutter={16} align="top">
        <Col style={{ width: 320, flex: "0 0 320px" }}>
          <Card
            title="已保存配置"
            extra={
              <Button
                type="text"
                aria-label="新增配置"
                icon={<PlusOutlined />}
                onClick={() => resetNewForm()}
              />
            }
          >
            {loading ? (
              <Flex justify="center" style={{ padding: 24 }}>
                <Spin />
              </Flex>
            ) : configs.length === 0 ? (
              <Typography.Text type="secondary">
                还没有配置，在右侧填写后保存。
              </Typography.Text>
            ) : (
              <List
                dataSource={configs}
                split={false}
                renderItem={(config) => (
                  <List.Item
                    onClick={() => chooseConfig(config)}
                    style={{
                      cursor: "pointer",
                      padding: "10px 12px",
                      marginBottom: 4,
                      borderRadius: 6,
                      background: config.id === selectedId ? "#e6f4ff" : undefined
                    }}
                  >
                    <Flex vertical gap={4} style={{ width: "100%" }}>
                      <Flex justify="space-between" align="center" gap={8}>
                        <Typography.Text strong>{config.preset_name}</Typography.Text>
                        <Tag>{config.verified ? "已实测" : "模板"}</Tag>
                      </Flex>
                      <Typography.Text code style={{ fontSize: 12 }}>
                        {config.model || "未填写模型"}
                      </Typography.Text>
                      <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
                        {truncate(config.base_url.replace(/^https?:\/\//, ""), 28)}
                      </Typography.Text>
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        {keyStatusLabel(config)}
                      </Typography.Text>
                    </Flex>
                  </List.Item>
                )}
              />
            )}
            <Divider style={{ margin: "12px 0" }} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              <BookOutlined /> 仅 OpenCode Go 已通过真实 Function Calling 链路验证
            </Typography.Text>
          </Card>
        </Col>

        <Col style={{ flex: "1 1 0", minWidth: 0 }}>
          <Flex vertical gap={16}>
            <Card
              title={
                selectedId
                  ? `${selectedConfig?.preset_name ?? ""} · 编辑配置`
                  : "新建模型配置"
              }
              extra={
                selectedId && selectedConfig ? <Tag>{keyStatusLabel(selectedConfig)}</Tag> : undefined
              }
            >
              <Form layout="vertical">
                <Row gutter={16}>
                  <Col xs={24} md={12}>
                    <Form.Item label="服务商预设">
                      <Select
                        value={form.provider}
                        onChange={(value) => onProviderChange(String(value))}
                        options={presets.map((item) => ({
                          value: item.id,
                          label: item.name
                        }))}
                      />
                      {preset && (
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                          {timeoutLabel} · {preset.note}
                        </Typography.Text>
                      )}
                    </Form.Item>
                  </Col>
                  <Col xs={24} md={12}>
                    <Form.Item label="模型名称">
                      <Space.Compact style={{ width: "100%" }}>
                        <Input
                          value={form.model}
                          onChange={(event) =>
                            setForm({ ...form, model: event.target.value })
                          }
                          placeholder={preset?.default_model || "例如 deepseek-v4.1-flash"}
                          autoComplete="off"
                          spellCheck={false}
                        />
                        <Button
                          icon={<ReloadOutlined />}
                          onClick={fetchModelList}
                          loading={fetchingModels}
                        >
                          获取模型
                        </Button>
                      </Space.Compact>
                      {modelFetchMessage && (
                        <Typography.Text type="warning" style={{ fontSize: 12 }}>
                          {modelFetchMessage}
                        </Typography.Text>
                      )}
                      {modelOptions.length > 0 && (
                        <Flex wrap gap={6} style={{ marginTop: 8 }}>
                          {modelOptions.map((option) => (
                            <Button
                              key={option.id}
                              size="small"
                              type={form.model === option.id ? "primary" : "default"}
                              onClick={() => setForm({ ...form, model: option.id })}
                              title={`填入模型 ${option.id}`}
                            >
                              {option.name}
                            </Button>
                          ))}
                        </Flex>
                      )}
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        接口不支持模型列表时可直接手动填写
                      </Typography.Text>
                    </Form.Item>
                  </Col>
                  <Col span={24}>
                    <Form.Item
                      label="API Base URL"
                      extra={
                        form.provider === "opencode-go"
                          ? "OpenCode Go 接口地址固定；需要在地址变化时重新填写密钥"
                          : "支持 HTTPS，以及本机 127.0.0.1 / localhost 的 HTTP 地址"
                      }
                    >
                      <Input
                        value={form.base_url}
                        onChange={(event) =>
                          setForm({ ...form, base_url: event.target.value })
                        }
                        placeholder={preset?.base_url || "https://api.example.com/v1"}
                        readOnly={form.provider === "opencode-go"}
                        spellCheck={false}
                      />
                    </Form.Item>
                  </Col>
                  <Col span={24}>
                    <Form.Item
                      label="API Key"
                      extra="保存后输入框自动清空；读取配置只返回是否已设置，不回显密钥内容"
                    >
                      <Input.Password
                        value={form.api_key}
                        onChange={(event) =>
                          setForm({ ...form, api_key: event.target.value })
                        }
                        placeholder={
                          selectedConfig?.key_source === "session"
                            ? "已保存密钥，留空保持不变"
                            : selectedConfig?.key_source === "env"
                              ? "由环境变量提供，留空使用环境变量"
                              : selectedConfig?.key_source === "not_required"
                                ? "该接口无需密钥"
                                : "请输入 API Key"
                        }
                        autoComplete="new-password"
                        spellCheck={false}
                      />
                    </Form.Item>
                  </Col>
                </Row>
              </Form>

              {baseChanged && (
                <Alert
                  type="warning"
                  showIcon
                  style={{ marginBottom: 16 }}
                  message="接口地址已变更：保存或测试时不会沿用旧地址保存的密钥，请按需填写新的 API Key。"
                />
              )}

              <Collapse
                ghost
                defaultActiveKey={["advanced"]}
                items={[
                  {
                    key: "advanced",
                    label: "高级参数",
                    children: (
                      <Row gutter={16}>
                        <Col xs={24} md={8}>
                          <Form layout="vertical">
                            <Form.Item label="请求超时（秒）">
                              <Input
                                type="number"
                                min={5}
                                max={120}
                                value={form.timeout_s}
                                onChange={(event) =>
                                  setForm({ ...form, timeout_s: event.target.value })
                                }
                              />
                            </Form.Item>
                          </Form>
                        </Col>
                        <Col xs={24} md={8}>
                          <Form layout="vertical">
                            <Form.Item label="Temperature">
                              <Input
                                type="number"
                                step="0.1"
                                min={0}
                                max={2}
                                value={form.temperature}
                                placeholder="留空使用服务默认值"
                                onChange={(event) =>
                                  setForm({ ...form, temperature: event.target.value })
                                }
                              />
                            </Form.Item>
                          </Form>
                        </Col>
                        <Col xs={24} md={8}>
                          <Form layout="vertical">
                            <Form.Item label="最大输出长度">
                              <Input
                                type="number"
                                min={1}
                                max={100000}
                                value={form.max_tokens}
                                placeholder="留空使用服务默认值"
                                onChange={(event) =>
                                  setForm({ ...form, max_tokens: event.target.value })
                                }
                              />
                            </Form.Item>
                          </Form>
                        </Col>
                      </Row>
                    )
                  }
                ]}
              />

              <Divider style={{ margin: "16px 0" }} />
              <Flex align="center" gap={12} wrap>
                <Button
                  type="primary"
                  icon={<CheckOutlined />}
                  onClick={saveConfig}
                  loading={saving}
                >
                  {saving ? "保存中…" : "保存配置"}
                </Button>
                {selectedId && (
                  <Button danger icon={<DeleteOutlined />} onClick={removeConfig}>
                    删除配置
                  </Button>
                )}
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {selectedId
                    ? "保存后密钥输入框会清空"
                    : "保存后即可在对话页选择该配置"}
                </Typography.Text>
              </Flex>
            </Card>

            <Row gutter={16}>
              <Col xs={24} md={12}>
                <CheckPanel
                  title="测试连接"
                  icon={<SafetyCertificateOutlined />}
                  result={connectionResult}
                  busy={testingConnection}
                  onRun={runConnectionTest}
                  buttonLabel="测试连接"
                />
              </Col>
              <Col xs={24} md={12}>
                <CheckPanel
                  title="测试工具调用"
                  icon={<ThunderboltOutlined />}
                  result={toolsResult}
                  busy={testingTools}
                  onRun={runToolsTest}
                  buttonLabel="测试工具调用"
                />
              </Col>
            </Row>

            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              两种检测分开执行：连接测试只发送最小对话请求；工具调用测试会真实走完一次 Function
              Calling 往返并使用模拟数据，产生模型调用费用。
            </Typography.Text>
          </Flex>
        </Col>
      </Row>
    </PageContainer>
  );
}
