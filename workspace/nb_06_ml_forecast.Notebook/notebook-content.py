# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "00000000-0000-0000-0000-000000000003",
# META       "default_lakehouse_name": "lh_gold",
# META       "default_lakehouse_workspace_id": "00000000-0000-0000-0000-000000000000"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # Sales forecast
# Trains one linear trend model per company code on monthly `net_sales_eur` from `sales_agg`, logs every run to MLflow experiment `exp_sales_forecast`, registers the model `mdl_sales_forecast` and writes the next months to `sales_forecast`.

# PARAMETERS CELL ********************

horizon_months = 6

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from mlflow.models import infer_signature
from pyspark.sql import functions as F
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
gold = settings.lh_gold

EXPERIMENT = "exp_sales_forecast"
MODEL_NAME = "mdl_sales_forecast"

mlflow.set_experiment(EXPERIMENT)
mlflow.autolog(disable=True)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

monthly = (
    spark.table(f"{gold}.dbo.sales_agg")
    .groupBy("company_code", "order_month")
    .agg(F.sum("net_sales_eur").cast("double").alias("net_sales_eur"))
    .toPandas()
)
monthly["order_month"] = pd.to_datetime(monthly["order_month"])
monthly = monthly.sort_values(["company_code", "order_month"])
monthly["t"] = monthly.groupby("company_code").cumcount()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

class PerCompanyTrend(mlflow.pyfunc.PythonModel):
    def __init__(self, models):
        self.models = models

    def predict(self, context, model_input):
        return np.array(
            [self.models[code].predict([[step]])[0] for code, step in zip(model_input["company_code"], model_input["t"])]
        )


def fit_company(frame):
    holdout = min(3, max(len(frame) // 4, 1))
    train, test = frame.iloc[:-holdout], frame.iloc[-holdout:]
    probe = LinearRegression().fit(train[["t"]], train["net_sales_eur"])
    mae = mean_absolute_error(test["net_sales_eur"], probe.predict(test[["t"]]))
    final = LinearRegression().fit(frame[["t"]], frame["net_sales_eur"])
    return final, mae


models = {}
maes = {}
for code, frame in monthly.groupby("company_code"):
    if len(frame) >= 4:
        models[code], maes[code] = fit_company(frame)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

forecast_rows = []
for code, model in models.items():
    frame = monthly[monthly["company_code"] == code]
    last_step = int(frame["t"].max())
    last_month = frame["order_month"].max()
    for offset in range(1, horizon_months + 1):
        forecast_rows.append(
            {
                "company_code": code,
                "forecast_month": (last_month + pd.DateOffset(months=offset)).date(),
                "net_sales_eur_forecast": float(max(model.predict([[last_step + offset]])[0], 0.0)),
            }
        )
forecast = pd.DataFrame(forecast_rows)

with mlflow.start_run(run_name="trend_per_company") as run:
    mlflow.log_param("model_type", "LinearRegression per company_code")
    mlflow.log_param("horizon_months", horizon_months)
    mlflow.log_param("companies", len(models))
    mlflow.log_metric("mae_mean", float(np.mean(list(maes.values()))))
    for code, value in maes.items():
        mlflow.log_metric(f"mae_{code}", float(value))
    example = monthly[["company_code", "t"]].head(5)
    wrapped = PerCompanyTrend(models)
    signature = infer_signature(example, wrapped.predict(None, example))
    mlflow.pyfunc.log_model(
        artifact_path="model",
        python_model=wrapped,
        signature=signature,
        input_example=example,
        registered_model_name=MODEL_NAME,
    )

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

(
    spark.createDataFrame(forecast)
    .withColumn("model_run_id", F.lit(run.info.run_id))
    .withColumn("created_at", F.current_timestamp())
    .write.mode("overwrite")
    .option("overwriteSchema", True)
    .saveAsTable(f"{gold}.dbo.sales_forecast")
)
notebookutils.notebook.exit(str(len(forecast)))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
