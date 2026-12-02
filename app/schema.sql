-- Inlet's own tables (database: inlet_meta).
-- The cleaned business data lives separately in the inlet_data database.

CREATE TABLE IF NOT EXISTS pipelines (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  name          VARCHAR(100) NOT NULL,
  slug          VARCHAR(64)  NOT NULL UNIQUE,
  description   VARCHAR(255),
  target_table  VARCHAR(64)  NOT NULL UNIQUE,
  current_version INT NOT NULL DEFAULT 1,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Every change to a pipeline's rules creates a new version (never overwritten).
CREATE TABLE IF NOT EXISTS contracts (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  pipeline_id   INT NOT NULL,
  version       INT NOT NULL,
  spec          JSON NOT NULL,
  change_note   VARCHAR(500),
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_version (pipeline_id, version),
  CONSTRAINT fk_contract_pipeline FOREIGN KEY (pipeline_id) REFERENCES pipelines(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- One row per file processed.
CREATE TABLE IF NOT EXISTS runs (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  pipeline_id      INT NOT NULL,
  contract_version INT,
  file_name        VARCHAR(255) NOT NULL,
  file_sha256      CHAR(64) NOT NULL,
  upload_token     VARCHAR(80),
  trigger_type     ENUM('upload','inbox') NOT NULL DEFAULT 'upload',
  status           ENUM('running','success','partial','failed','blocked','skipped','undone') NOT NULL,
  rows_read        INT NOT NULL DEFAULT 0,
  inserted         INT NOT NULL DEFAULT 0,
  updated          INT NOT NULL DEFAULT 0,
  unchanged        INT NOT NULL DEFAULT 0,
  duplicates_in_file INT NOT NULL DEFAULT 0,
  quarantined      INT NOT NULL DEFAULT 0,
  message          TEXT,
  notes            JSON,
  sql_log          JSON,
  started_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  finished_at      DATETIME,
  KEY ix_pipeline_file (pipeline_id, file_sha256),
  CONSTRAINT fk_run_pipeline FOREIGN KEY (pipeline_id) REFERENCES pipelines(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Rows that failed validation, kept with the reasons so they can be fixed.
CREATE TABLE IF NOT EXISTS quarantine (
  id           BIGINT AUTO_INCREMENT PRIMARY KEY,
  run_id       INT NOT NULL,
  source_line  INT NOT NULL,
  raw_row      JSON NOT NULL,
  errors       JSON NOT NULL,
  KEY ix_run (run_id),
  CONSTRAINT fk_quarantine_run FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Dashboard numbers per pipeline, computed by MySQL.
CREATE OR REPLACE VIEW pipeline_stats AS
SELECT p.id AS pipeline_id,
       COUNT(r.id) AS total_runs,
       COALESCE(SUM(CASE WHEN r.status <> 'undone' THEN r.inserted END), 0) AS rows_inserted,
       COALESCE(SUM(CASE WHEN r.status <> 'undone' THEN r.updated END), 0) AS rows_updated,
       COALESCE(SUM(CASE WHEN r.status <> 'undone' THEN r.quarantined END), 0) AS rows_quarantined,
       MAX(r.started_at) AS last_run_at
FROM pipelines p
LEFT JOIN runs r ON r.pipeline_id = p.id
GROUP BY p.id;
