// GENERATED from docs/api/openapi.yaml. Run npm run schemas.
export const schemas = {
  "Alternative": {
    "properties": {
      "candidate": {
        "$ref": "#/$defs/Candidate"
      },
      "mismatches": {
        "items": {
          "type": "string"
        },
        "type": "array",
        "minItems": 1,
        "title": "Mismatches"
      }
    },
    "type": "object",
    "required": [
      "candidate",
      "mismatches"
    ],
    "title": "Alternative"
  },
  "AlternativeResults": {
    "properties": {
      "items": {
        "items": {
          "$ref": "#/$defs/Alternative"
        },
        "type": "array",
        "maxItems": 3,
        "title": "Items"
      }
    },
    "type": "object",
    "required": [
      "items"
    ],
    "title": "AlternativeResults"
  },
  "Body_upload_v1_imports_post": {
    "properties": {
      "file": {
        "type": "string",
        "contentMediaType": "application/octet-stream",
        "title": "File"
      },
      "kind": {
        "type": "string",
        "title": "Kind",
        "default": "catalog"
      }
    },
    "type": "object",
    "required": [
      "file"
    ],
    "title": "Body_upload_v1_imports_post"
  },
  "Candidate": {
    "properties": {
      "model_id": {
        "type": "string",
        "title": "Model Id"
      },
      "offer_id": {
        "type": "string",
        "title": "Offer Id"
      },
      "name": {
        "type": "string",
        "title": "Name"
      },
      "sku": {
        "type": "string",
        "title": "Sku"
      },
      "storage_gb": {
        "type": "integer",
        "exclusiveMinimum": 0,
        "title": "Storage Gb"
      },
      "ram_gb": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Ram Gb"
      },
      "configurations": {
        "items": {
          "$ref": "#/$defs/MemoryConfiguration"
        },
        "type": "array",
        "title": "Configurations"
      },
      "region": {
        "type": "string",
        "title": "Region"
      },
      "nfc_payment": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Nfc Payment"
      },
      "updates_until": {
        "anyOf": [
          {
            "type": "string",
            "format": "date"
          },
          {
            "type": "null"
          }
        ],
        "title": "Updates Until"
      },
      "price_rub": {
        "type": "string",
        "title": "Price Rub"
      },
      "delivery_rub": {
        "type": "string",
        "title": "Delivery Rub"
      },
      "in_stock": {
        "type": "boolean",
        "title": "In Stock",
        "default": true
      },
      "warranty": {
        "type": "string",
        "enum": [
          "official",
          "store",
          "unknown"
        ],
        "title": "Warranty",
        "default": "unknown"
      },
      "is_demo": {
        "type": "boolean",
        "title": "Is Demo",
        "default": true
      },
      "price_reference": {
        "anyOf": [
          {
            "type": "string",
            "enum": [
              "ozon",
              "ozon_listing",
              "market_listing",
              "unverified"
            ]
          },
          {
            "type": "null"
          }
        ],
        "title": "Price Reference"
      },
      "price_checked_on": {
        "anyOf": [
          {
            "type": "string",
            "format": "date"
          },
          {
            "type": "null"
          }
        ],
        "title": "Price Checked On"
      },
      "is_active": {
        "type": "boolean",
        "title": "Is Active",
        "default": true
      },
      "source_url": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Source Url"
      },
      "checked_on": {
        "anyOf": [
          {
            "type": "string",
            "format": "date"
          },
          {
            "type": "null"
          }
        ],
        "title": "Checked On"
      },
      "camera": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Camera"
      },
      "battery": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Battery"
      },
      "performance": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Performance"
      },
      "specs": {
        "$ref": "#/$defs/PhoneSpecs"
      }
    },
    "additionalProperties": false,
    "type": "object",
    "required": [
      "model_id",
      "offer_id",
      "name",
      "sku",
      "storage_gb",
      "region",
      "price_rub",
      "delivery_rub"
    ],
    "title": "Candidate"
  },
  "Criterion": {
    "type": "string",
    "enum": [
      "nfc",
      "telephoto",
      "ultrawide",
      "main_camera",
      "front_camera",
      "endurance",
      "durability",
      "speed",
      "screen_compact",
      "screen_medium",
      "screen_large",
      "screen_extra_large",
      "low_pwm",
      "infrared",
      "lidar",
      "ram_management",
      "os_responsiveness",
      "support_years",
      "wired_watts",
      "thermal_stability",
      "wireless_charging",
      "wireless_watts",
      "reverse_charging",
      "speakers",
      "esim",
      "global",
      "ios",
      "ultra_flagship",
      "flagship",
      "sub_flagship",
      "budget",
      "fingerprint"
    ],
    "title": "Criterion"
  },
  "EditionResult": {
    "properties": {
      "candidate": {
        "$ref": "#/$defs/Candidate"
      },
      "request_matches": {
        "items": {
          "$ref": "#/$defs/RequestMatch"
        },
        "type": "array",
        "title": "Request Matches"
      },
      "tradeoffs": {
        "items": {
          "type": "string"
        },
        "type": "array",
        "title": "Tradeoffs"
      }
    },
    "type": "object",
    "required": [
      "candidate"
    ],
    "title": "EditionResult"
  },
  "FactConstraint": {
    "properties": {
      "fact": {
        "type": "string",
        "title": "Fact"
      },
      "label": {
        "type": "string",
        "maxLength": 100,
        "minLength": 1,
        "title": "Label"
      },
      "operator": {
        "type": "string",
        "enum": [
          "equals",
          "not_equals",
          "contains",
          "min",
          "max"
        ],
        "title": "Operator"
      },
      "value": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "integer"
          },
          {
            "type": "number"
          },
          {
            "type": "boolean"
          }
        ],
        "title": "Value"
      }
    },
    "additionalProperties": false,
    "type": "object",
    "required": [
      "fact",
      "label",
      "operator",
      "value"
    ],
    "title": "FactConstraint"
  },
  "FilterChoice": {
    "properties": {
      "mode": {
        "type": "string",
        "enum": [
          "require",
          "exclude"
        ],
        "title": "Mode"
      },
      "value": {
        "anyOf": [
          {
            "type": "integer"
          },
          {
            "type": "null"
          }
        ],
        "title": "Value"
      }
    },
    "additionalProperties": false,
    "type": "object",
    "required": [
      "mode"
    ],
    "title": "FilterChoice"
  },
  "HTTPValidationError": {
    "properties": {
      "detail": {
        "items": {
          "$ref": "#/$defs/ValidationError"
        },
        "type": "array",
        "title": "Detail"
      }
    },
    "type": "object",
    "title": "HTTPValidationError"
  },
  "ImportReport": {
    "properties": {
      "id": {
        "type": "string",
        "title": "Id"
      },
      "status": {
        "type": "string",
        "enum": [
          "uploaded",
          "processing",
          "completed",
          "failed"
        ],
        "title": "Status"
      },
      "accepted_count": {
        "type": "integer",
        "title": "Accepted Count",
        "default": 0
      },
      "rejected_count": {
        "type": "integer",
        "title": "Rejected Count",
        "default": 0
      },
      "rows": {
        "items": {
          "$ref": "#/$defs/ImportRow"
        },
        "type": "array",
        "title": "Rows"
      }
    },
    "type": "object",
    "required": [
      "id",
      "status"
    ],
    "title": "ImportReport"
  },
  "ImportRow": {
    "properties": {
      "row_number": {
        "type": "integer",
        "title": "Row Number"
      },
      "status": {
        "type": "string",
        "enum": [
          "accepted",
          "rejected"
        ],
        "title": "Status"
      },
      "reason": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Reason"
      }
    },
    "type": "object",
    "required": [
      "row_number",
      "status"
    ],
    "title": "ImportRow"
  },
  "Login": {
    "additionalProperties": false,
    "properties": {
      "email": {
        "type": "string",
        "maxLength": 254,
        "title": "Email"
      },
      "password": {
        "type": "string",
        "maxLength": 256,
        "title": "Password"
      }
    },
    "type": "object",
    "required": [
      "email",
      "password"
    ],
    "title": "Login"
  },
  "MemoryConfiguration": {
    "properties": {
      "storage_gb": {
        "type": "integer",
        "exclusiveMinimum": 0,
        "title": "Storage Gb"
      },
      "ram_gb": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Ram Gb"
      }
    },
    "type": "object",
    "required": [
      "storage_gb"
    ],
    "title": "MemoryConfiguration"
  },
  "PhoneSpecs": {
    "properties": {
      "telephoto": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Telephoto"
      },
      "ultrawide": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Ultrawide"
      },
      "main_camera": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Main Camera"
      },
      "front_camera": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Front Camera"
      },
      "front_camera_details": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 240
          },
          {
            "type": "null"
          }
        ],
        "title": "Front Camera Details"
      },
      "front_camera_source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Front Camera Source Url"
      },
      "telephoto_details": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 240
          },
          {
            "type": "null"
          }
        ],
        "title": "Telephoto Details"
      },
      "telephoto_source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Telephoto Source Url"
      },
      "endurance": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Endurance"
      },
      "durability": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Durability"
      },
      "speed": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Speed"
      },
      "ram_management": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Ram Management"
      },
      "os_responsiveness": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Os Responsiveness"
      },
      "thermal_stability": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Thermal Stability"
      },
      "speakers": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Speakers"
      },
      "screen_inches": {
        "anyOf": [
          {
            "type": "number",
            "maximum": 20,
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Screen Inches"
      },
      "pwm_modulation_pct": {
        "anyOf": [
          {
            "type": "number",
            "maximum": 100,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Pwm Modulation Pct"
      },
      "pwm_hz": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Pwm Hz"
      },
      "pwm_note": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 240
          },
          {
            "type": "null"
          }
        ],
        "title": "Pwm Note"
      },
      "pwm_source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Pwm Source Url"
      },
      "photo_note": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 240
          },
          {
            "type": "null"
          }
        ],
        "title": "Photo Note"
      },
      "photo_quality": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 100,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Photo Quality"
      },
      "video_note": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 240
          },
          {
            "type": "null"
          }
        ],
        "title": "Video Note"
      },
      "video_quality": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 5,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Video Quality"
      },
      "sustained_performance_pct": {
        "anyOf": [
          {
            "type": "number",
            "maximum": 100,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Sustained Performance Pct"
      },
      "stress_test_source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Stress Test Source Url"
      },
      "cpu_throttle_pct": {
        "anyOf": [
          {
            "type": "number",
            "maximum": 100,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Cpu Throttle Pct"
      },
      "cpu_test_source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Cpu Test Source Url"
      },
      "thermal_test_note": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 240
          },
          {
            "type": "null"
          }
        ],
        "title": "Thermal Test Note"
      },
      "thermal_test_source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Thermal Test Source Url"
      },
      "form_factor": {
        "anyOf": [
          {
            "type": "string",
            "enum": [
              "flip",
              "book"
            ]
          },
          {
            "type": "null"
          }
        ],
        "title": "Form Factor"
      },
      "active_cooling": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Active Cooling"
      },
      "active_cooling_source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Active Cooling Source Url"
      },
      "infrared": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Infrared"
      },
      "lidar": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Lidar"
      },
      "wired_watts": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 500,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Wired Watts"
      },
      "wireless_charging": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Wireless Charging"
      },
      "wireless_watts": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 500,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Wireless Watts"
      },
      "reverse_charging": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Reverse Charging"
      },
      "esim": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Esim"
      },
      "fingerprint": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Fingerprint"
      },
      "os": {
        "anyOf": [
          {
            "type": "string",
            "enum": [
              "ios",
              "android",
              "other"
            ]
          },
          {
            "type": "null"
          }
        ],
        "title": "Os"
      },
      "os_skin": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 50,
            "minLength": 1
          },
          {
            "type": "null"
          }
        ],
        "title": "Os Skin"
      },
      "image_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://nanoreview\\.net/common/images/phone/[a-zA-Z0-9._%@-]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Image Url"
      },
      "antutu_11": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Antutu 11"
      },
      "geekbench_6_single": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Geekbench 6 Single"
      },
      "geekbench_6_multi": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Geekbench 6 Multi"
      },
      "support_policy_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Support Policy Url"
      },
      "support_notes": {
        "anyOf": [
          {
            "type": "string",
            "maxLength": 180
          },
          {
            "type": "null"
          }
        ],
        "title": "Support Notes"
      },
      "chipset": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Chipset"
      },
      "battery_type": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Battery Type"
      },
      "battery_mah": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Battery Mah"
      },
      "endurance_minutes": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Endurance Minutes"
      },
      "wifi_endurance_minutes": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Wifi Endurance Minutes"
      },
      "wifi_endurance_source": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://(?:www\\.)?notebookcheck\\.net/[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Wifi Endurance Source"
      },
      "camera_rating": {
        "anyOf": [
          {
            "type": "integer",
            "maximum": 100,
            "minimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Camera Rating"
      },
      "camera_rating_estimated": {
        "anyOf": [
          {
            "type": "boolean"
          },
          {
            "type": "null"
          }
        ],
        "title": "Camera Rating Estimated"
      },
      "peak_hdr_nits": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Peak Hdr Nits"
      },
      "ultrawide_details": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Ultrawide Details"
      },
      "os_update_years": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Os Update Years"
      },
      "os_update_generations": {
        "anyOf": [
          {
            "exclusiveMinimum": 0,
            "type": "integer"
          },
          {
            "type": "null"
          }
        ],
        "default": null,
        "title": "Os Update Generations"
      },
      "security_update_years": {
        "anyOf": [
          {
            "type": "integer",
            "exclusiveMinimum": 0
          },
          {
            "type": "null"
          }
        ],
        "title": "Security Update Years"
      },
      "segment": {
        "anyOf": [
          {
            "type": "string",
            "enum": [
              "ultra_flagship",
              "flagship",
              "sub_flagship",
              "budget"
            ]
          },
          {
            "type": "null"
          }
        ],
        "title": "Segment"
      }
    },
    "additionalProperties": false,
    "type": "object",
    "title": "PhoneSpecs",
    "description": "Optional catalog facts shared by offers for the same model."
  },
  "Profile-Input": {
    "properties": {
      "budget_rub": {
        "anyOf": [
          {
            "type": "number",
            "maximum": 10000000,
            "exclusiveMinimum": 0
          },
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Budget Rub",
        "description": "Потолок цены в рублях. null означает явно выбранный режим без лимита."
      },
      "nfc_required": {
        "type": "boolean",
        "title": "Nfc Required",
        "default": false
      },
      "min_storage_gb": {
        "type": "integer",
        "maximum": 2048,
        "minimum": 0,
        "title": "Min Storage Gb",
        "default": 0
      },
      "years": {
        "type": "integer",
        "maximum": 10,
        "minimum": 0,
        "title": "Years",
        "default": 0
      },
      "priorities": {
        "items": {
          "type": "string",
          "enum": [
            "camera",
            "battery",
            "performance"
          ]
        },
        "type": "array",
        "title": "Priorities",
        "default": []
      },
      "scenario": {
        "anyOf": [
          {
            "type": "string",
            "enum": [
              "photo_video",
              "photo",
              "video",
              "main_camera",
              "gaming",
              "gaming_general",
              "sustained",
              "no_throttle",
              "foldable",
              "flip",
              "balance",
              "compact",
              "pwm",
              "os_speed",
              "ram"
            ]
          },
          {
            "type": "null"
          }
        ],
        "title": "Scenario"
      },
      "requested_models": {
        "items": {
          "type": "string",
          "maxLength": 100,
          "minLength": 2
        },
        "type": "array",
        "maxItems": 2,
        "title": "Requested Models",
        "default": []
      },
      "live_check": {
        "type": "boolean",
        "title": "Live Check",
        "default": false
      },
      "confirmed": {
        "type": "boolean",
        "title": "Confirmed",
        "default": false
      },
      "filters": {
        "additionalProperties": {
          "$ref": "#/$defs/FilterChoice"
        },
        "propertyNames": {
          "$ref": "#/$defs/Criterion"
        },
        "type": "object",
        "title": "Filters"
      },
      "fact_filters": {
        "items": {
          "$ref": "#/$defs/FactConstraint"
        },
        "type": "array",
        "maxItems": 8,
        "title": "Fact Filters",
        "default": []
      },
      "unverified_requests": {
        "items": {
          "type": "string",
          "maxLength": 120,
          "minLength": 1
        },
        "type": "array",
        "maxItems": 8,
        "title": "Unverified Requests",
        "default": []
      }
    },
    "additionalProperties": false,
    "type": "object",
    "required": [
      "budget_rub"
    ],
    "title": "Profile"
  },
  "Profile-Output": {
    "properties": {
      "budget_rub": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Budget Rub",
        "description": "Потолок цены в рублях. null означает явно выбранный режим без лимита."
      },
      "nfc_required": {
        "type": "boolean",
        "title": "Nfc Required",
        "default": false
      },
      "min_storage_gb": {
        "type": "integer",
        "maximum": 2048,
        "minimum": 0,
        "title": "Min Storage Gb",
        "default": 0
      },
      "years": {
        "type": "integer",
        "maximum": 10,
        "minimum": 0,
        "title": "Years",
        "default": 0
      },
      "priorities": {
        "items": {
          "type": "string",
          "enum": [
            "camera",
            "battery",
            "performance"
          ]
        },
        "type": "array",
        "title": "Priorities",
        "default": []
      },
      "scenario": {
        "anyOf": [
          {
            "type": "string",
            "enum": [
              "photo_video",
              "photo",
              "video",
              "main_camera",
              "gaming",
              "gaming_general",
              "sustained",
              "no_throttle",
              "foldable",
              "flip",
              "balance",
              "compact",
              "pwm",
              "os_speed",
              "ram"
            ]
          },
          {
            "type": "null"
          }
        ],
        "title": "Scenario"
      },
      "requested_models": {
        "items": {
          "type": "string",
          "maxLength": 100,
          "minLength": 2
        },
        "type": "array",
        "maxItems": 2,
        "title": "Requested Models",
        "default": []
      },
      "live_check": {
        "type": "boolean",
        "title": "Live Check",
        "default": false
      },
      "confirmed": {
        "type": "boolean",
        "title": "Confirmed",
        "default": false
      },
      "filters": {
        "additionalProperties": {
          "$ref": "#/$defs/FilterChoice"
        },
        "propertyNames": {
          "$ref": "#/$defs/Criterion"
        },
        "type": "object",
        "title": "Filters"
      },
      "fact_filters": {
        "items": {
          "$ref": "#/$defs/FactConstraint"
        },
        "type": "array",
        "maxItems": 8,
        "title": "Fact Filters",
        "default": []
      },
      "unverified_requests": {
        "items": {
          "type": "string",
          "maxLength": 120,
          "minLength": 1
        },
        "type": "array",
        "maxItems": 8,
        "title": "Unverified Requests",
        "default": []
      }
    },
    "additionalProperties": false,
    "type": "object",
    "required": [
      "budget_rub"
    ],
    "title": "Profile"
  },
  "RequestMatch": {
    "properties": {
      "label": {
        "type": "string",
        "title": "Label"
      },
      "value": {
        "type": "string",
        "title": "Value"
      },
      "source_url": {
        "anyOf": [
          {
            "type": "string",
            "pattern": "^https://[^\\s]+$"
          },
          {
            "type": "null"
          }
        ],
        "title": "Source Url"
      }
    },
    "type": "object",
    "required": [
      "label",
      "value"
    ],
    "title": "RequestMatch"
  },
  "ResearchRequest": {
    "additionalProperties": false,
    "properties": {
      "name": {
        "type": "string",
        "maxLength": 100,
        "minLength": 3,
        "pattern": "^[\\w .+()\\-]+$",
        "title": "Name"
      }
    },
    "type": "object",
    "required": [
      "name"
    ],
    "title": "ResearchRequest"
  },
  "ResearchResult": {
    "properties": {
      "report": {
        "$ref": "#/$defs/ImportReport"
      },
      "sources": {
        "items": {
          "type": "string"
        },
        "type": "array",
        "title": "Sources"
      },
      "priced_configurations": {
        "type": "integer",
        "minimum": 0,
        "title": "Priced Configurations"
      }
    },
    "type": "object",
    "required": [
      "report",
      "sources",
      "priced_configurations"
    ],
    "title": "ResearchResult"
  },
  "Selection": {
    "properties": {
      "id": {
        "type": "string",
        "title": "Id"
      },
      "profile": {
        "$ref": "#/$defs/Profile-Output"
      },
      "status": {
        "type": "string",
        "enum": [
          "found",
          "empty"
        ],
        "title": "Status"
      },
      "items": {
        "items": {
          "$ref": "#/$defs/SelectionItem"
        },
        "type": "array",
        "maxItems": 9,
        "title": "Items"
      },
      "relax_hint": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "title": "Relax Hint"
      }
    },
    "type": "object",
    "required": [
      "id",
      "profile",
      "status",
      "items"
    ],
    "title": "Selection"
  },
  "SelectionItem": {
    "properties": {
      "rank": {
        "type": "integer",
        "maximum": 9,
        "minimum": 1,
        "title": "Rank"
      },
      "score": {
        "type": "integer",
        "title": "Score"
      },
      "candidate": {
        "$ref": "#/$defs/Candidate"
      },
      "explanation": {
        "items": {
          "type": "string"
        },
        "type": "array",
        "title": "Explanation"
      },
      "request_matches": {
        "items": {
          "$ref": "#/$defs/RequestMatch"
        },
        "type": "array",
        "title": "Request Matches"
      },
      "tradeoffs": {
        "items": {
          "type": "string"
        },
        "type": "array",
        "title": "Tradeoffs"
      },
      "editions": {
        "items": {
          "$ref": "#/$defs/EditionResult"
        },
        "type": "array",
        "title": "Editions"
      }
    },
    "type": "object",
    "required": [
      "rank",
      "score",
      "candidate",
      "explanation"
    ],
    "title": "SelectionItem"
  },
  "TextInput": {
    "additionalProperties": false,
    "properties": {
      "text": {
        "type": "string",
        "maxLength": 1000,
        "minLength": 1,
        "title": "Text"
      },
      "default_unlimited": {
        "type": "boolean",
        "title": "Default Unlimited",
        "default": false
      }
    },
    "type": "object",
    "required": [
      "text"
    ],
    "title": "TextInput"
  },
  "TokenResponse": {
    "properties": {
      "access_token": {
        "type": "string",
        "title": "Access Token"
      },
      "token_type": {
        "type": "string",
        "title": "Token Type",
        "default": "bearer"
      },
      "expires_in": {
        "type": "integer",
        "title": "Expires In",
        "default": 900
      }
    },
    "type": "object",
    "required": [
      "access_token"
    ],
    "title": "TokenResponse"
  },
  "ValidationError": {
    "properties": {
      "loc": {
        "items": {
          "anyOf": [
            {
              "type": "string"
            },
            {
              "type": "integer"
            }
          ]
        },
        "type": "array",
        "title": "Location"
      },
      "msg": {
        "type": "string",
        "title": "Message"
      },
      "type": {
        "type": "string",
        "title": "Error Type"
      },
      "input": {
        "title": "Input"
      },
      "ctx": {
        "type": "object",
        "title": "Context"
      }
    },
    "type": "object",
    "required": [
      "loc",
      "msg",
      "type"
    ],
    "title": "ValidationError"
  }
};
