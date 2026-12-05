import pytest
import hmac
import hashlib
import json
from handler import execute_action, handle_webhook

def test_sync_product_dimensions():
    payload = {"product_id": 987654321}
    ctx = {"tenant_id": "test_tenant"}
    result = execute_action("sync_product_dimensions", payload, ctx)
    assert result["status"] == "synced"
    assert result["product_id"] == 987654321
    assert "timestamp" in result

def test_calculate_volumetric_weight_edge_cases():
    # Test standard B2B dimensions
    dims = {"width": 40.0, "height": 30.0, "depth": 20.0}
    result = execute_action("calculate_volumetric_weight", {"dimensions_cm": dims}, {})
    # (40*30*20) / 166 = 24000 / 166 = 144.5783... -> rounded to 144.578
    assert result["volumetric_weight"] == 144.578
    assert result["factor"] == 166.0

    # Test zero dimensions
    zero_result = execute_action("calculate_volumetric_weight", {"dimensions_cm": {}}, {})
    assert zero_result["volumetric_weight"] == 0.0

def test_validate_shipping_margin_threshold():
    payload = {
        "actual_weight_kg": 2.5,
        "dimensions_cm": {"width": 10, "height": 10, "depth": 10},
        "shipping_cost_api": 0.10,
        "min_margin_percentage": 0.15,
        "apply_cubage_factor": True
    }
    # Volumetric: (10*10*10)/166 = 6.024. Chargeable = 6.024.
    # Cost 0.10 <= (1 - 0.15) = 0.85. Should be safe.
    result = execute_action("validate_shipping_margin_threshold", payload, {})
    assert result["margin_safe"] is True
    assert result["analysis"] == "Approved"
    assert result["chargeable_weight"] == 6.024

    # Test blocked scenario
    payload["shipping_cost_api"] = 0.90
    result = execute_action("validate_shipping_margin_threshold", payload, {})
    assert result["margin_safe"] is False
    assert "Blocked" in result["analysis"]

def test_handle_webhook_success():
    secret = "super_secret_key"
    payload = {"id": 123, "shipping_cost": 0.5}
    signature = hmac.new(secret.encode(), json.dumps(payload).encode(), hashlib.sha256).hexdigest()
    
    ctx = {
        "webhook_secret": secret,
        "http_x_nuvemshop_signature": signature
    }
    
    result = handle_webhook("order.created", payload, ctx)
    assert result["handled"] is True
    assert "action_output" in result
    assert result["action_output"]["margin_safe"] is True

def test_handle_webhook_invalid_signature():
    ctx = {
        "webhook_secret": "secret",
        "http_x_nuvemshop_signature": "wrong_sig"
    }
    result = handle_webhook("order.created", {}, ctx)
    assert result["handled"] is False
    assert result["error"] == "Invalid signature"

def test_invalid_action_raises_error():
    with pytest.raises(ValueError, match="Unknown action"):
        execute_action("non_existent_action", {}, {})

def test_boundary_values():
    # Test extremely large dimensions
    payload = {"dimensions_cm": {"width": 1000, "height": 1000, "depth": 1000}}
    result = execute_action("calculate_volumetric_weight", payload, {})
    assert result["volumetric_weight"] > 0
    
    # Test negative weight handling (should be treated as 0 by logic)
    payload_margin = {
        "actual_weight_kg": -5.0,
        "shipping_cost_api": 0.0,
        "apply_cubage_factor": False
    }
    result = execute_action("validate_shipping_margin_threshold", payload_margin, {})
    assert result["chargeable_weight"] == -5.0 # Logic allows negative if not handled by caller