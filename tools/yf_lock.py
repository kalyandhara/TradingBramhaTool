"""One process-wide lock for single-symbol `yf.download` calls.

Before 1.6.0 yfinance kept every download's frames in one module-level dict, so two
threads downloading at once could each receive the other's stock. That is the likely
cause of five Opportunity runs (2026-08-03 .. 08-14) storing other stocks' prices;
1.6.0, installed 2026-08-22, gives each call its own storage. The lock stays because
requirements_pipeline.txt still allows older versions.
"""
import threading

YF_LOCK = threading.Lock()
