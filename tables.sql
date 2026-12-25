-- ============================================================
--  AI Gateway — MySQL Schema
--  Run this once to create the database and all tables.
--  Compatible with MySQL 5.7+ / MariaDB 10.3+
-- ============================================================

CREATE DATABASE IF NOT EXISTS ai_camera
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE ai_camera;

-- ── users ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    user_id        INT             NOT NULL AUTO_INCREMENT,
    username       VARCHAR(255)    NOT NULL,
    hashed_password VARCHAR(255)   NOT NULL,
    is_active      TINYINT(1)      NOT NULL DEFAULT 1,
    created_time   DATETIME,
    updated_time   DATETIME,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── panel_info ───────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS panel_info (
    panel_id       INT             NOT NULL AUTO_INCREMENT,
    panel_number   VARCHAR(255),
    panel_name     VARCHAR(255),
    created_time   DATETIME,
    updated_time   DATETIME,
    is_deleted     TINYINT(1)      NOT NULL DEFAULT 0,
    mac_address    VARCHAR(255),
    hardware_info  JSON,
    PRIMARY KEY (panel_id),
    UNIQUE KEY uq_panel_number (panel_number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── ai_services ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ai_services (
    ai_id           INT             NOT NULL AUTO_INCREMENT,
    ai_code         VARCHAR(255),
    ai_name         VARCHAR(255),
    ai_description  TEXT,
    is_deleted      TINYINT(1)      NOT NULL DEFAULT 0,
    created_time    DATETIME,
    updated_time    DATETIME,
    additional_info JSON,
    PRIMARY KEY (ai_id),
    UNIQUE KEY uq_ai_code (ai_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── cameras ──────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS cameras (
    camera_id    INT             NOT NULL AUTO_INCREMENT,
    camera_name  VARCHAR(255),
    ip_address   VARCHAR(255),
    rtsp_link    TEXT,
    channel_no   INT,
    camera_port  INT,
    http_port    INT,
    is_deleted   TINYINT(1)      NOT NULL DEFAULT 0,
    is_active    TINYINT(1)      NOT NULL DEFAULT 1,
    created_time DATETIME,
    updated_time DATETIME,
    camera_code  VARCHAR(255),
    PRIMARY KEY (camera_id),
    UNIQUE KEY uq_camera_code (camera_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── cloud_integration_details ────────────────────────────────
CREATE TABLE IF NOT EXISTS cloud_integration_details (
    cloud_details_id INT          NOT NULL AUTO_INCREMENT,
    cloud_name       VARCHAR(255),
    protocol         VARCHAR(50),
    server_url       TEXT,
    base_path        VARCHAR(255),
    port             INT,
    PRIMARY KEY (cloud_details_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── ai_event_mapping ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ai_event_mapping (
    ai_event_map_id INT          NOT NULL AUTO_INCREMENT,
    ai_id           INT,
    event_code      VARCHAR(255),
    event_code_2    VARCHAR(255),
    PRIMARY KEY (ai_event_map_id),
    CONSTRAINT fk_aem_ai FOREIGN KEY (ai_id) REFERENCES ai_services (ai_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── camera_configs ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS camera_configs (
    config_id            INT          NOT NULL AUTO_INCREMENT,
    camera_id            INT,
    `lines`              JSON,
    zones                JSON,
    max_occupancy        INT          NOT NULL DEFAULT 20,
    alert_cooldown       INT          NOT NULL DEFAULT 30,
    confidence_threshold JSON,
    swap_direction       TINYINT(1)   NOT NULL DEFAULT 0,
    show_direction       TINYINT(1)   NOT NULL DEFAULT 1,
    updated_time         DATETIME,
    PRIMARY KEY (config_id),
    UNIQUE KEY uq_config_camera (camera_id),
    CONSTRAINT fk_cc_camera FOREIGN KEY (camera_id) REFERENCES cameras (camera_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── ai_camera_mapping ────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ai_camera_mapping (
    ai_cam_map_id      INT          NOT NULL AUTO_INCREMENT,
    ai_id              INT,
    camera_id          INT,
    cloud_push_enabled TINYINT(1)   NOT NULL DEFAULT 0,
    cloud_details_id   INT,
    PRIMARY KEY (ai_cam_map_id),
    CONSTRAINT fk_acm_ai     FOREIGN KEY (ai_id)            REFERENCES ai_services             (ai_id)            ON DELETE CASCADE,
    CONSTRAINT fk_acm_camera FOREIGN KEY (camera_id)        REFERENCES cameras                 (camera_id)        ON DELETE CASCADE,
    CONSTRAINT fk_acm_cloud  FOREIGN KEY (cloud_details_id) REFERENCES cloud_integration_details (cloud_details_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── ai_events_transactions ───────────────────────────────────
CREATE TABLE IF NOT EXISTS ai_events_transactions (
    event_id       INT             NOT NULL AUTO_INCREMENT,
    ai_id          INT,
    camera_id      INT,
    channel_no     INT,
    camera_code    VARCHAR(255),
    ai_event_code  VARCHAR(255),
    created_time   DATETIME,
    is_cloud_push  TINYINT(1)      NOT NULL DEFAULT 0,
    PRIMARY KEY (event_id),
    CONSTRAINT fk_aet_ai     FOREIGN KEY (ai_id)     REFERENCES ai_services (ai_id)  ON DELETE SET NULL,
    CONSTRAINT fk_aet_camera FOREIGN KEY (camera_id) REFERENCES cameras     (camera_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── occupancy_alerts ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS occupancy_alerts (
    alert_id       INT             NOT NULL AUTO_INCREMENT,
    camera_id      INT             NOT NULL,
    camera_code    VARCHAR(255),
    occupancy      INT             NOT NULL,
    max_occupancy  INT             NOT NULL,
    resolved       TINYINT(1)      NOT NULL DEFAULT 0,
    created_time   DATETIME,
    resolved_time  DATETIME,
    PRIMARY KEY (alert_id),
    CONSTRAINT fk_oa_camera FOREIGN KEY (camera_id) REFERENCES cameras (camera_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── zone_alerts ───────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS zone_alerts (
    alert_id       INT             NOT NULL AUTO_INCREMENT,
    camera_id      INT             NOT NULL,
    camera_code    VARCHAR(255),
    zone_name      VARCHAR(255),
    ai_event_code  VARCHAR(255),
    resolved       TINYINT(1)      NOT NULL DEFAULT 0,
    created_time   DATETIME,
    resolved_time  DATETIME,
    PRIMARY KEY (alert_id),
    CONSTRAINT fk_za_camera FOREIGN KEY (camera_id) REFERENCES cameras (camera_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── schedule_configs ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schedule_configs (
    schedule_id    INT             NOT NULL AUTO_INCREMENT,
    name           VARCHAR(255)    NOT NULL,
    start_time     VARCHAR(8)      NOT NULL,
    end_time       VARCHAR(8)      NOT NULL,
    days           JSON,
    camera_ids     JSON,
    enabled        TINYINT(1)      NOT NULL DEFAULT 1,
    created_time   DATETIME,
    updated_time   DATETIME,
    PRIMARY KEY (schedule_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── schedule_alerts ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schedule_alerts (
    alert_id       INT             NOT NULL AUTO_INCREMENT,
    schedule_id    INT,
    camera_id      INT             NOT NULL,
    camera_code    VARCHAR(255),
    ai_event_code  VARCHAR(255),
    schedule_name  VARCHAR(255),
    resolved       TINYINT(1)      NOT NULL DEFAULT 0,
    created_time   DATETIME,
    resolved_time  DATETIME,
    PRIMARY KEY (alert_id),
    CONSTRAINT fk_sa_camera   FOREIGN KEY (camera_id)   REFERENCES cameras          (camera_id)   ON DELETE CASCADE,
    CONSTRAINT fk_sa_schedule FOREIGN KEY (schedule_id) REFERENCES schedule_configs (schedule_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

