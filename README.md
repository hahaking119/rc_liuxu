# 系统概述
— 请设计并实现一个内部代理服务，接收其他服务提交的外部HTTP通知请求，并尽可能可靠地投递到目标地址。
# 需求描述
企业内部多个业务系统在关键事件发生时，需要调用外部系统供应商提供的HTTP(HTTPS) API进行通知。例如：
- 用户通过第三方广告系统引流并成功注册后，通知对应的广告系统
- 用户订阅付款成功后，通知 CRM 系统更改 Contact 状态
- 用户购买商品后，通知库存系统进行库存变更

不同供应商的 API：
- 请求地址不同
- Header / Body 格式不同

业务系统本身：
- 不需要关心外部 API 的返回值
- 只需确保通知请求能够被稳定、可靠地送达

# 设计说明要求
在你的设计或说明中，请明确回答以下问题：
  1. 系统边界
  。 哪些问题你选择在这个系统中解决？
  。 哪些问题你明确选择不解决？为什么？
  2. 可靠性与失败处理
  。 你选择的通知投递语义是什么？（例如：至少一次、其他）
  。 在外部系统失败或长期不可用的情况下，你的处理策略是什么？
  3. 取含与演进
  。 在AI的方案建议中，你认为哪些设计是“过度的”，并选择不采纳？
  。 如果这是一个第一版系统，未来流量或复杂度显著增长时，你会如何演进？

==========================================================
# 目标
通知系统，可靠稳定，可用性高，扩展性好

# MVP版系统设计 

### 原则

1. 在调研基础上进行需求分析和技术方案设计，需要了解内部系统当前策略、重试机制。
2. 通知服务的核心在于：
- 业务统一接口
- 消息接收与存储
- 消息投递与重试
- 消息标记与清理
- 监控与告警
3. MVP阶段
- 核心流程为主，系统能力做优先级
- 通过水平扩展 接收层 + 投递层
4. 后续业务增长，通过引入存储分库分表、多topic消息队列或集群消费。

## 问题1：系统边界

### 解决的问题

| 问题 | 方案 |
|-|-|
| 统一通知接收接口 | 核心需求，统一收口 |
| 供应商API格式不同 | 业务更理解调用内容，通知系统采用透传机制，业务系统传入url+header+body，本系统不做改动，降低理解成本 |
| 供应商异常通知丢失 | 建立持久化机制 + 重试机制 |
| 供应商调用耗时 | 异步处理，立即返回 notification_id，由worker负责消息发送 |
| 无法追踪结果 | 提供状态查询接口 notification_id 或者 business_name + business_id |
| 幂等性 | 防止业务重复调用，通过 business_name + business_id |

### 不解决的问题及原因

| 不做 | 原因 |
|-|-|
| 供应商认证管理 | 业务系统负责鉴权机制 |
| 供应商格式转换 | 业务系统更了解目标格式 |
| 供应商返回值处理 | 需求明确说明业务系统不关心返回值 |
| 多租户/权限控制 | MVP阶段不需要，增加复杂度，后续可结合实际成本用量来评估，MVP设计可引入 business_name 预留 |
| 限流/熔断 | MVP 阶段暂不实现，可在演进中加入 |
| 批量请求 | 单条发送为主，需求不明确 |

---

## 问题2：可靠性与失败处理

### 投递语义：至少一次

1. 消息持久化
2. 业务可容忍重复
3. 丢失代价大于重复
4. 幂等去重

### 失败处理策略

| 错误类型 | 处理 |
|-|-|
| 2xx | 成功 |
| 4xx | 不重试，调用方/参数问题，标记失败 |
| 5xx/超时 | 重试机制(指数退避、系统默认)、业务调用提供 |
| 重试失败 | 标记 failed，死信 |

---

## 问题3：取舍与演进

### 不采纳的"AI设计"

| AI设计 | 不采纳原因 |
|-|-|
| 业务部门鉴权 | 耗时长，而且属于公司内部，可信度较高，可后期考虑系统预留参数 |
| 供应商配置管理，业务传入 config_name + body | 系统不考虑，过度设计，需要持续维护，供应商修改，业务系统更早感知 |
| 通知优先级 | 系统一视同仁 | 

---
# 内部 HTTP 通知代理服务

- **语言**：Python
- **Web 框架**：FastAPI
- **数据库**：MySQL
- **消息队列**：RabbitMQ
- **部署**：Docker + docker-compose

## 核心能力

- `POST /api/v1/notifications`：接收内部业务系统提交的外部 HTTP 通知请求（异步投递）
- `GET /api/v1/notifications/{id}`：查询通知投递状态

---

## 系统架构图

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 业务系统 (注册/支付/订单等)                                                                  │
└───────────────────────────────┬─────────────────────────────────────────────────────────┘
                                │ POST /api/v1/notifications (提交通知请求)
                                ▼
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 代理服务 API                                                                               │
│ 鉴权、校验、落库、入队 → 返回 202 + notification_id                                          │
└───────────┬─────────────────────────────────────────┬───────────────────────────────────┘
            │ 写入                                     │ 发布任务 {notification_id}
            ▼                                         ▼
┌───────────────────────┐                 ┌─────────────────────────┐
│ MySQL                  │                 │ RabbitMQ                │
│ notifications 表       │◄────────────────│ notification_tasks 队列  │
│ (持久化与状态查询)      │  读取/更新状态   └────────────┬────────────┘
└───────────────────────┘                                │ 消费
                                                         ▼
                                            ┌─────────────────────────┐
                                            │ Worker 进程             │
                                            │ 透传 HTTP 请求、重试调度  │
                                            └────────────┬────────────┘
                                                         │ HTTP 透传
                                                         ▼
                                            ┌─────────────────────────┐
                                            │ 外部供应商 HTTP(S) API   │
                                            └─────────────────────────┘
```

---

## 核心流程图

```
业务系统          代理服务 API        MySQL         RabbitMQ        Worker          外部供应商 API
   │                   │                 │               │               │                   │
   │ POST /api/v1/notifications         │               │               │                   │
   │ (business_name, url, headers, body) │               │               │                   │
   │─────────────────>│                 │               │               │                   │
   │                  │ 插入 notification (status=pending)             │                   │
   │                  │────────────────>│               │               │                   │
   │                  │ 发布 {notification_id}          │               │                   │
   │                  │────────────────────────────────>│               │                   │
   │ 202 + notification_id               │               │ 投递消息       │                   │
   │<─────────────────│                 │               │──────────────>│                   │
   │                  │                 │               │               │ 读取记录, delivering
   │                  │                 │<──────────────│               │                   │
   │                  │                 │               │ 透传 HTTP 请求 │                   │
   │                  │                 │               │               │──────────────────>│
   │                  │                 │               │               │ 2xx/4xx/5xx/超时   │
   │                  │                 │               │               │<──────────────────│
   │                  │                 │ 更新状态       │               │                   │
   │                  │                 │<──────────────│               │                   │
   │                  │                 │ (success / failed / 待重试入队) │                   │
```

---

## 快速启动

### 1. 启动容器

在项目根目录下执行：

```bash
docker-compose up --build
```

首次启动会：

- 构建应用镜像
- 启动 MySQL（端口 `3306`）、RabbitMQ（端口 `5672` / 管理界面 `15672`）
- 启动 API 服务（端口 `8000`）和 Worker

### 2. 健康检查

```bash
curl http://localhost:8000/health
```

返回：

```json
{"status":"ok"}
```

### 3. （可选）手动创建数据库表

应用启动时会通过 SQLAlchemy 自动建表；如果你想在数据库侧预先创建表结构，可在 MySQL 中执行 `db/db_schema.sql`：

```bash
docker exec -it <mysql_container_name> mysql -uappuser -papppassword notifications < /path/to/db/db_schema.sql
```

在本项目的默认 `docker-compose` 中，MySQL 容器名称通常为 `rc_liuxu-db-1`（或类似，可通过 `docker ps` 查看）。

---

## 接口说明与测试

### 1. 提交通知

- 方法：`POST`
- URL：`http://localhost:8000/api/v1/notifications`
- 头部：`Content-Type: application/json`

请求体中的 `headers` 会原样透传到供应商接口，用于供应商鉴权（如 Bearer Token、API Key 等），由业务方按供应商要求填写。

示例请求：

```bash
curl -X POST "http://localhost:8000/api/v1/notifications" \
  -H "Content-Type: application/json" \
  -d '{
    "business_name": "demo-business",
    "business_id": "order-12345",
    "method": "POST",
    "url": "https://httpbin.org/post",
    "headers": {
      "Content-Type": "application/json",
      "Authorization": "Bearer <供应商提供的 token>",
      "X-Vendor-Key": "<供应商 API Key，按需填写>"
    },
    "body": "{\"event\":\"payment.succeeded\",\"amount\":100}"
  }'
```

返回示例（202）：

```json
{
  "notification_id": "xxxx-xxxx-xxxx-xxxx",
  "status": "pending"
}
```

### 2. 查询通知状态

```bash
curl "http://localhost:8000/api/v1/notifications/<notification_id>"
```

返回示例：

```json
{
  "notification_id": "xxxx-xxxx-xxxx-xxxx",
  "business_name": "demo-business",
  "business_id": "order-12345",
  "status": "success",
  "retry_count": 0,
  "last_http_status": 200,
  "last_attempt_at": "2025-03-01T12:00:00Z",
  "created_at": "2025-03-01T11:59:58Z",
  "extra": {}
}
```

---

## 使用脚本进行接口测试

项目提供了一个简单的测试脚本：

```bash
python scripts/test_api.py
```

该脚本会：

1. 调用 `POST /api/v1/notifications` 提交一个通知（目标地址为 `https://httpbin.org/post`）
2. 短暂等待后，调用 `GET /api/v1/notifications/{id}` 查询状态并打印结果

确保在本机已经启动 `docker-compose up`，并且端口 `8000` 可访问。

---

## 配置说明（环境变量）

通过环境变量控制关键配置，默认值已在 `docker-compose.yml` 中设置：

- `APP_DB_URL`：数据库连接串（默认：`mysql+pymysql://appuser:apppassword@db:3306/notifications`）
- `APP_RABBITMQ_URL`：RabbitMQ 连接串（默认：`amqp://guest:guest@rabbitmq:5672//`）

---

# 未来演进路径

## 技术层面
- 接收层 + 投递层多实例部署，水平扩展
- 数据存储主从 + 读写分离 + 分库分表
- 消息队列集群 + 镜像队列
- 微服务架构

## 业务层面
- 死信队列与人工/运营干预
- 按目标或租户的限流与熔断策略
- 更丰富的可观测性（分布式追踪、大盘与告警），稳定性指标看板
- 对“恰好一次”或幂等投递的更强语义支持
