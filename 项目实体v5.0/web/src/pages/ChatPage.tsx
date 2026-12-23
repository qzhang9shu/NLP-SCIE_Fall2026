import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  Alert,
  App as AntdApp,
  Avatar,
  Button,
  Card,
  Empty,
  Flex,
  Select,
  Space,
  Spin,
  Typography
} from "antd";
import {
  BookOutlined,
  DeleteOutlined,
  MessageOutlined,
  PlusOutlined,
  SettingOutlined
} from "@ant-design/icons";
import { Bubble, Conversations, Prompts, Sender, Welcome } from "@ant-design/x";
import type { BubbleItemType } from "@ant-design/x";
import { api, streamMessage } from "../api";
import type {
  ConversationSummary,
  ModelConfigItem,
  TraceEvent,
  Turn
} from "../types";
import { ProcessPanel } from "../components/EventViews";
import { ResultCards } from "../components/DataViews";
import { formatMs, shortId } from "../format";

const QUICK_PROMPTS = [
  "图书馆三楼还有空位吗？",
  "今天一食堂午餐有什么？",
  "图书馆五楼A区还有空位吗？",
  "图书馆十楼还有空位吗？"
];

function inlineText(text: string, keyPrefix: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={`${keyPrefix}-${index}`}>{part.slice(2, -2)}</strong>;
    }
    return <span key={`${keyPrefix}-${index}`}>{part}</span>;
  });
}

function RichText({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <div>
      {lines.map((line, index) => {
        const trimmed = line.trim();
        if (!trimmed) return <div className="rich-gap" key={index} />;
        if (trimmed.startsWith("- ")) {
          return (
            <div className="rich-bullet" key={index}>
              <span>•</span>
              <span>{inlineText(trimmed.slice(2), `l${index}`)}</span>
            </div>
          );
        }
        return <p key={index} style={{ margin: 0 }}>{inlineText(line, `l${index}`)}</p>;
      })}
    </div>
  );
}

export default function ChatPage() {
  const { message: messageApi } = AntdApp.useApp();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [configs, setConfigs] = useState<ModelConfigItem[]>([]);
  const [configId, setConfigId] = useState("");
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [pendingQuestion, setPendingQuestion] = useState("");
  const [liveEvents, setLiveEvents] = useState<TraceEvent[]>([]);
  const [initializing, setInitializing] = useState(true);
  const messagesRef = useRef<HTMLDivElement | null>(null);

  const selectedConfig = useMemo(
    () => configs.find((config) => config.id === configId),
    [configs, configId]
  );
  const missingKey =
    selectedConfig &&
    selectedConfig.requires_key &&
    !selectedConfig.has_key &&
    selectedConfig.key_source === "none";

  const bubbleItems = useMemo<BubbleItemType[]>(() => {
    const items: BubbleItemType[] = [];
    turns.forEach((turn, index) => {
      const toolCalls = turn.events.filter((event) => event.type === "tool_call").length;
      const maxElapsed = turn.events.reduce((max, event) => Math.max(max, event.elapsed_ms), 0);
      items.push({
        key: `${turn.trace_id}-${index}-user`,
        role: "user",
        content: turn.question
      });
      items.push({
        key: `${turn.trace_id}-${index}-assistant`,
        role: "ai",
        content: (
          <>
            <ResultCards events={turn.events} />
            <RichText text={turn.answer} />
          </>
        ),
        footer: (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {toolCalls} 次工具调用 · {formatMs(maxElapsed)} · trace {shortId(turn.trace_id, 8)}
          </Typography.Text>
        )
      });
    });
    if (pendingQuestion) {
      items.push({ key: "pending-user", role: "user", content: pendingQuestion });
      if (streaming) {
        items.push({
          key: "pending-assistant",
          role: "ai",
          content: "正在思考与调用工具…",
          loading: true
        });
      }
    }
    return items;
  }, [turns, pendingQuestion, streaming]);

  useEffect(() => {
    const node = messagesRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [bubbleItems]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [configResponse, conversationResponse] = await Promise.all([
          api.configs(),
          api.conversations()
        ]);
        if (cancelled) return;
        const loadedConfigs = configResponse.configs;
        setConfigs(loadedConfigs);
        const savedConfig = localStorage.getItem("campus.config") ?? "";
        const chosenConfig =
          loadedConfigs.find((item) => item.id === savedConfig)?.id ??
          loadedConfigs.find((item) => item.has_key || item.key_source === "not_required")?.id ??
          loadedConfigs[0]?.id ??
          "";
        setConfigId(chosenConfig);

        let list = conversationResponse.conversations;
        const savedConversation = sessionStorage.getItem("campus.conversation") ?? "";
        let active = list.find((item) => item.id === savedConversation)?.id ?? list[0]?.id ?? "";
        if (!active) {
          const created = await api.createConversation();
          if (cancelled) return;
          const summary: ConversationSummary = {
            id: created.conversation.id,
            title: created.conversation.title,
            created_at: created.conversation.created_at,
            updated_at: created.conversation.updated_at,
            turn_count: 0
          };
          list = [summary, ...list];
          active = summary.id;
        }
        setConversations(list);
        setActiveId(active);
        sessionStorage.setItem("campus.conversation", active);
        const detail = await api.conversation(active);
        if (cancelled) return;
        setTurns(detail.conversation.turns);
        const last = detail.conversation.turns[detail.conversation.turns.length - 1];
        setLiveEvents(last ? last.events : []);
      } catch (error: any) {
        if (!cancelled) messageApi.error(error?.message || "加载对话失败");
      } finally {
        if (!cancelled) setInitializing(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function openConversation(id: string) {
    if (streaming || id === activeId) return;
    try {
      const detail = await api.conversation(id);
      setActiveId(id);
      sessionStorage.setItem("campus.conversation", id);
      setTurns(detail.conversation.turns);
      const last = detail.conversation.turns[detail.conversation.turns.length - 1];
      setLiveEvents(last ? last.events : []);
      setPendingQuestion("");
    } catch (error: any) {
      messageApi.error(error?.message || "加载对话失败");
    }
  }

  async function createConversation() {
    if (streaming) return;
    if (activeId && turns.length === 0 && !pendingQuestion) return;
    try {
      const created = await api.createConversation();
      const summary: ConversationSummary = {
        id: created.conversation.id,
        title: created.conversation.title,
        created_at: created.conversation.created_at,
        updated_at: created.conversation.updated_at,
        turn_count: 0
      };
      setConversations((previous) => [summary, ...previous]);
      setActiveId(summary.id);
      sessionStorage.setItem("campus.conversation", summary.id);
      setTurns([]);
      setLiveEvents([]);
      setPendingQuestion("");
      setInput("");
    } catch (error: any) {
      messageApi.error(error?.message || "新建对话失败");
    }
  }

  async function removeConversation(id: string) {
    if (streaming) return;
    if (!window.confirm("删除这条对话记录？")) return;
    try {
      await api.deleteConversation(id);
      const remaining = conversations.filter((item) => item.id !== id);
      setConversations(remaining);
      if (id === activeId) {
        if (remaining.length > 0) {
          const next = remaining[0].id;
          await openConversation(next);
        } else {
          const created = await api.createConversation();
          const summary: ConversationSummary = {
            id: created.conversation.id,
            title: created.conversation.title,
            created_at: created.conversation.created_at,
            updated_at: created.conversation.updated_at,
            turn_count: 0
          };
          setConversations([summary]);
          setActiveId(summary.id);
          sessionStorage.setItem("campus.conversation", summary.id);
          setTurns([]);
          setLiveEvents([]);
        }
      }
    } catch (error: any) {
      messageApi.error(error?.message || "删除失败");
    }
  }

  function changeConfig(value: string) {
    setConfigId(value);
    localStorage.setItem("campus.config", value);
  }

  async function send(override?: string) {
    const text = (override ?? input).trim();
    if (!text || streaming) return;
    if (!activeId) return;
    if (!configId) {
      messageApi.error("请先在模型配置中创建并选择一个模型配置。");
      return;
    }
    setStreaming(true);
    setInput("");
    setPendingQuestion(text);
    setLiveEvents([]);
    const turnEvents: TraceEvent[] = [];
    try {
      await streamMessage(
        activeId,
        { message: text, config_id: configId },
        {
          onTrace: (event) => {
            turnEvents.push(event);
            setLiveEvents([...turnEvents]);
          },
          onEnd: (data) => {
            const turn: Turn = {
              question: text,
              answer: String(data.answer ?? ""),
              events: [...turnEvents],
              trace_id: data.trace_id,
              config_id: data.config_id
            };
            setTurns((previous) => [...previous, turn]);
            setPendingQuestion("");
            setLiveEvents([...turnEvents]);
          },
          onError: (data) => {
            setPendingQuestion("");
            setLiveEvents([...turnEvents]);
            messageApi.error(data?.message || "本次回答未完成，请稍后重试。");
          }
        }
      );
    } catch (error: any) {
      setPendingQuestion("");
      messageApi.error(error?.message || "请求失败，请稍后重试。");
    } finally {
      setStreaming(false);
      try {
        const updated = await api.conversations();
        setConversations(updated.conversations);
      } catch {
        /* ignore summary refresh failure */
      }
    }
  }

  return (
    <div className="chat-page">
      <div className="chat-grid">
        <Card
          className="chat-panel"
          title="对话记录"
          extra={
            <Button
              type="text"
              icon={<PlusOutlined />}
              title="新建对话"
              onClick={createConversation}
              disabled={streaming}
            />
          }
          styles={{
            body: { padding: 0, flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }
          }}
        >
          <div className="chat-conversations">
            <Conversations
              items={conversations.map((conversation) => ({
                key: conversation.id,
                icon: <MessageOutlined />,
                label: (
                  <Flex justify="space-between" align="center" gap={8}>
                    <Typography.Text ellipsis style={{ maxWidth: 130 }}>
                      {conversation.title || "新对话"}
                    </Typography.Text>
                    <Button
                      type="text"
                      size="small"
                      danger
                      icon={<DeleteOutlined />}
                      disabled={streaming}
                      onClick={(event) => {
                        event.stopPropagation();
                        removeConversation(conversation.id);
                      }}
                    />
                  </Flex>
                )
              }))}
              activeKey={activeId}
              onActiveChange={(key) => openConversation(String(key))}
            />
            {conversations.length === 0 && (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有对话" />
            )}
          </div>
        </Card>

        <Card
          className="chat-panel"
          title={
            <Space size={8}>
              <Avatar size={28} style={{ backgroundColor: "#1677ff" }} icon={<BookOutlined />} />
              <span>校园智能助手</span>
            </Space>
          }
          extra={
            <Space size={8}>
              <Select
                aria-label="选择模型"
                value={configId || undefined}
                style={{ width: 240 }}
                disabled={streaming}
                placeholder="未配置模型"
                onChange={changeConfig}
                options={configs.map((config) => ({
                  value: config.id,
                  label: `${config.preset_name} · ${config.model || "未填写模型"}`
                }))}
              />
              <Button type="text" icon={<SettingOutlined />} href="#/settings">
                模型配置
              </Button>
            </Space>
          }
          styles={{
            body: { padding: 0, flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }
          }}
        >
          {missingKey && (
            <Alert
              type="warning"
              showIcon
              style={{ borderRadius: 0 }}
              message={
                <span>
                  当前配置缺少 API Key，请先 <a href="#/settings">前往模型配置</a> 填写后再提问。
                </span>
              }
            />
          )}
          {initializing ? (
            <Flex align="center" justify="center" style={{ flex: 1 }}>
              <Spin tip="正在载入对话与配置…" />
            </Flex>
          ) : (
            <>
              <div className="chat-messages" ref={messagesRef}>
                {turns.length === 0 && !pendingQuestion ? (
                  <div className="chat-welcome">
                    <Welcome
                      variant="borderless"
                      icon={<BookOutlined style={{ fontSize: 40, color: "#1677ff" }} />}
                      title="输入问题开始查询"
                      description="可以问图书馆座位空位或食堂菜单，回答会注明数据来自本地模拟快照。"
                    />
                    <Prompts
                      title="试试这些问题"
                      wrap
                      items={QUICK_PROMPTS.map((prompt, index) => ({
                        key: String(index),
                        label: prompt
                      }))}
                      onItemClick={({ data }) => send(String(data.label))}
                    />
                  </div>
                ) : (
                  <Bubble.List
                    autoScroll
                    items={bubbleItems}
                    role={{
                      ai: {
                        placement: "start",
                        variant: "borderless",
                        avatar: (
                          <Avatar
                            size={28}
                            style={{ backgroundColor: "#1677ff" }}
                            icon={<BookOutlined />}
                          />
                        )
                      },
                      user: { placement: "end" }
                    }}
                  />
                )}
              </div>
              <div className="chat-composer">
                <Sender
                  value={input}
                  onChange={(value) => setInput(value)}
                  onSubmit={(value) => send(value)}
                  loading={streaming}
                  placeholder="输入问题，例如：图书馆三楼还有空位吗？"
                  autoSize={{ minRows: 1, maxRows: 4 }}
                  disabled={!activeId}
                />
                <Typography.Text
                  type="secondary"
                  style={{ display: "block", marginTop: 6, fontSize: 12 }}
                >
                  Enter 发送 · Shift + Enter 换行
                </Typography.Text>
              </div>
            </>
          )}
        </Card>

        <ProcessPanel events={liveEvents} busy={streaming} pendingQuestion={pendingQuestion} />
      </div>
    </div>
  );
}
