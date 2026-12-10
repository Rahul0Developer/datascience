"""RetailFlow: retail data quality & analytics pipeline (Bronze/Silver/Gold).

Package layout:
    retailflow.config        -- typed settings loaded from config/pipeline.toml + env
    retailflow.ingestion     -- source readers, batch identity, Bronze writer
    retailflow.cleaning      -- normalization to canonical Silver schema
    retailflow.validation    -- rule engine -> valid / quarantine frames
    retailflow.gold          -- analytics tables (facts, dims, summaries)
    retailflow.quality_report-- measured DQ metrics per run/batch
    retailflow.pipeline      -- orchestration entrypoint (python -m retailflow.pipeline)
    retailflow.logging_conf  -- structured logging setup
"""

__version__ = "0.1.0"
