# Step 4: Add JSON serialization

**File to create:** `config_manager.py`
**Estimated size:** ~40 lines

**Depends on:** STEP-1.md (those files should already exist)

## Instructions

Enhance the config_manager.py module to:
- Add JSON serialization/deserialization functionality
- Ensure load_config() and save_config() work with JSON files
- Add proper error handling for file operations

## Verification

Run: `python3 -c "import config_manager; import json; config = config_manager.get_default_quotas(); config_manager.save_config(config, 'test.json'); loaded = config_manager.load_config('test.json'); assert config == loaded"`
