"""
tests.unit.test_inventory_metadata — Unit Tests for Inventory Metadata Integration
=====================================================================================
Validates that the Inventory Health Advisor preprocessing pipeline and reasoning
receive and process all mandatory product metadata, use actual costs, and enrich
the context passed to the LLM without inventing values.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd

from src.agents.inventory_agent import InventoryHealthAdvisor
from src.skills.kpi_calculation import InventoryKPIs


def test_inventory_kpis_overstock_actual_cost() -> None:
    """Verify overstock calculations use actual product cost and calculate capital tied up."""
    inventory_df = pd.DataFrame({
        "product_id": ["P001"],
        "stock_level": [100],
        "reorder_point": [10],
        "lead_time_days": [5],
        "daily_sales_velocity": [1.0]
    })
    products_df = pd.DataFrame({
        "product_id": ["P001"],
        "name": ["Premium Widget"],
        "category": ["Electronics"],
        "price": [150.0],
        "cost": [75.0]
    })

    # Default overstock multiplier is 3.0 -> threshold = 30 -> excess = 70
    overstock = InventoryKPIs.find_overstock_items(inventory_df, products_df)
    assert not overstock.empty
    assert overstock.iloc[0]["excess_units"] == 70
    # capital_tied_up = 70 * 75 = 5250
    assert overstock.iloc[0]["capital_tied_up"] == 5250.0
    # holding_cost = 5250 * 0.25 = 1312.50
    assert overstock.iloc[0]["holding_cost_annual"] == 1312.50


def test_inventory_agent_receives_dataframes_and_kpis() -> None:
    """Verify that InventoryHealthAdvisor.analyse accepts DataFrames and KPI calculations."""
    inventory_df = pd.DataFrame({
        "product_id": ["P001", "P002"],
        "stock_level": [0, 500],
        "reorder_point": [10, 20],
        "lead_time_days": [5, 10],
        "daily_sales_velocity": [1.0, 2.0]
    })
    products_df = pd.DataFrame({
        "product_id": ["P001", "P002"],
        "name": ["Out of stock Widget", "Overstock Widget"],
        "category": ["Electronics", "Home"],
        "price": [100.0, 200.0],
        "cost": [40.0, 80.0]
    })

    stockouts_df = InventoryKPIs.find_stockout_items(inventory_df, products_df)
    overstock_df = InventoryKPIs.find_overstock_items(inventory_df, products_df)
    kpi_calcs = {
        "stockouts": stockouts_df,
        "overstock": overstock_df
    }

    mock_mp = MagicMock()
    mock_csv = MagicMock()
    advisor = InventoryHealthAdvisor(model_provider=mock_mp, csv_skill=mock_csv)

    with patch.object(advisor._rec_skill, "generate", return_value=[]) as mock_generate:
        advisor.analyse(inventory_df=inventory_df, products_df=products_df, kpi_calcs=kpi_calcs)

        # Verify recommendation generation was called
        mock_generate.assert_called_once()
        call_args = mock_generate.call_args[1]
        assert call_args["domain"] == "inventory"

        # Verify the details passed to the LLM contain all 9 required fields
        anomaly_data = call_args["anomaly_data"]
        assert "stockout_details" in anomaly_data
        assert "overstock_details" in anomaly_data

        # Check stockout details
        so_details = anomaly_data["stockout_details"][0]
        assert so_details["Product Name"] == "Out of stock Widget"
        assert so_details["Product ID"] == "P001"
        assert so_details["Category"] == "Electronics"
        assert so_details["Cost"] == 40.0
        assert so_details["Price"] == 100.0
        assert so_details["Current Stock"] == 0
        assert so_details["Reorder Point"] == 10
        assert so_details["Lead Time"] == 5
        assert so_details["Daily Sales Velocity"] == 1.0

        # Check overstock details
        os_details = anomaly_data["overstock_details"][0]
        assert os_details["Product Name"] == "Overstock Widget"
        assert os_details["Product ID"] == "P002"
        assert os_details["Category"] == "Home"
        assert os_details["Cost"] == 80.0
        assert os_details["Price"] == 200.0
        assert os_details["Current Stock"] == 500
        assert os_details["Reorder Point"] == 20
        assert os_details["Lead Time"] == 10
        assert os_details["Daily Sales Velocity"] == 2.0
        # capital_tied_up = (500 - 20*3) * 80 = 440 * 80 = 35200
        assert os_details["capital_tied_up"] == 35200.0
        # holding_cost_annual = 35200 * 0.25 = 8800.0
        assert os_details["holding_cost_annual"] == 8800.0


def test_inventory_agent_empty_fallback() -> None:
    """Verify agent handles missing products metadata gracefully by returning default columns (N/A)."""
    inventory_df = pd.DataFrame({
        "product_id": ["P001"],
        "stock_level": [0],
        "reorder_point": [10],
        "lead_time_days": [5],
        "daily_sales_velocity": [1.0]
    })

    mock_mp = MagicMock()
    mock_csv = MagicMock()
    advisor = InventoryHealthAdvisor(model_provider=mock_mp, csv_skill=mock_csv)

    with patch.object(advisor._rec_skill, "generate", return_value=[]) as mock_generate:
        # Pass products_df as None to trigger fallback logic
        advisor.analyse(inventory_df=inventory_df, products_df=None)

        mock_generate.assert_called_once()
        anomaly_data = mock_generate.call_args[1]["anomaly_data"]
        details = anomaly_data["stockout_details"][0]

        # Verify fallback values (should be N/A rather than hallucinated)
        assert details["Product Name"] == "N/A"
        assert details["Category"] == "N/A"
        assert details["Cost"] == "N/A"
        assert details["Price"] == "N/A"
        assert details["Product ID"] == "P001"
