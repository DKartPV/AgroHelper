from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]

DATA_DIR = BASE_DIR / "data"


DATA_SOURCES = {
    "fields": {
        "path": DATA_DIR / "fields.csv",
        "encoding": "cp1251",
        "sep": ";",
        "header": 1,
        "skip_after_header": 1,
        "table": "fields_raw"
    },

    "works": {
        "path": DATA_DIR / "works.csv",
        "encoding": "cp1251",
        "sep": ";",
        "header": 2,
        "skip_after_header": 0,
        "table": "works_raw"
    },

    "materials": {
        "path": DATA_DIR / "value.csv",
        "encoding": "cp1251",
        "sep": ";",
        "header": 2,
        "skip_after_header": 0,
        "table": "materials_raw"
    },

    "weather": {
        "path": DATA_DIR / "weather_daily.csv",
        "encoding": "utf-8-sig",
        "sep": ";",
        "header": 0,
        "skip_after_header": 0,
        "table": "weather_daily_raw"
    }
}


EXPECTED_COLUMNS = {
    "fields": [
        "field",
        "region",
        "land_type",
        "fertility_score",
        "season",
        "crop",
        "crop_predecessor",
        "crop_yearold",
        "area",
        "hybrid",
        "reproduction",
        "seed_origin",
        "technology",
        "yield_plan",
        "p2o5",
        "k2o",
        "humus",
        "ph"
    ],

    "works": [
        "season",
        "field",
        "work_type",
        "work_subtype",
        "start_date",
        "end_date",
        "area",
        "main_tech",
        "add_tech",
        "mech",
        "proc_depth",
        "prod_purpose",
        "prod_weight",
        "prod_dry_perc",
        "prod_humid",
        "prod_impur",
        "yield_fact",
        "work_id"
    ],

    "materials": [
        "field",
        "inv_item_type",
        "inv_item_name",
        "inv_item_weight",
        "inv_item_unit",
        "inv_item_dose",
        "inv_item_date",
        "work_id"
    ],

    "weather": [
        "date",
        "temp_mean",
        "temp_min",
        "temp_max",
        "precipitation_sum",
        "region"
    ]
}