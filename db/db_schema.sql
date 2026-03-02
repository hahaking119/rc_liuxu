-- MySQL DDL for `notifications` table

CREATE TABLE IF NOT EXISTS `notifications` (
  `id`              varchar(36)  NOT NULL COMMENT 'notification_id，UUID',
  `business_name`   varchar(64)  NOT NULL COMMENT '业务方名称/标识',
  `business_id`     varchar(64)  DEFAULT NULL COMMENT '业务侧关联 ID',
  `method`          varchar(10)  NOT NULL COMMENT 'HTTP 方法',
  `url`             varchar(2048) NOT NULL COMMENT '目标 URL',
  `headers`         json         DEFAULT NULL COMMENT '请求头（JSON）',
  `body`            text         DEFAULT NULL COMMENT '请求体',
  `body_encoding`   varchar(16)  DEFAULT NULL COMMENT '请求体编码，如 base64',
  `status`          varchar(20)  NOT NULL DEFAULT 'pending' COMMENT 'pending/delivering/success/failed/dead',
  `retry_policy`    json         DEFAULT NULL COMMENT '重试策略 JSON',
  `max_retries`     int          NOT NULL DEFAULT 3 COMMENT '最大重试次数',
  `retry_count`     int          NOT NULL DEFAULT 0 COMMENT '当前已重试次数',
  `next_retry_at`   datetime(6)  DEFAULT NULL COMMENT '下次可重试时间',
  `last_attempt_at` datetime(6)  DEFAULT NULL COMMENT '最近一次投递时间',
  `last_http_status` int         DEFAULT NULL COMMENT '最近一次 HTTP 状态码',
  `last_error`      text         DEFAULT NULL COMMENT '最近一次错误信息',
  `created_at`      datetime(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '创建时间',
  `updated_at`      datetime(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6) COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uniq_business_name_id` (`business_name`, `business_id`),
  KEY `idx_notifications_status_next_retry` (`status`, `next_retry_at`),
  KEY `idx_notifications_business_id` (`business_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

