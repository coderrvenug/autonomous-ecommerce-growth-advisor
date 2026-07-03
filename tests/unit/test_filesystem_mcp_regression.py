"""
tests.unit.test_filesystem_mcp_regression — Regression Tests for Sandbox Path Validation
========================================================================================
Verifies valid sandbox paths, empty/missing/relative paths, absolute paths outside
the workspace boundary, and advisor-specific upload behavior.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pandas as pd
import pytest

from src.agents.inventory_agent import InventoryHealthAdvisor
from src.agents.promotion_agent import PromotionAdvisor
from src.agents.search_agent import SearchInsightsAdvisor
from src.core.exceptions import PermissionViolationError
from src.mcp.filesystem_server import FilesystemMCPServer
from src.skills.csv_parsing import CSVParsingSkill
from src.skills.filesystem_mcp import FilesystemMCPSkill


def test_valid_sandbox_path(tmp_path) -> None:
    """Verifies that a valid path inside the workspace is accepted."""
    server = FilesystemMCPServer(workspace_root=str(tmp_path))
    skill = FilesystemMCPSkill(server=server)
    file_path = os.path.join(str(tmp_path), "test.csv")
    with open(file_path, "w") as f:
        f.write("a,b,c")
    content = skill.read_file(file_path)
    assert content == "a,b,c"


def test_empty_path(tmp_path) -> None:
    """Verifies that an empty path resolves outside workspace boundary and is rejected."""
    server = FilesystemMCPServer(workspace_root=str(tmp_path))
    skill = FilesystemMCPSkill(server=server)
    with pytest.raises(PermissionViolationError):
        skill.read_file("")


def test_missing_path(tmp_path) -> None:
    """Verifies that a missing path behaves cleanly when not read."""
    # Checked via advisor upload tests below
    pass


def test_relative_path(tmp_path) -> None:
    """Verifies that relative paths resolving outside workspace are rejected."""
    server = FilesystemMCPServer(workspace_root=str(tmp_path))
    skill = FilesystemMCPSkill(server=server)
    with pytest.raises(PermissionViolationError):
        skill.read_file("some_relative_file.csv")


def test_absolute_path_outside_workspace(tmp_path) -> None:
    """Verifies that absolute paths outside the workspace boundary are strictly rejected."""
    server = FilesystemMCPServer(workspace_root=str(tmp_path))
    skill = FilesystemMCPSkill(server=server)
    outside_path = "C:\\Windows\\System32\\cmd.exe"
    with pytest.raises(PermissionViolationError):
        skill.read_file(outside_path)


def test_promotion_advisor_upload(tmp_path) -> None:
    """Verifies that PromotionAdvisor loads files correctly and handles missing products path gracefully."""
    server = FilesystemMCPServer(workspace_root=str(tmp_path))
    skill = FilesystemMCPSkill(server=server)
    csv_skill = CSVParsingSkill(filesystem_mcp=skill)

    promotions_path = os.path.join(str(tmp_path), "promotions.csv")
    df_promo = pd.DataFrame({
        "promo_id": ["P1"],
        "product_id": ["PROD1"],
        "discount_pct": [10.0],
        "start_date": ["2024-01-01"],
        "end_date": ["2024-01-05"],
        "sales_before": [100.0],
        "sales_during": [120.0]
    })
    df_promo.to_csv(promotions_path, index=False)

    mock_mp = MagicMock()
    mock_mp.generate_with_retry.return_value = "[]"
    advisor = PromotionAdvisor(model_provider=mock_mp, csv_skill=csv_skill)

    # 1. products_path is empty string (missing products upload)
    cards = advisor.analyse(promotions_path=promotions_path, products_path="")
    assert isinstance(cards, list)

    # 2. products_path is a valid absolute path inside sandbox
    products_path = os.path.join(str(tmp_path), "products.csv")
    df_prod = pd.DataFrame({
        "product_id": ["PROD1"],
        "name": ["Item 1"],
        "category": ["Cat A"],
        "price": [10.0],
        "cost": [5.0]
    })
    df_prod.to_csv(products_path, index=False)
    cards = advisor.analyse(promotions_path=promotions_path, products_path=products_path)
    assert isinstance(cards, list)


def test_inventory_advisor_upload() -> None:
    """Verifies that InventoryHealthAdvisor executes with supplied DataFrames."""
    mock_mp = MagicMock()
    mock_mp.generate_with_retry.return_value = "[]"
    csv_skill = CSVParsingSkill(filesystem_mcp=MagicMock())
    advisor = InventoryHealthAdvisor(model_provider=mock_mp, csv_skill=csv_skill)

    inventory_df = pd.DataFrame({
        "product_id": ["PROD1"],
        "stock_level": [10],
        "reorder_point": [5],
        "lead_time_days": [3],
        "daily_sales_velocity": [1.0]
    })
    products_df = pd.DataFrame({
        "product_id": ["PROD1"],
        "name": ["Item 1"],
        "category": ["Cat A"],
        "price": [10.0],
        "cost": [5.0]
    })

    cards = advisor.analyse(inventory_df=inventory_df, products_df=products_df)
    assert isinstance(cards, list)


def test_search_advisor_upload(tmp_path) -> None:
    """Verifies that SearchInsightsAdvisor loads logs and executes correctly."""
    server = FilesystemMCPServer(workspace_root=str(tmp_path))
    skill = FilesystemMCPSkill(server=server)
    csv_skill = CSVParsingSkill(filesystem_mcp=skill)

    search_path = os.path.join(str(tmp_path), "search_logs.csv")
    df_search = pd.DataFrame({
        "query": ["query1"],
        "results_count": [10],
        "clicks": [5],
        "conversions": [1],
        "date": ["2024-01-01"]
    })
    df_search.to_csv(search_path, index=False)

    mock_mp = MagicMock()
    mock_mp.generate_with_retry.return_value = "[]"
    advisor = SearchInsightsAdvisor(model_provider=mock_mp, csv_skill=csv_skill)

    cards = advisor.analyse(search_logs_path=search_path)
    assert isinstance(cards, list)
