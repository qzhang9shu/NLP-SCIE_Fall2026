import {
  Card,
  Col,
  Descriptions,
  Empty,
  Flex,
  Progress,
  Row,
  Statistic,
  Tag,
  Typography
} from "antd";

export function SeatCard({ data }: { data: any }) {
  const areas: any[] = Array.isArray(data.areas) ? data.areas : [];
  return (
    <Card
      size="small"
      className="result-card"
      title={`图书馆 ${data.floor} 楼`}
      extra={
        <Typography.Text type="secondary">
          空余 <Typography.Text strong>{data.available}</Typography.Text>
        </Typography.Text>
      }
    >
      <Row gutter={16}>
        <Col span={8}>
          <Statistic title="总座位" value={data.total} />
        </Col>
        <Col span={8}>
          <Statistic title="已占用" value={data.occupied} />
        </Col>
        <Col span={8}>
          <Statistic title="空余" value={data.available} />
        </Col>
      </Row>
      <Flex vertical gap={10} style={{ marginTop: 12 }}>
        {areas.map((area) => {
          const ratio = area.total ? Math.round((area.available / area.total) * 100) : 0;
          return (
            <div key={area.area}>
              <Flex justify="space-between" align="center" style={{ marginBottom: 2 }}>
                <Tag>{area.area} 区</Tag>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  空余 {area.available} / {area.total}
                </Typography.Text>
              </Flex>
              <Progress percent={ratio} showInfo={false} size="small" />
            </div>
          );
        })}
      </Flex>
      <Typography.Text type="secondary" style={{ display: "block", marginTop: 8, fontSize: 12 }}>
        {data.as_of
          ? `模拟快照 · 数据时间 ${String(data.as_of).replace("T", " ").slice(0, 16)}`
          : "模拟快照"}
      </Typography.Text>
    </Card>
  );
}

export function MenuCards({ data }: { data: any }) {
  const menus: any[] = Array.isArray(data.menus) ? data.menus : [];
  return (
    <Card
      size="small"
      className="result-card"
      title={`食堂菜单 · ${data.date}`}
      extra={<Tag>{menus.length} 组</Tag>}
    >
      {menus.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当天没有匹配的模拟菜单记录。" />
      ) : (
        <Descriptions
          size="small"
          column={1}
          bordered
          items={menus.map((group, index) => ({
            key: `${group.canteen}-${group.meal}-${index}`,
            label: `${group.canteen} · ${group.meal}`,
            children: (
              <Flex wrap gap={4}>
                {(group.dishes ?? []).map((dish: string, dishIndex: number) => (
                  <Tag key={`${dish}-${dishIndex}`}>{dish}</Tag>
                ))}
              </Flex>
            )
          }))}
        />
      )}
      <Typography.Text type="secondary" style={{ display: "block", marginTop: 8, fontSize: 12 }}>
        教学模拟数据 · 不代表真实供应情况
      </Typography.Text>
    </Card>
  );
}

export function resultCards(events: any[]) {
  const cards: Array<{ key: string; kind: "seat" | "menu"; data: any }> = [];
  for (const event of events) {
    if (event.type !== "tool_result" || !event.payload?.ok) continue;
    const data = event.payload.data;
    if (data && typeof data.floor === "number") {
      cards.push({ key: `seat-${event.call_id}-${event.seq}`, kind: "seat", data });
    } else if (data && Array.isArray(data.menus)) {
      cards.push({ key: `menu-${event.call_id}-${event.seq}`, kind: "menu", data });
    }
  }
  return cards;
}

export function ResultCards({ events }: { events: any[] }) {
  const cards = resultCards(events);
  if (!cards.length) return null;
  return (
    <div>
      {cards.map((card) =>
        card.kind === "seat" ? (
          <SeatCard key={card.key} data={card.data} />
        ) : (
          <MenuCards key={card.key} data={card.data} />
        )
      )}
    </div>
  );
}
