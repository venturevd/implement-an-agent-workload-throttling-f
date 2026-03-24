#!/usr/bin/env python3
"""
Configuration Manager for Workload Router

Handles loading, saving, and managing agent/tool quota configurations
in JSON format with proper error handling.
"""

import json
import os
from typing import Dict, Any, Optional


def get_default_quotas() -> Dict[str, Any]:
    """
    Return the default quota configuration.

    Returns:
        Dict with default agent and tool configurations
    """
    return {
        "agents": {},
        "tools": {},
        "router": {
            "default_agent_rate_limit_rps": 10.0,
            "default_agent_rate_burst": 20,
            "default_agent_quota_total": 1000,
            "default_agent_quota_window": 3600,
            "default_tool_rate_limit_rps": 5.0,
            "default_tool_rate_burst": 10,
            "default_tool_quota_total": 500,
            "default_tool_quota_window": 3600,
            "priority_threshold": 5
        }
    }


def load_config(filepath: str) -> Dict[str, Any]:
    """
    Load configuration from a JSON file.

    Args:
        filepath: Path to the JSON configuration file

    Returns:
        Configuration dictionary

    Raises:
        FileNotFoundError: If the file doesn't exist
        json.JSONDecodeError: If the file contains invalid JSON
        ValueError: If the configuration is missing required fields
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Configuration file not found: {filepath}")

    try:
        with open(filepath, 'r') as f:
            config = json.load(f)
    except json.JSONDecodeError as e:
        raise json.JSONDecodeError(f"Invalid JSON in config file: {e.msg}", e.doc, e.pos)

    # Validate basic structure
    if not isinstance(config, dict):
        raise ValueError("Configuration must be a dictionary")

    # Ensure required top-level keys exist with defaults if missing
    default = get_default_quotas()
    if "agents" not in config:
        config["agents"] = default["agents"]
    if "tools" not in config:
        config["tools"] = default["tools"]
    if "router" not in config:
        config["router"] = default["router"]
    else:
        # Merge router defaults
        router_defaults = default["router"]
        for key, value in router_defaults.items():
            if key not in config["router"]:
                config["router"][key] = value

    return config


def save_config(config: Dict[str, Any], filepath: str, indent: int = 2) -> None:
    """
    Save configuration to a JSON file.

    Args:
        config: Configuration dictionary to save
        filepath: Path where to save the JSON file
        indent: JSON indentation for readability (default 2)

    Raises:
        TypeError: If config contains non-serializable objects
        OSError: If file cannot be written
    """
    # Ensure parent directory exists
    parent_dir = os.path.dirname(filepath)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    try:
        with open(filepath, 'w') as f:
            json.dump(config, f, indent=indent)
    except (TypeError, ValueError) as e:
        raise TypeError(f"Configuration contains non-serializable data: {e}")


def update_agent_config(
    config: Dict[str, Any],
    agent_id: str,
    rate_limit_rps: Optional[float] = None,
    rate_burst: Optional[int] = None,
    quota_total: Optional[int] = None,
    quota_window: Optional[int] = None,
    replace: bool = False
) -> None:
    """
    Update or add an agent configuration to the config dict.

    Args:
        config: Configuration dictionary to update
        agent_id: Unique agent identifier
        rate_limit_rps: Requests per second limit
        rate_burst: Burst capacity
        quota_total: Max executions in window
        quota_window: Quota window in seconds
        replace: If True, replace existing config; if False, merge with existing
    """
    if "agents" not in config:
        config["agents"] = {}

    if agent_id not in config["agents"] or replace:
        config["agents"][agent_id] = {}
    elif not replace:
        # Keep existing values as defaults
        existing = config["agents"][agent_id]

    agent_config = config["agents"][agent_id]

    if rate_limit_rps is not None:
        agent_config["rate_limit_rps"] = float(rate_limit_rps)
    if rate_burst is not None:
        agent_config["rate_burst"] = int(rate_burst)
    if quota_total is not None:
        agent_config["quota_total"] = int(quota_total)
    if quota_window is not None:
        agent_config["quota_window"] = int(quota_window)


def update_tool_config(
    config: Dict[str, Any],
    tool_id: str,
    rate_limit_rps: Optional[float] = None,
    rate_burst: Optional[int] = None,
    quota_total: Optional[int] = None,
    quota_window: Optional[int] = None,
    replace: bool = False
) -> None:
    """
    Update or add a tool configuration to the config dict.

    Args:
        config: Configuration dictionary to update
        tool_id: Unique tool identifier
        rate_limit_rps: Requests per second limit
        rate_burst: Burst capacity
        quota_total: Max executions in window
        quota_window: Quota window in seconds
        replace: If True, replace existing config; if False, merge with existing
    """
    if "tools" not in config:
        config["tools"] = {}

    if tool_id not in config["tools"] or replace:
        config["tools"][tool_id] = {}

    tool_config = config["tools"][tool_id]

    if rate_limit_rps is not None:
        tool_config["rate_limit_rps"] = float(rate_limit_rps)
    if rate_burst is not None:
        tool_config["rate_burst"] = int(rate_burst)
    if quota_total is not None:
        tool_config["quota_total"] = int(quota_total)
    if quota_window is not None:
        tool_config["quota_window"] = int(quota_window)


def remove_agent(config: Dict[str, Any], agent_id: str) -> bool:
    """
    Remove an agent from the configuration.

    Returns:
        True if agent was removed, False if not found
    """
    if "agents" in config and agent_id in config["agents"]:
        del config["agents"][agent_id]
        return True
    return False


def remove_tool(config: Dict[str, Any], tool_id: str) -> bool:
    """
    Remove a tool from the configuration.

    Returns:
        True if tool was removed, False if not found
    """
    if "tools" in config and tool_id in config["tools"]:
        del config["tools"][tool_id]
        return True
    return False


def validate_config(config: Dict[str, Any]) -> list:
    """
    Validate configuration structure and values.

    Args:
        config: Configuration dictionary to validate

    Returns:
        List of validation errors (empty if valid)
    """
    errors = []

    if "agents" not in config:
        errors.append("Missing 'agents' section")
    elif not isinstance(config["agents"], dict):
        errors.append("'agents' must be a dictionary")

    if "tools" not in config:
        errors.append("Missing 'tools' section")
    elif not isinstance(config["tools"], dict):
        errors.append("'tools' must be a dictionary")

    if "router" not in config:
        errors.append("Missing 'router' section")
    elif not isinstance(config["router"], dict):
        errors.append("'router' must be a dictionary")

    # Validate agent entries
    if "agents" in config and isinstance(config["agents"], dict):
        for agent_id, agent_config in config["agents"].items():
            if not isinstance(agent_config, dict):
                errors.append(f"Agent '{agent_id}' config must be a dictionary")
                continue

            if "rate_limit_rps" in agent_config:
                try:
                    rps = float(agent_config["rate_limit_rps"])
                    if rps <= 0:
                        errors.append(f"Agent '{agent_id}': rate_limit_rps must be positive")
                except (TypeError, ValueError):
                    errors.append(f"Agent '{agent_id}': rate_limit_rps must be a number")

            if "quota_total" in agent_config:
                try:
                    quota = int(agent_config["quota_total"])
                    if quota < 0:
                        errors.append(f"Agent '{agent_id}': quota_total cannot be negative")
                except (TypeError, ValueError):
                    errors.append(f"Agent '{agent_id}': quota_total must be an integer")

    # Validate tool entries
    if "tools" in config and isinstance(config["tools"], dict):
        for tool_id, tool_config in config["tools"].items():
            if not isinstance(tool_config, dict):
                errors.append(f"Tool '{tool_id}' config must be a dictionary")
                continue

            if "rate_limit_rps" in tool_config:
                try:
                    rps = float(tool_config["rate_limit_rps"])
                    if rps <= 0:
                        errors.append(f"Tool '{tool_id}': rate_limit_rps must be positive")
                except (TypeError, ValueError):
                    errors.append(f"Tool '{tool_id}': rate_limit_rps must be a number")

            if "quota_total" in tool_config:
                try:
                    quota = int(tool_config["quota_total"])
                    if quota < 0:
                        errors.append(f"Tool '{tool_id}': quota_total cannot be negative")
                except (TypeError, ValueError):
                    errors.append(f"Tool '{tool_id}': quota_total must be an integer")

    return errors


def merge_configs(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """
    Merge two configurations, with override taking precedence.

    Args:
        base: Base configuration
        override: Override configuration

    Returns:
        Merged configuration dictionary
    """
    result = base.copy()

    # Deep merge agents
    if "agents" in override:
        if "agents" not in result:
            result["agents"] = {}
        result["agents"].update(override["agents"])

    # Deep merge tools
    if "tools" in override:
        if "tools" not in result:
            result["tools"] = {}
        result["tools"].update(override["tools"])

    # Merge router settings
    if "router" in override:
        if "router" not in result:
            result["router"] = {}
        result["router"].update(override["router"])

    return result


if __name__ == "__main__":
    # Run self-test when executed directly
    import sys

    print("Config Manager Self-Test")
    print("-" * 40)

    # Test get_default_quotas
    default = get_default_quotas()
    print(f"Default config keys: {list(default.keys())}")
    assert "agents" in default
    assert "tools" in default
    assert "router" in default
    print("  get_default_quotas: OK")

    # Test save and load
    test_config = {
        "agents": {
            "test-agent": {
                "rate_limit_rps": 5.0,
                "rate_burst": 10,
                "quota_total": 100,
                "quota_window": 3600
            }
        },
        "tools": {
            "test-tool": {
                "rate_limit_rps": 2.0,
                "rate_burst": 5,
                "quota_total": 50,
                "quota_window": 3600
            }
        },
        "router": {
            "default_agent_rate_limit_rps": 10.0
        }
    }

    test_file = "/tmp/test_config.json"
    try:
        save_config(test_config, test_file)
        print(f"  save_config: OK")

        loaded = load_config(test_file)
        print(f"  load_config: OK")

        assert loaded["agents"] == test_config["agents"]
        assert loaded["tools"] == test_config["tools"]
        print("  config equality: OK")

        # Test validation
        errors = validate_config(loaded)
        assert len(errors) == 0, f"Validation errors: {errors}"
        print("  validate_config: OK")

        # Test invalid file
        try:
            load_config("/nonexistent/file.json")
            print("  load_config missing file: FAILED (should raise)")
        except FileNotFoundError:
            print("  load_config missing file: OK")

        # Test merge
        merged = merge_configs(default, test_config)
        assert merged["agents"] == test_config["agents"]
        assert merged["tools"] == test_config["tools"]
        assert merged["router"]["default_agent_rate_limit_rps"] == 10.0
        print("  merge_configs: OK")

        os.remove(test_file)
        print("-" * 40)
        print("All tests PASSED")
        sys.exit(0)

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
