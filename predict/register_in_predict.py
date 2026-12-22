#!/usr/bin/env python3
"""Register the rail heat-risk model with MAS Predict so it shows on the Predict screens.

  python3 predict/register_in_predict.py            # trial: map TS-1142 -> TRACK-01, build the pipeline, score once, DON'T register
  python3 predict/register_in_predict.py --register # ... and register the model instance + enable the 5-minute scoring schedule

What it does (inside the Watson Studio project bound to Predict, via a one-off notebook job):
  1. installs pmlib from the Predict server, reads the stress-free limit from the asset (RRMAXTEMP) in Maximo
  2. runs predict/build_model.py (weather forecast vs rail heat) with that limit
  3. maps asset TS-1142 (WALES) to device TrackTempSensor:TRACK-01 and uses the Maximo Health asset group 'RR_RAIL_TRACKS'
  4. defines CustomTimeToFailureAssetGroupPipeline - the class name Predict's UI recognises - outputs
     'predicted_time_to_failure' (days) and 'predicted_failure_date' (first forecast day the rail exceeds the limit)
The model parameters live in the pipeline config (no training step). Weather and history are generated demo data.
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

CELLS = []

CELLS.append('''
import json, os, subprocess, sys, time
d = json.load(open('/project_data/data_asset/Predict_Envs.json'))
url = "%s/ibm/pmi/service/rest/ds/%s/%s/lib/download?filename=pmlib" % (d['APM_API_BASEURL'], d['APM_ID'], os.environ['MAXIMO_APIKEY'])
r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--trusted-host", d['APM_API_BASEURL'][8:], url], capture_output=True, text=True)
print("pip rc", r.returncode)
assert r.returncode == 0, r.stderr[-1500:]
''')

CELLS.append('''
import os, json, ssl, requests
requests.packages.urllib3.disable_warnings()
d = json.load(open('/project_data/data_asset/Predict_Envs.json'))
os.environ['APM_ID'] = d['APM_ID']; os.environ['APM_API_BASEURL'] = d['APM_API_BASEURL']; os.environ['APM_API_KEY'] = os.environ['MAXIMO_APIKEY']
os.environ['SSL_VERIFY_APM'] = 'False'; os.environ['SSL_VERIFY_AS'] = 'False'
ssl._create_default_https_context = ssl._create_unverified_context
monitor_url = os.getenv("API_BASEURL", "")
os.environ['REST_METADATA_URL'] = monitor_url; os.environ['REST_KPI_URL'] = monitor_url; os.environ['isICP'] = 'true'
import urllib3
import iotfunctions.db as db_module
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
_orig_init = db_module.Database.__init__          # same patch as IBM's "PMI - Custom Model Development" notebook
def _patched_init(self, *a, **kw):
    _orig_init(self, *a, **kw)
    self.http = urllib3.PoolManager(timeout=urllib3.Timeout(connect=10, read=60), cert_reqs='CERT_NONE', assert_hostname=False)
db_module.Database.__init__ = _patched_init
db_module.Database.http = urllib3.PoolManager(timeout=urllib3.Timeout(connect=10, read=60), cert_reqs='CERT_NONE', assert_hostname=False)  # fallback for instances built another way
import pmlib
from pmlib import api
pmlib.set_log_level("WARNING")
api.init_environ()
ASSET, SITE, DEVICE, DEVICE_TYPE = "TS-1142", "WALES", "TRACK-01", "TrackTempSensor"
GROUP_LABEL = "Rail track heat risk"
asset_group_id = api.get_maximo_asset_group_id(GROUP_LABEL)
print("asset group:", asset_group_id)
''')

CELLS.append('''
# limit from the asset in Maximo
MX = os.environ["MAXIMO_BASE_URL"]; MXH = {"apikey": os.environ["MAXIMO_APIKEY"], "Accept": "application/json"}
r = requests.get(MX + "/api/os/mxapiasset", headers=MXH, verify=False, timeout=60, params={
    "lean": 1, "oslc.where": 'assetnum="%s" and siteid="%s"' % (ASSET, SITE), "oslc.select": "assetnum"})
r.raise_for_status()
href = r.json()["member"][0]["href"].replace("http://localhost/maximo", MX)
r = requests.get(href + "/assetspecclass", headers=MXH, verify=False, timeout=60, params={
    "lean": 1, "oslc.select": "assetattrid,numvalue", "oslc.where": 'assetattrid="RRMAXTEMP"'})
r.raise_for_status()
vals = [m["numvalue"] for m in r.json().get("member", []) if m.get("numvalue") is not None]
assert vals, "RRMAXTEMP not set on %s" % ASSET
LIMIT = float(vals[0])
print("limit from asset:", LIMIT)
''')

CELLS.append('''MODEL_SRC = %(model_src)s
os.makedirs("/tmp/rr", exist_ok=True)
open("/tmp/rr/build_model.py", "w").write(MODEL_SRC)
p = subprocess.run([sys.executable, "/tmp/rr/build_model.py", "--limit", str(LIMIT)], capture_output=True, text=True, cwd="/tmp/rr")
assert p.returncode == 0, p.stderr[-2000:]
summary = json.load(open("/tmp/rr/out/summary.json"))
import pandas as pd
fc = pd.read_csv("/tmp/rr/out/forecast-next30d.csv")
FORECAST = {str(r.date)[:10]: float(r.rail_peak_pred) for r in fc.itertuples()}
print("peak %%s on %%s, first breach %%s" %% (summary["peak_pred_c"], summary["peak_date"], summary["first_breach_date"]))
''')

CELLS.append('''
# asset <-> device mapping so Predict can load TRACK-01's data for TS-1142
df_map = pd.DataFrame({"asset": [ASSET], "site": [SITE], "devicetype": [DEVICE_TYPE], "deviceid": [DEVICE]})
pmlib.set_asset_device_mappings(df=df_map, delete_df_asset_first=True, drop_table_first=False)
print("mapped")
''')

CELLS.append('''
import numpy as np
from pmlib.estimator import BaseEstimator
from pmlib.pipeline import WmlScoringAssetGroupPipeline


class RailHeatEstimator(BaseEstimator):
    """Scores each reading with the weather-forecast-vs-rail-heat result carried in the model config:
    days until the first forecast day the rail exceeds the asset limit, and that date."""

    def get_models_for_training(self, db, df, bucket=None):
        return []

    def get_models_for_predict(self, db, bucket=None):
        return [True]

    def predict(self, model, df):
        return None

    def process_prediction_result(self, df, prediction_result, model):
        ts = pd.to_datetime(df.index.get_level_values(self.event_timestamp_column_name))
        limit = float(self.limit_c)
        breach = sorted(d for d, v in self.forecast.items() if v > limit)
        if len(breach) == 0:
            df[self.predictions[0]] = np.nan
            df[self.predictions[1]] = pd.NaT
            return df
        first = pd.Timestamp(breach[0])
        df[self.predictions[0]] = np.clip((first - ts).total_seconds() / 86400.0, 0, None)
        df[self.predictions[1]] = first
        return df


# the class name tells Predict's UI this is a time-to-failure model
class CustomTimeToFailureAssetGroupPipeline(WmlScoringAssetGroupPipeline):
    def prepare_model_config(self, model_config):
        model_config['cache_model'] = False

    def default_summary(self, model_config):
        pred = model_config['predictions']
        summary = {}
        for idx in range(len(pred)):
            summary['${predictions[%%s]}' %% str(idx)] = {
                'daily': {'max': ('${granularity}_${data_item}', '${data_item}')},
            }
        return summary

    def prepare_execute(self, pipeline, model_config):
        pipeline.add_stage(RailHeatEstimator(**model_config))

    def get_prediction_backtrack(self, model_config, **kwargs):
        from pandas.tseries.frequencies import to_offset
        return [[to_offset('1d'), to_offset('30d')], []]


group = CustomTimeToFailureAssetGroupPipeline(
    asset_group_id=asset_group_id,
    model_template_name='Estimated Time to Failure',
    model_template_desc='Estimated Time to Failure',
    model_pipeline={
        'features': ['%%s:temperature' %% DEVICE_TYPE],
        'predictions': ['predicted_time_to_failure', 'predicted_failure_date'],
        'limit_c': LIMIT,
        'forecast': FORECAST,
        'cache_model': False,
        'wml_deployment_uid': 'none',
    },
)
print("pipeline created")
''')

CELLS.append('''
df = group.execute()
print(df.shape)
print(df.tail(15).to_string())
''')

CELLS.append('''
if os.environ.get("REGISTER", "0") == "1":
    model_id = group.register(model_instance_name="Rail heat risk - weather vs rail temperature",
                              model_instance_desc="Weather forecast vs rail heat; limit from asset RRMAXTEMP")
    print("registered model instance:", model_id)
    group.enable(enabled=True, schedule={"starting_at": "00:00:01", "every": "5min"})
    print("enabled 5min schedule")
else:
    print("REGISTER=0: not registered")
''')


def build_cells():
    model_src = repr((HERE / "build_model.py").read_text())
    return [c.replace("%%", "%").replace("%(model_src)s", model_src) for c in CELLS]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--register", action="store_true")
    args = ap.parse_args()
    import requests
    requests.packages.urllib3.disable_warnings()
    from ws_run import run, token
    mx = {}
    for line in open(HERE.parent / "maximo.env"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            mx[k] = v.strip().strip("'\"")
    env = [f"MAXIMO_APIKEY={mx['MAXIMO_APIKEY']}", f"MAXIMO_BASE_URL={mx['MAXIMO_BASE_URL']}",
           f"REGISTER={'1' if args.register else '0'}"]
    state, log, job, rid = run(token(), "RR - register in Predict", build_cells(), env, wait=1500)
    print("state:", state)
    print(log.replace(mx["MAXIMO_APIKEY"], "<key>"))


if __name__ == "__main__":
    main()
