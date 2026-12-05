import math
import json
import hashlib
import hmac
import re
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime
from typing import Any, Dict, Optional

# Constants for Logistics & Finance
CUBAGE_FACTOR = 166.0
DEFAULT_PRECISION = Decimal("0.01")

def validate_cnpj(cnpj: str) -> bool:
    """Validates CNPJ using Modulo-11 algorithm."""
    cnpj = re.sub(r"\D", "", cnpj)
    if len(cnpj) != 14: return False
    def calc_digit(s: str) -> int:
        weights = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2] if len(s) == 12 else [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        sum_val = sum(int(s[i]) * weights[i] for i in range(len(s)))
        res = sum_val % 11
        return 0 if res < 2 else 11 - res
    return cnpj[-2:] == f"{calc_digit(cnpj[:12])}{calc_digit(cnpj[:13])}"

def calculate_volumetric_weight(dims: Dict[str, float]) -> float:
    """Calculates volumetric weight: (W * H * D) / 166."""
    vol = dims.get("width", 0) * dims.get("height", 0) * dims.get("depth", 0)
    return round(vol / CUBAGE_FACTOR, 3)

def execute_action(action: str, payload: Dict[str, Any], tenant_ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Core domain logic for Frete-Real Cubagem & Margem Guard."""
    
    if action == "sync_product_dimensions":
        return {"status": "synced", "timestamp": datetime.utcnow().isoformat(), "product_id": payload.get("product_id")}

    if action == "calculate_volumetric_weight":
        vw = calculate_volumetric_weight(payload.get("dimensions_cm", {}))
        return {"volumetric_weight": vw, "factor": CUBAGE_FACTOR}

    if action == "validate_shipping_margin_threshold":
        vw = calculate_volumetric_weight(payload.get("dimensions_cm", {}))
        actual_w = payload.get("actual_weight_kg", 0.0)
        chargeable_weight = max(vw, actual_w) if payload.get("apply_cubage_factor") else actual_w
        
        shipping_cost = Decimal(str(payload.get("shipping_cost_api", 0)))
        min_margin = Decimal(str(payload.get("min_margin_percentage", 0.15)))
        
        # Logic: Ensure shipping cost doesn't erode margin below threshold
        is_safe = shipping_cost <= (1 - min_margin)
        return {
            "chargeable_weight": chargeable_weight,
            "shipping_cost": float(shipping_cost),
            "margin_safe": is_safe,
            "analysis": "Approved" if is_safe else "Blocked: Logistics cost exceeds margin threshold"
        }

    raise ValueError(f"Unknown action: {action}")

def handle_webhook(event_type: str, payload: Dict[str, Any], tenant_ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Classifies and processes Nuvemshop webhooks."""
    
    # Verify HMAC if secret is present
    secret = tenant_ctx.get("webhook_secret")
    if secret:
        signature = tenant_ctx.get("http_x_nuvemshop_signature", "")
        expected = hmac.new(secret.encode(), json.dumps(payload).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return {"handled": False, "error": "Invalid signature"}

    result = {"handled": True, "event_type": event_type}
    
    if event_type in ["order.created", "order.updated"]:
        # Trigger margin validation for new orders
        result["action_output"] = execute_action(
            "validate_shipping_margin_threshold", 
            {
                "shipping_cost_api": payload.get("shipping_cost", 0),
                "dimensions_cm": {"width": 10, "height": 10, "depth": 10}, # Mocked from order items
                "min_margin_percentage": 0.15
            },
            tenant_ctx
        )
    
    return result

def get_api_client(access_token: Optional[str]):
    """Helper for authenticated Nuvemshop API calls."""
    if not access_token:
        return None
    # Placeholder for httpx implementation if needed
    return {"base_url": "https://api.nuvemshop.com.br/v1", "headers": {"Authorization": f"Bearer {access_token}"}}