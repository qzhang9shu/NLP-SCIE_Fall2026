import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { App as AntdApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import xZhCN from "@ant-design/x/locale/zh_CN";
import { XProvider } from "@ant-design/x";
import { ProLayout } from "@ant-design/pro-components";
import {
  BarChartOutlined,
  FileTextOutlined,
  MessageOutlined,
  ReadOutlined,
  SettingOutlined
} from "@ant-design/icons";
import ChatPage from "./pages/ChatPage";
import TracePage from "./pages/TracePage";
import SettingsPage from "./pages/SettingsPage";
import EvaluationPage from "./pages/EvaluationPage";

type PageKey = "chat" | "traces" | "settings" | "evaluation";

const NAV: Array<{ key: PageKey; label: string; path: string; icon: ReactNode }> = [
  { key: "chat", label: "智能查询", path: "/chat", icon: <MessageOutlined /> },
  { key: "traces", label: "执行详情", path: "/traces", icon: <FileTextOutlined /> },
  { key: "settings", label: "模型配置", path: "/settings", icon: <SettingOutlined /> },
  { key: "evaluation", label: "评测中心", path: "/evaluation", icon: <BarChartOutlined /> }
];

function readPage(): PageKey {
  const raw = window.location.hash.replace(/^#\/?/, "");
  return (NAV.find((item) => item.key === raw)?.key ?? "chat") as PageKey;
}

export default function App() {
  const [page, setPage] = useState<PageKey>(readPage);

  useEffect(() => {
    if (!window.location.hash) window.location.hash = "#/chat";
    const onChange = () => setPage(readPage());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const current = NAV.find((item) => item.key === page) ?? NAV[0];

  return (
    <XProvider locale={xZhCN}>
      <ConfigProvider locale={zhCN}>
        <AntdApp>
          <ProLayout
            title="青禾智询"
            logo={<ReadOutlined />}
            layout="side"
            fixSiderbar
            headerRender={false}
            footerRender={false}
            breadcrumbRender={false}
            pageTitleRender={false}
            route={{
              path: "/",
              routes: NAV.map((item) => ({ path: item.path, name: item.label, icon: item.icon }))
            }}
            location={{ pathname: current.path }}
            menuItemRender={(item, dom) =>
              item.path ? <a href={`#${item.path}`}>{dom}</a> : dom
            }
            siderWidth={216}
            contentStyle={{ padding: 0, background: "#f5f5f5" }}
            style={{ height: "100vh" }}
          >
            {page === "chat" && <ChatPage />}
            {page === "traces" && <TracePage />}
            {page === "settings" && <SettingsPage />}
            {page === "evaluation" && <EvaluationPage />}
          </ProLayout>
        </AntdApp>
      </ConfigProvider>
    </XProvider>
  );
}
